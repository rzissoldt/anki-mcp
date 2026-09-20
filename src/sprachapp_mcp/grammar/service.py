"""Sample HSK grammar structures for agent sentence planning."""

from __future__ import annotations

import random
from collections import defaultdict

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from sprachapp_mcp.db.models import GrammarPoint
from sprachapp_mcp.errors import GrammarUnavailableError
from sprachapp_mcp.grammar.contracts import (
    ListedSentenceStructure,
    ListStructuresRequest,
    ListStructuresResponse,
    SampleFocusRequest,
    SampleFrameRequest,
    SampleSentenceStructureRequest,
    SampleSentenceStructureResponse,
    SentenceStructure,
    StructureRole,
)
from sprachapp_mcp.grammar.hints import GrammarHintsOverlay, default_grammar_hints
from sprachapp_mcp.grammar.roles import GrammarRolesOverlay, default_grammar_roles

STRUCTURE_KIND = "structure"


class GrammarService:
    """Offline sampling over imported HSK grammar rules."""

    def __init__(
        self,
        session: Session,
        hints: GrammarHintsOverlay | None = None,
        roles: GrammarRolesOverlay | None = None,
    ) -> None:
        self.session = session
        self.hints = hints if hints is not None else default_grammar_hints()
        self.roles = roles if roles is not None else default_grammar_roles()

    def list_structures(self, request: ListStructuresRequest) -> ListStructuresResponse:
        """Return the full structure catalog (optionally capped by max HSK level)."""
        stmt = select(GrammarPoint).where(GrammarPoint.kind == STRUCTURE_KIND)
        if request.max_hsk_level is not None:
            stmt = stmt.where(GrammarPoint.hsk_level <= request.max_hsk_level)
        stmt = stmt.order_by(GrammarPoint.hsk_level.asc(), GrammarPoint.id.asc())

        structures: list[ListedSentenceStructure] = []
        for point in self.session.scalars(stmt).all():
            labels = self.hints.labels_for(
                hsk_level=point.hsk_level,
                category=point.category,
                subcategory=point.subcategory,
                detail=point.detail,
                content=point.content,
            )
            role_labels = self.roles.labels_for(
                hsk_level=point.hsk_level,
                category=point.category,
                subcategory=point.subcategory,
                detail=point.detail,
                content=point.content,
            )
            structures.append(
                ListedSentenceStructure(
                    id=point.id,
                    hsk_level=point.hsk_level,
                    band_label=point.band_label,
                    pattern=point.pattern,
                    category=point.category,
                    subcategory=point.subcategory,
                    detail=point.detail,
                    hint_de=labels.hint_de,
                    category_de=labels.category_de,
                    subcategory_de=labels.subcategory_de,
                    role=role_labels.role,
                    family=role_labels.family,
                )
            )
        return ListStructuresResponse(structures=structures)

    def sample_frame(self, request: SampleFrameRequest) -> SampleSentenceStructureResponse:
        return self._sample_by_role(
            role="core",
            max_hsk_level=request.max_hsk_level,
            count=request.count,
            seed=request.seed,
            ids=request.ids,
            stratify_families=False,
        )

    def sample_focus(self, request: SampleFocusRequest) -> SampleSentenceStructureResponse:
        return self._sample_by_role(
            role="focus",
            max_hsk_level=request.max_hsk_level,
            count=request.count,
            seed=request.seed,
            ids=request.ids,
            stratify_families=True,
        )

    def sample(self, request: SampleSentenceStructureRequest) -> SampleSentenceStructureResponse:
        """Legacy mixed-pool sampler (uniform over all structures)."""
        stmt = select(GrammarPoint).where(
            GrammarPoint.kind == STRUCTURE_KIND,
            GrammarPoint.hsk_level <= request.max_hsk_level,
        )
        warnings: list[str] = []
        pool, id_warnings = self._resolve_pool(stmt, request.ids, request.categories)
        warnings.extend(id_warnings)

        if not pool:
            raise GrammarUnavailableError(
                "No HSK grammar structures available at or below the requested level. "
                "Import the vendored catalog with `sprachapp hsk-grammar import`."
            )

        rng = random.Random(request.seed)
        take = min(request.count, len(pool))
        if take < request.count:
            warnings.append(
                f"Only {take} structure(s) available at or below HSK {request.max_hsk_level}."
            )
        chosen = rng.sample(pool, k=take)
        return SampleSentenceStructureResponse(
            structures=[self._to_sentence_structure(point) for point in chosen],
            warnings=warnings,
        )

    def _sample_by_role(
        self,
        *,
        role: StructureRole,
        max_hsk_level: int,
        count: int,
        seed: int | None,
        ids: list[int] | None,
        stratify_families: bool,
    ) -> SampleSentenceStructureResponse:
        stmt = select(GrammarPoint).where(
            GrammarPoint.kind == STRUCTURE_KIND,
            GrammarPoint.hsk_level <= max_hsk_level,
        )
        warnings: list[str] = []
        pool, id_warnings = self._resolve_pool(stmt, ids, categories=None)
        warnings.extend(id_warnings)

        role_pool: list[GrammarPoint] = []
        for point in pool:
            labels = self.roles.labels_for(
                hsk_level=point.hsk_level,
                category=point.category,
                subcategory=point.subcategory,
                detail=point.detail,
                content=point.content,
            )
            if labels.role == role:
                role_pool.append(point)

        if not role_pool:
            raise GrammarUnavailableError(
                f"No HSK grammar structures with role={role} available at or below "
                f"HSK {max_hsk_level}."
            )

        rng = random.Random(seed)
        if stratify_families:
            chosen = self._sample_stratified_by_family(role_pool, count=count, rng=rng)
        else:
            take = min(count, len(role_pool))
            chosen = rng.sample(role_pool, k=take)

        if len(chosen) < count:
            warnings.append(
                f"Only {len(chosen)} {role} structure(s) available at or below "
                f"HSK {max_hsk_level}."
            )

        return SampleSentenceStructureResponse(
            structures=[self._to_sentence_structure(point) for point in chosen],
            warnings=warnings,
        )

    def _sample_stratified_by_family(
        self,
        pool: list[GrammarPoint],
        *,
        count: int,
        rng: random.Random,
    ) -> list[GrammarPoint]:
        """Pick families without replacement, then one structure per family."""
        by_family: dict[str, list[GrammarPoint]] = defaultdict(list)
        for point in pool:
            labels = self.roles.labels_for(
                hsk_level=point.hsk_level,
                category=point.category,
                subcategory=point.subcategory,
                detail=point.detail,
                content=point.content,
            )
            family = labels.family or "_unknown"
            by_family[family].append(point)

        families = list(by_family.keys())
        rng.shuffle(families)
        take_families = families[: min(count, len(families))]
        chosen: list[GrammarPoint] = []
        for family in take_families:
            members = by_family[family]
            chosen.append(rng.choice(members))
        return chosen

    def _resolve_pool(
        self,
        stmt: Select[tuple[GrammarPoint]],
        ids: list[int] | None,
        categories: list[str] | None,
    ) -> tuple[list[GrammarPoint], list[str]]:
        warnings: list[str] = []
        if ids is not None:
            unique_ids = list(dict.fromkeys(ids))
            if unique_ids:
                known_structure_ids = set(
                    self.session.scalars(
                        select(GrammarPoint.id).where(
                            GrammarPoint.kind == STRUCTURE_KIND,
                            GrammarPoint.id.in_(unique_ids),
                        )
                    ).all()
                )
                missing = [
                    point_id for point_id in unique_ids if point_id not in known_structure_ids
                ]
                if missing:
                    warnings.append(
                        "Unknown grammar_point_ids ignored: "
                        + ", ".join(str(point_id) for point_id in missing)
                    )
                filtered = stmt.where(GrammarPoint.id.in_(unique_ids))
                if categories:
                    filtered = filtered.where(GrammarPoint.category.in_(categories))
                pool = list(self.session.scalars(filtered).all())
            else:
                pool = []
        else:
            filtered = stmt
            if categories:
                filtered = filtered.where(GrammarPoint.category.in_(categories))
            pool = list(self.session.scalars(filtered).all())
        return pool, warnings

    def _to_sentence_structure(self, point: GrammarPoint) -> SentenceStructure:
        labels = self.roles.labels_for(
            hsk_level=point.hsk_level,
            category=point.category,
            subcategory=point.subcategory,
            detail=point.detail,
            content=point.content,
        )
        return SentenceStructure(
            id=point.id,
            hsk_level=point.hsk_level,
            pattern=point.pattern,
            category=point.category,
            role=labels.role,
            family=labels.family,
        )

    def stats(self) -> dict[str, int]:
        total = int(self.session.scalar(select(func.count(GrammarPoint.id))) or 0)
        structures = int(
            self.session.scalar(
                select(func.count(GrammarPoint.id)).where(GrammarPoint.kind == STRUCTURE_KIND)
            )
            or 0
        )
        return {
            "grammar_points": total,
            "grammar_structures": structures,
        }
