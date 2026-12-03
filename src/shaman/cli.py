# Copyright 2026 Shaman contributors

from __future__ import annotations

import argparse
import os
import sqlite3
import sys
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING

from shaman import TIMEFRAMES, ShamanStore

if TYPE_CHECKING:
    from collections.abc import Sequence


def _date(value: str) -> date:
    result = date.fromisoformat(value)
    if result.isoformat() != value:
        msg = "Use a date in YYYY-MM-DD format."
        raise argparse.ArgumentTypeError(msg)
    return result


def _date_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--since", type=_date, metavar="YYYY-MM-DD", help="First source date.")
    parser.add_argument("--until", type=_date, metavar="YYYY-MM-DD", help="Last source date.")


def _init(store: ShamanStore, _: argparse.Namespace) -> str:
    store.init_vault()
    return f"Initialized {store.root}\n"


def _log(store: ShamanStore, args: argparse.Namespace) -> str:
    return store.log_raw(args.text).relative_to(store.root).as_posix() + "\n"


def _search(store: ShamanStore, args: argparse.Namespace) -> str:
    hits = store.search_raw(
        args.query,
        limit=args.limit,
        since=args.since,
        until=args.until,
        scope=args.scope,
    )
    output: list[str] = []
    for hit in hits:
        output.extend(
            (
                (
                    f"{hit.raw_path}  {hit.doc_date}  score={hit.score:.6g}"
                    f"  matched_in={hit.matched_in}"
                ),
                f"  raw: {hit.raw_snippet.strip()}",
            )
        )
        if hit.objective_snippet is not None:
            output.append(f"  {hit.objective_path}: {hit.objective_snippet.strip()}")
    return "\n".join(output) + "\n" if output else "No matches.\n"


def _list(store: ShamanStore, args: argparse.Namespace) -> str:
    entries = store.list_raw(since=args.since, until=args.until)
    return "".join(
        f"{entry.doc_date}  {entry.raw_path}  objective={entry.objective_status}\n"
        for entry in entries
    )


def _read(store: ShamanStore, args: argparse.Namespace) -> str:
    doc = store.read_raw(args.target, include_objective=not args.no_objective)
    if doc.objective_text is None:
        return doc.raw_text
    return f"{doc.raw_text}\n\n# {doc.objective_path}\n\n{doc.objective_text}"


def _serve(store: ShamanStore, _: argparse.Namespace) -> str:
    from shaman.mcp_server import create_server  # noqa: PLC0415 -- Only the server needs FastMCP.

    create_server(store).run(transport="stdio", show_banner=False)
    return ""


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="shaman", description="Search and summarize a local memory vault."
    )
    parser.add_argument(
        "--dir",
        type=Path,
        help="Vault directory. The default is SHAMAN_DIR or the current directory.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser(
        "init", help="Create vault directories and summary templates."
    ).set_defaults(run=_init)
    log = commands.add_parser("log", help="Append a note to the UTC daily file.")
    log.add_argument("text")
    log.set_defaults(run=_log)
    search = commands.add_parser("search", help="Search original notes and their descriptions.")
    search.add_argument("query")
    search.add_argument("-n", "--limit", type=int, default=5)
    search.add_argument("--scope", choices=("both", "raw", "objective"), default="both")
    _date_options(search)
    search.set_defaults(run=_search)
    listing = commands.add_parser("list", help="List raw files and objective freshness.")
    _date_options(listing)
    listing.set_defaults(run=_list)
    read = commands.add_parser("read", help="Read a complete raw file.")
    read.add_argument("target")
    read.add_argument("--no-objective", action="store_true")
    read.set_defaults(run=_read)
    context = commands.add_parser("context", help="Show all six summaries.")
    context.set_defaults(run=lambda store, _: store.format_context() + "\n")
    objective = commands.add_parser("objective", help="Prepare a plain-language rewrite prompt.")
    objective.add_argument("target")
    objective.set_defaults(run=lambda store, args: store.prepare_objective(args.target) + "\n")
    rollup = commands.add_parser("rollup", help="Prepare a summary prompt for one timeframe.")
    rollup.add_argument("timeframe", choices=TIMEFRAMES)
    rollup.set_defaults(run=lambda store, args: store.prepare_rollup(args.timeframe) + "\n")
    commands.add_parser("mcp", help="Start the Model Context Protocol server.").set_defaults(
        run=_serve
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run one command against the requested vault."""
    args = _parser().parse_args(argv)
    try:
        store = ShamanStore(args.dir or os.environ.get("SHAMAN_DIR") or Path.cwd())
        output = args.run(store, args)
    except (OSError, ValueError, sqlite3.Error) as error:
        sys.stderr.write(f"shaman: {error}\n")
        return 1
    sys.stdout.write(output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
