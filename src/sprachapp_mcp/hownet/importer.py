"""Transactional import of local OpenHowNet resources."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from sprachapp_mcp.anki.mapping import normalize_chinese
from sprachapp_mcp.db.models import (
    HownetImportRun,
    Sememe,
    Sense,
    SenseSememe,
    Word,
)
from sprachapp_mcp.errors import HownetImportError, HownetUnavailableError
from sprachapp_mcp.hownet.client import HownetSememeNode, HownetSenseData, HownetSource

SOURCE = "openhownet"


@dataclass(slots=True)
class HownetImportResult:
    source_signature: str
    senses_read: int
    senses_imported: int
    senses_rejected: int
    sememes_imported: int
    words_created: int
    senses_removed: int
    import_run_id: int | None
    unchanged: bool = False
    rejected_examples: list[dict[str, str]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class HownetImporter:
    """Import senses in bounded batches while preserving OpenHowNet IDs."""

    def __init__(
        self,
        session: Session,
        source: HownetSource,
        *,
        batch_size: int = 500,
    ) -> None:
        if batch_size < 1:
            raise ValueError("batch_size must be positive")
        self.session = session
        self.source = source
        self.batch_size = batch_size

    def import_all(self) -> HownetImportResult:
        signature = self.source.resource_signature()
        unchanged = self._unchanged_result(signature)
        if unchanged is not None:
            return unchanged

        run = HownetImportRun(
            source_signature=signature,
            started_at=datetime.now(UTC),
            success=False,
        )
        self.session.add(run)
        self.session.flush()

        seen_ids: set[str] = set()
        imported_ids: set[str] = set()
        sememes = {
            (item.name_en, item.name_zh): item
            for item in self.session.scalars(select(Sememe)).all()
        }
        counters = {
            "read": 0,
            "imported": 0,
            "rejected": 0,
            "sememes": 0,
            "words": 0,
        }
        rejected_examples: list[dict[str, str]] = []

        try:
            valid_senses = self._validated_senses(
                seen_ids,
                counters,
                rejected_examples,
            )
            for batch in _batched(valid_senses, self.batch_size):
                batch_stats = self._import_batch(batch, sememes)
                counters["imported"] += len(batch)
                counters["sememes"] += batch_stats["sememes"]
                counters["words"] += batch_stats["words"]
                imported_ids.update(item.sense_id for item in batch)
                self.session.flush()
        except HownetUnavailableError:
            raise
        except Exception as exc:
            raise HownetImportError("OpenHowNet import failed; no changes were committed.") from exc

        if not imported_ids:
            raise HownetImportError("OpenHowNet contains no valid Chinese senses.")

        existing_ids = set(
            self.session.scalars(
                select(Sense.source_sense_id).where(Sense.source == SOURCE)
            ).all()
        )
        stale_ids = existing_ids - imported_ids
        for stale_batch in _batched(iter(stale_ids), 500):
            self.session.execute(
                delete(Sense).where(
                    Sense.source == SOURCE,
                    Sense.source_sense_id.in_(stale_batch),
                )
            )
        self.session.flush()
        self.session.execute(
            delete(Sememe).where(
                ~select(SenseSememe.id)
                .where(SenseSememe.sememe_id == Sememe.id)
                .exists()
            )
        )
        sememe_count = int(self.session.scalar(select(func.count(Sememe.id))) or 0)

        run.finished_at = datetime.now(UTC)
        run.success = True
        run.senses_read = counters["read"]
        run.senses_imported = counters["imported"]
        run.senses_rejected = counters["rejected"]
        run.sememes_imported = sememe_count
        run.words_created = counters["words"]
        run.senses_removed = len(stale_ids)
        self.session.flush()
        return HownetImportResult(
            source_signature=signature,
            senses_read=counters["read"],
            senses_imported=counters["imported"],
            senses_rejected=counters["rejected"],
            sememes_imported=sememe_count,
            words_created=counters["words"],
            senses_removed=len(stale_ids),
            import_run_id=run.id,
            rejected_examples=rejected_examples,
        )

    def _validated_senses(
        self,
        seen_ids: set[str],
        counters: dict[str, int],
        rejected_examples: list[dict[str, str]],
    ) -> Iterator[HownetSenseData]:
        for item in self.source.iter_senses():
            counters["read"] += 1
            reason: str | None = None
            if not item.sense_id.strip():
                reason = "missing sense id"
            elif item.sense_id in seen_ids:
                reason = "duplicate sense id"
            elif not normalize_chinese(item.zh_word):
                reason = "missing Chinese word"
            if reason is not None:
                counters["rejected"] += 1
                if len(rejected_examples) < 20:
                    rejected_examples.append(
                        {"sense_id": item.sense_id, "reason": reason}
                    )
                continue
            seen_ids.add(item.sense_id)
            yield item

    def _import_batch(
        self,
        batch: list[HownetSenseData],
        sememes: dict[tuple[str, str], Sememe],
    ) -> dict[str, int]:
        normalized_by_sense = {
            item.sense_id: normalize_chinese(item.zh_word) for item in batch
        }
        normalized_words = set(normalized_by_sense.values())
        words = {
            word.normalized: word
            for word in self.session.scalars(
                select(Word).where(Word.normalized.in_(normalized_words))
            ).all()
        }
        words_created = 0
        for item in batch:
            normalized = normalized_by_sense[item.sense_id]
            if normalized not in words:
                word = Word(simplified=item.zh_word, normalized=normalized)
                self.session.add(word)
                words[normalized] = word
                words_created += 1
        self.session.flush()

        ids = [item.sense_id for item in batch]
        senses = {
            sense.source_sense_id: sense
            for sense in self.session.scalars(
                select(Sense).where(
                    Sense.source == SOURCE,
                    Sense.source_sense_id.in_(ids),
                )
            ).all()
        }
        for item in batch:
            values: dict[str, Any] = {
                "word_id": words[normalized_by_sense[item.sense_id]].id,
                "zh_gloss": item.zh_word,
                "en_gloss": item.en_word,
                "zh_pos": item.zh_pos,
                "en_pos": item.en_pos,
                "definition": item.definition,
                "sentiment": item.sentiment,
                "examples_zh_json": item.examples_zh,
                "examples_en_json": item.examples_en,
                "remarks": item.remarks,
                "sememe_tree_json": [node.to_dict() for node in item.sememe_tree],
            }
            sense = senses.get(item.sense_id)
            if sense is None:
                sense = Sense(
                    source=SOURCE,
                    source_sense_id=item.sense_id,
                    **values,
                )
                self.session.add(sense)
                senses[item.sense_id] = sense
            else:
                for name, value in values.items():
                    setattr(sense, name, value)
        self.session.flush()

        sense_ids = [sense.id for sense in senses.values()]
        self.session.execute(delete(SenseSememe).where(SenseSememe.sense_id.in_(sense_ids)))

        created_sememes = 0
        for item in batch:
            sense = senses[item.sense_id]
            for index, node in enumerate(item.sememe_tree):
                created_sememes += self._add_node(
                    sense,
                    node,
                    sememes,
                    tree_path=str(index),
                    depth=0,
                    parent=None,
                )
        return {"words": words_created, "sememes": created_sememes}

    def _add_node(
        self,
        sense: Sense,
        node: HownetSememeNode,
        sememes: dict[tuple[str, str], Sememe],
        *,
        tree_path: str,
        depth: int,
        parent: SenseSememe | None,
    ) -> int:
        key = (node.name_en, node.name_zh)
        sememe = sememes.get(key)
        created = 0
        if sememe is None:
            sememe = Sememe(
                name_en=node.name_en,
                name_zh=node.name_zh,
                frequency=node.frequency,
            )
            self.session.add(sememe)
            sememes[key] = sememe
            created = 1
        elif node.frequency > sememe.frequency:
            sememe.frequency = node.frequency

        positioned = SenseSememe(
            sense=sense,
            sememe=sememe,
            parent=parent,
            role=node.role,
            depth=depth,
            tree_path=tree_path,
        )
        self.session.add(positioned)
        for index, child in enumerate(node.children):
            created += self._add_node(
                sense,
                child,
                sememes,
                tree_path=f"{tree_path}.{index}",
                depth=depth + 1,
                parent=positioned,
            )
        return created

    def _unchanged_result(self, signature: str) -> HownetImportResult | None:
        previous = self.session.scalars(
            select(HownetImportRun)
            .where(
                HownetImportRun.source_signature == signature,
                HownetImportRun.success.is_(True),
            )
            .order_by(HownetImportRun.finished_at.desc())
            .limit(1)
        ).first()
        if previous is None:
            return None
        sense_count = int(
            self.session.scalar(
                select(func.count(Sense.id)).where(Sense.source == SOURCE)
            )
            or 0
        )
        if sense_count != previous.senses_imported:
            return None
        return HownetImportResult(
            source_signature=signature,
            senses_read=previous.senses_read,
            senses_imported=previous.senses_imported,
            senses_rejected=previous.senses_rejected,
            sememes_imported=previous.sememes_imported,
            words_created=0,
            senses_removed=0,
            import_run_id=previous.id,
            unchanged=True,
        )


def _batched[T](items: Iterable[T], size: int) -> Iterator[list[T]]:
    batch: list[T] = []
    for item in items:
        batch.append(item)
        if len(batch) == size:
            yield batch
            batch = []
    if batch:
        yield batch
