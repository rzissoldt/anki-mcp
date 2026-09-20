"""Command-line interface for SprachApp MCP."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

from sprachapp_mcp.anki.factory import create_anki_provider
from sprachapp_mcp.anki.sync import AnkiSyncService
from sprachapp_mcp.config import clear_settings_cache, get_settings
from sprachapp_mcp.db.repository import AnkiRepository
from sprachapp_mcp.db.schema import create_all, upgrade_head
from sprachapp_mcp.db.session import init_db, session_scope
from sprachapp_mcp.errors import SprachAppError
from sprachapp_mcp.grammar.importer import GrammarImporter
from sprachapp_mcp.grammar.service import GrammarService
from sprachapp_mcp.hownet.client import OpenHownetSource
from sprachapp_mcp.hownet.importer import HownetImporter
from sprachapp_mcp.hownet.service import HownetService
from sprachapp_mcp.logging_config import configure_logging
from sprachapp_mcp.subtlex.importer import SubtlexImporter
from sprachapp_mcp.subtlex.service import SubtlexService

app = typer.Typer(
    name="sprachapp",
    help="Local Anki vocabulary engine and MCP toolkit.",
    no_args_is_help=True,
)
anki_app = typer.Typer(help="Anki connection and sync commands.")
db_app = typer.Typer(help="Local database commands.")
subtlex_app = typer.Typer(help="Import and inspect local SUBTLEX-CH data.")
hownet_app = typer.Typer(help="Set up, import, and inspect local OpenHowNet data.")
hsk_grammar_app = typer.Typer(help="Import and sample HSK syllabus grammar rules.")
setup_app = typer.Typer(help="Download and prepare local lexical resources.")
app.add_typer(anki_app, name="anki")
app.add_typer(db_app, name="db")
app.add_typer(subtlex_app, name="subtlex")
app.add_typer(hownet_app, name="hownet")
app.add_typer(hsk_grammar_app, name="hsk-grammar")
app.add_typer(setup_app, name="setup")

console = Console()
err_console = Console(stderr=True)


def _bootstrap() -> None:
    clear_settings_cache()
    settings = get_settings()
    configure_logging(settings.log_level)
    init_db(settings)
    # Prefer migrations when possible; fall back to create_all for fresh sqlite files.
    try:
        upgrade_head(settings.database_url)
    except Exception:
        create_all(init_db(settings))


@anki_app.command("status")
def anki_status(
    as_json: Annotated[bool, typer.Option("--json", help="Emit JSON")] = False,
) -> None:
    """Check Anki provider connectivity and list decks."""
    _bootstrap()
    settings = get_settings()
    provider = create_anki_provider(settings)
    try:
        status = provider.status()
        last_sync = None
        with session_scope() as session:
            run = AnkiRepository(session).get_last_successful_sync()
            if run is not None and run.finished_at is not None:
                last_sync = run.finished_at.isoformat()

        payload = {
            "connected": status.connected,
            "provider": status.provider,
            "version": status.version,
            "message": status.message,
            "last_sync": last_sync,
            "decks": status.decks,
            "deck_filter": settings.anki_deck_filter,
        }
        if as_json:
            console.print_json(data=payload)
        elif status.connected:
            console.print(
                f"[green]Connected[/green] to {status.provider} "
                f"(version {status.version})"
            )
            console.print(f"Deck filter: {settings.anki_deck_filter or '(all)'}")
            console.print(f"Last sync: {last_sync or '(none)'}")
            console.print("Decks:")
            for deck in status.decks:
                marker = "*" if deck == settings.anki_deck_filter else "-"
                console.print(f"  {marker} {deck}")
        else:
            err_console.print(f"[red]ANKI_UNAVAILABLE[/red]: {status.message}")
            raise typer.Exit(code=1)
    finally:
        close = getattr(provider, "close", None)
        if callable(close):
            close()


@anki_app.command("decks")
def anki_decks(
    as_json: Annotated[bool, typer.Option("--json", help="Emit JSON")] = False,
) -> None:
    """List Anki decks."""
    _bootstrap()
    provider = create_anki_provider()
    try:
        decks = provider.list_decks()
        if as_json:
            console.print_json(data={"decks": decks})
        else:
            for deck in decks:
                console.print(deck)
    except SprachAppError as exc:
        err_console.print(f"[red]{exc.code}[/red]: {exc.message}")
        raise typer.Exit(code=1) from exc
    finally:
        close = getattr(provider, "close", None)
        if callable(close):
            close()


@anki_app.command("sync")
def anki_sync(
    deck: Annotated[
        str | None,
        typer.Option("--deck", help="Deck to sync (overrides ANKI_DECK_FILTER)"),
    ] = None,
    full: Annotated[bool, typer.Option("--full", help="Full sync with soft deletes")] = False,
    as_json: Annotated[bool, typer.Option("--json", help="Emit JSON")] = False,
) -> None:
    """Synchronize Anki notes and cards into the local database."""
    _bootstrap()
    settings = get_settings()
    provider = create_anki_provider(settings)
    mode = "full" if full else "incremental"
    try:
        with session_scope() as session:
            result = AnkiSyncService(provider, session, settings).sync(deck=deck, mode=mode)
        payload = result.to_dict()
        if as_json:
            console.print_json(data=payload)
        else:
            if result.success:
                console.print(f"[green]Sync OK[/green] ({result.mode}, deck={result.deck})")
            else:
                err_console.print(
                    f"[red]{result.error_code or 'SYNC_FAILED'}[/red]: {result.error}"
                )
            console.print(
                "Notes: "
                f"scanned={result.notes_scanned} new={result.notes_new} "
                f"updated={result.notes_updated} unchanged={result.notes_unchanged} "
                f"deactivated={result.notes_deactivated} mapping_errors={result.mapping_errors}"
            )
            console.print(
                "Cards: "
                f"scanned={result.cards_scanned} new={result.cards_new} "
                f"updated={result.cards_updated} unchanged={result.cards_unchanged} "
                f"deactivated={result.cards_deactivated}"
            )
        if not result.success:
            raise typer.Exit(code=1)
    except SprachAppError as exc:
        err_console.print(f"[red]{exc.code}[/red]: {exc.message}")
        raise typer.Exit(code=1) from exc
    finally:
        close = getattr(provider, "close", None)
        if callable(close):
            close()


@db_app.command("stats")
def db_stats(
    as_json: Annotated[bool, typer.Option("--json", help="Emit JSON")] = False,
) -> None:
    """Show local database statistics."""
    _bootstrap()
    with session_scope() as session:
        stats = AnkiRepository(session).stats()
        subtlex_stats = SubtlexService(session).stats()
        hownet_stats = HownetService(session).stats()
        grammar_stats = GrammarService(session).stats()
        last = AnkiRepository(session).get_last_successful_sync()
        payload = {
            **stats,
            **subtlex_stats,
            **hownet_stats,
            **grammar_stats,
            "last_successful_sync": last.finished_at.isoformat()
            if last and last.finished_at
            else None,
        }
    if as_json:
        console.print_json(data=payload)
    else:
        table = Table(title="Local DB Stats")
        table.add_column("Metric")
        table.add_column("Value")
        for key, value in payload.items():
            if isinstance(value, str | int | type(None)):
                rendered = str(value)
            else:
                rendered = json.dumps(value)
            table.add_row(key, rendered)
        console.print(table)


@setup_app.command("hownet")
def setup_hownet() -> None:
    """Download OpenHowNet core resources into the configured local directory."""
    clear_settings_cache()
    settings = get_settings()
    configure_logging(settings.log_level)
    source = OpenHownetSource(settings.hownet_data_dir)
    try:
        source.download()
        signature = source.resource_signature()
        console.print(
            f"[green]OpenHowNet setup OK[/green]: {settings.hownet_data_dir} "
            f"(signature {signature[:12]})"
        )
    except SprachAppError as exc:
        err_console.print(f"[red]{exc.code}[/red]: {exc.message}")
        raise typer.Exit(code=1) from exc


@hownet_app.command("import")
def hownet_import(
    as_json: Annotated[bool, typer.Option("--json", help="Emit JSON")] = False,
) -> None:
    """Import local OpenHowNet senses and sememe trees into SQLite."""
    _bootstrap()
    settings = get_settings()
    try:
        with session_scope() as session:
            result = HownetImporter(
                session,
                OpenHownetSource(settings.hownet_data_dir),
            ).import_all()
        payload = result.to_dict()
        if as_json:
            console.print_json(data=payload)
        elif result.unchanged:
            console.print(
                f"[green]OpenHowNet unchanged[/green]: "
                f"{result.senses_imported} senses already loaded"
            )
        else:
            console.print(
                f"[green]OpenHowNet import OK[/green]: "
                f"senses={result.senses_imported} rejected={result.senses_rejected} "
                f"sememes={result.sememes_imported} words_created={result.words_created} "
                f"removed={result.senses_removed}"
            )
    except SprachAppError as exc:
        err_console.print(f"[red]{exc.code}[/red]: {exc.message}")
        raise typer.Exit(code=1) from exc


@hownet_app.command("inspect")
def hownet_inspect(
    word: Annotated[str, typer.Argument(help="Chinese word to inspect")],
    as_json: Annotated[bool, typer.Option("--json", help="Emit JSON")] = False,
) -> None:
    """Inspect imported OpenHowNet senses for one word."""
    _bootstrap()
    with session_scope() as session:
        result = HownetService(session).inspect(word)
    payload = {
        "word": word,
        "hownet": result.to_dict() if result is not None else None,
        "semantic_confidence": 1.0 if result is not None else 0.0,
    }
    if as_json:
        console.print_json(data=payload)
    elif result is None:
        console.print(f"No OpenHowNet entry found for {word}.")
    else:
        table = Table(title=f"OpenHowNet: {result.word}")
        table.add_column("Sense")
        table.add_column("English")
        table.add_column("POS")
        table.add_column("Sememes")
        for sense in result.senses:
            table.add_row(
                sense.sense_id,
                sense.en_word,
                sense.zh_pos or sense.en_pos or "—",
                ", ".join(str(item["name_en"]) for item in sense.sememe_list),
            )
        console.print(table)


@hsk_grammar_app.command("import")
def hsk_grammar_import(
    source: Annotated[
        Path | None,
        typer.Argument(help="Directory with HSK *.json grammar files"),
    ] = None,
    force: Annotated[
        bool,
        typer.Option("--force", help="Re-import even if source SHA is unchanged"),
    ] = False,
    as_json: Annotated[bool, typer.Option("--json", help="Emit JSON")] = False,
) -> None:
    """Import vendored HSK 3.0 syllabus grammar rules into SQLite."""
    _bootstrap()
    settings = get_settings()
    selected = source or settings.hsk_grammar_dir
    try:
        with session_scope() as session:
            result = GrammarImporter(session).import_directory(selected, force=force)
        payload = result.to_dict()
        if as_json:
            console.print_json(data=payload)
        elif result.unchanged:
            console.print(
                f"[green]HSK grammar unchanged[/green]: "
                f"{result.rows_imported} rules already loaded"
            )
        else:
            console.print(
                f"[green]HSK grammar import OK[/green]: "
                f"files={result.files_read} imported={result.rows_imported} "
                f"rejected={result.rows_rejected} removed={result.rows_removed}"
            )
            for rejected in result.rejected_examples:
                console.print(
                    f"  {rejected['source_file']}: {rejected['reason']}",
                    style="yellow",
                )
    except SprachAppError as exc:
        err_console.print(f"[red]{exc.code}[/red]: {exc.message}")
        raise typer.Exit(code=1) from exc


@hsk_grammar_app.command("classify-roles")
def hsk_grammar_classify_roles(
    source: Annotated[
        Path | None,
        typer.Argument(help="Directory with HSK *.json grammar files"),
    ] = None,
    output: Annotated[
        Path | None,
        typer.Option("--output", help="Write path (default: <dir>/roles.json)"),
    ] = None,
    heuristic: Annotated[
        bool,
        typer.Option(
            "--heuristic",
            help="Skip LLM; use deterministic bootstrap classifier",
        ),
    ] = False,
    batch_size: Annotated[
        int,
        typer.Option("--batch-size", help="Structures per LLM request"),
    ] = 40,
) -> None:
    """Classify structures into role+family and write roles.json overlay."""
    from collections import Counter

    from sprachapp_mcp.grammar.classify_roles import (
        chat_env_from_environ,
        classify_structures_heuristic,
        classify_structures_llm,
        load_structure_rows,
        write_roles_overlay,
    )

    _bootstrap()
    settings = get_settings()
    selected = (source or settings.hsk_grammar_dir).expanduser().resolve()
    out_path = (output or (selected / "roles.json")).expanduser().resolve()
    rows = load_structure_rows(selected)
    if not rows:
        err_console.print("[red]No kind=structure rows found[/red]")
        raise typer.Exit(code=1)

    try:
        if heuristic:
            entries = classify_structures_heuristic(rows)
            mode = "heuristic"
        else:
            api_url, model, api_key = chat_env_from_environ()
            console.print(
                f"Classifying {len(rows)} structures via LLM "
                f"(model={model}, batch={batch_size})…"
            )
            entries = classify_structures_llm(
                rows,
                api_url=api_url,
                model=model,
                api_key=api_key,
                batch_size=batch_size,
            )
            mode = "llm"
    except Exception as exc:
        err_console.print(f"[red]classify-roles failed[/red]: {exc}")
        raise typer.Exit(code=1) from exc

    write_roles_overlay(out_path, entries)
    role_counts = Counter(item["role"] for item in entries)
    family_counts = Counter(item["family"] for item in entries)
    console.print(
        f"[green]Wrote {len(entries)} roles[/green] ({mode}) → {out_path}"
    )
    console.print(f"  roles: {dict(role_counts)}")
    console.print(f"  families: {dict(sorted(family_counts.items()))}")


@subtlex_app.command("import")
def subtlex_import(
    source: Annotated[
        Path | None,
        typer.Argument(help="Combined SUBTLEX-CH UTF-8 file or ZIP"),
    ] = None,
    as_json: Annotated[bool, typer.Option("--json", help="Emit JSON")] = False,
) -> None:
    """Import the combined SUBTLEX-CH word frequency and POS dataset."""
    _bootstrap()
    settings = get_settings()
    selected_source = source or settings.subtlex_path
    if selected_source is None:
        err_console.print(
            "[red]SUBTLEX_IMPORT_ERROR[/red]: Provide SOURCE or configure SUBTLEX_PATH."
        )
        raise typer.Exit(code=2)
    try:
        with session_scope() as session:
            result = SubtlexImporter(session).import_file(selected_source)
        payload = result.to_dict()
        if as_json:
            console.print_json(data=payload)
        elif result.unchanged:
            console.print(
                f"[green]SUBTLEX unchanged[/green]: {result.rows_imported} entries already loaded"
            )
        else:
            console.print(
                f"[green]SUBTLEX import OK[/green]: imported={result.rows_imported} "
                f"rejected={result.rows_rejected} words_created={result.words_created} "
                f"removed={result.entries_removed}"
            )
            for rejected in result.rejected_examples:
                console.print(
                    f"  row {rejected['source_row']}: {rejected['reason']}",
                    style="yellow",
                )
    except SprachAppError as exc:
        err_console.print(f"[red]{exc.code}[/red]: {exc.message}")
        raise typer.Exit(code=1) from exc


@subtlex_app.command("inspect")
def subtlex_inspect(
    word: Annotated[str, typer.Argument(help="Chinese word to inspect")],
    as_json: Annotated[bool, typer.Option("--json", help="Emit JSON")] = False,
) -> None:
    """Inspect locally imported SUBTLEX data for one word."""
    _bootstrap()
    with session_scope() as session:
        result = SubtlexService(session).inspect(word)
    payload = {"word": word, "subtlex": result.to_dict() if result is not None else None}
    if as_json:
        console.print_json(data=payload)
    elif result is None:
        console.print(f"No SUBTLEX entry found for {word}.")
    else:
        table = Table(title=f"SUBTLEX-CH: {result.word}")
        table.add_column("Metric")
        table.add_column("Value")
        for key, value in result.to_dict().items():
            table.add_row(key, json.dumps(value, ensure_ascii=False) if value is not None else "—")
        console.print(table)


@db_app.command("upgrade")
def db_upgrade() -> None:
    """Apply database migrations."""
    clear_settings_cache()
    settings = get_settings()
    configure_logging(settings.log_level)
    init_db(settings)
    upgrade_head(settings.database_url)
    console.print("[green]Database migrated to head[/green]")


if __name__ == "__main__":
    app()
