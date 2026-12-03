# Copyright 2026 Shaman contributors

from __future__ import annotations

import re
import sqlite3
import unicodedata
from contextlib import closing
from datetime import date
from typing import TYPE_CHECKING, Final

from shaman._files import read_text
from shaman.models import IndexStats, SearchHit
from shaman.prompts import split_frontmatter

if TYPE_CHECKING:
    from collections.abc import Iterable
    from pathlib import Path

    from shaman._files import FilePair
    from shaman.models import SearchScope

_SCHEMA_VERSION: Final = 1
_MATCH: Final = """
    SELECT docs_fts.raw_path, docs_fts.doc_date, i.objective_mtime_ns,
           bm25(docs_fts, 0.0, 0.0, 1.0, 1.0) AS score,
           highlight(docs_fts, 2, '[', ']') <> raw_body AS in_raw,
           highlight(docs_fts, 3, '[', ']') <> objective_body AS in_objective,
           snippet(docs_fts, 2, '[', ']', '…', 24) AS raw_snippet,
           snippet(docs_fts, 3, '[', ']', '…', 24) AS objective_snippet
    FROM docs_fts JOIN indexed_docs i ON docs_fts.rowid = i.rowid
    WHERE docs_fts MATCH :query
      AND (:since IS NULL OR i.doc_date >= :since)
      AND (:until IS NULL OR i.doc_date <= :until)
    ORDER BY score, i.doc_date DESC, i.raw_path
    LIMIT :limit
"""


def _schema(db: sqlite3.Connection) -> None:
    if db.execute("PRAGMA user_version").fetchone()[0] == _SCHEMA_VERSION:
        return
    db.execute("DROP TABLE IF EXISTS docs_fts")
    db.execute("DROP TABLE IF EXISTS indexed_docs")
    db.execute(
        """CREATE TABLE indexed_docs (
               raw_path TEXT PRIMARY KEY, doc_date TEXT NOT NULL,
               raw_mtime_ns INTEGER NOT NULL, raw_size INTEGER NOT NULL,
               objective_mtime_ns INTEGER, objective_size INTEGER)""",
    )
    db.execute(
        """CREATE VIRTUAL TABLE docs_fts USING fts5(
               raw_path UNINDEXED, doc_date UNINDEXED, raw_body, objective_body,
               tokenize='porter unicode61')""",
    )
    db.execute("PRAGMA user_version = 1")


def _metadata(pair: FilePair) -> tuple[str, int, int, int | None, int | None]:
    objective = pair.objective_stat
    return (
        pair.entry.doc_date.isoformat(),
        pair.raw_stat.st_mtime_ns,
        pair.raw_stat.st_size,
        objective.st_mtime_ns if objective else None,
        objective.st_size if objective else None,
    )


def sync(database: Path, pairs: Iterable[FilePair]) -> IndexStats:
    """Update both search columns and their metadata in one transaction."""
    added = updated = unchanged = 0
    with closing(sqlite3.connect(database)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        _schema(db)
        previous = {
            row[0]: row[1:]
            for row in db.execute(
                """SELECT raw_path, rowid, doc_date, raw_mtime_ns, raw_size,
                          objective_mtime_ns, objective_size FROM indexed_docs""",
            )
        }
        for pair in pairs:
            path = pair.entry.raw_path
            old = previous.pop(path, None)
            meta = _metadata(pair)
            if old is not None and old[1:] == meta:
                unchanged += 1
                continue
            if old is None:
                added += 1
            else:
                db.execute("DELETE FROM docs_fts WHERE rowid = ?", (old[0],))
                updated += 1
            rowid = db.execute(
                """INSERT OR REPLACE INTO indexed_docs
                   (raw_path, doc_date, raw_mtime_ns, raw_size, objective_mtime_ns, objective_size)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (path, *meta),
            ).lastrowid
            body = split_frontmatter(read_text(pair.objective))[1] if pair.objective else ""
            db.execute(
                """INSERT INTO docs_fts (rowid, raw_path, doc_date, raw_body, objective_body)
                   VALUES (?, ?, ?, ?, ?)""",
                (rowid, path, meta[0], read_text(pair.raw), body),
            )
        removed = [(row[0],) for row in previous.values()]
        db.executemany("DELETE FROM docs_fts WHERE rowid = ?", removed)
        db.executemany("DELETE FROM indexed_docs WHERE rowid = ?", removed)
    return IndexStats(added, updated, len(removed), unchanged)


def _hit(row: sqlite3.Row) -> SearchHit:
    path = str(row["raw_path"])
    linked = row["objective_mtime_ns"] is not None
    matched: SearchScope = "raw" if row["in_raw"] else "objective"
    if row["in_raw"] and row["in_objective"]:
        matched = "both"
    return SearchHit(
        path,
        date.fromisoformat(row["doc_date"]),
        "objective/" + path.removeprefix("raw/") if linked else None,
        row["score"],
        matched,
        row["raw_snippet"],
        row["objective_snippet"] if linked else None,
    )


def search(  # noqa: PLR0913 -- Keep the public search filters as named arguments.
    database: Path,
    query: str,
    *,
    scope: SearchScope,
    since: date | None,
    until: date | None,
    limit: int,
) -> list[SearchHit]:
    """Search quoted terms and return excerpts with their original raw paths."""
    terms = re.findall(r"[^\W_]+", unicodedata.normalize("NFC", query))
    if not terms:
        return []
    expr = " AND ".join(f'"{term}"' for term in terms)
    if scope != "both":
        expr = f"{scope}_body : ({expr})"
    params = {
        "query": expr,
        "since": since.isoformat() if since else None,
        "until": until.isoformat() if until else None,
        "limit": limit,
    }
    with closing(sqlite3.connect(database)) as db:
        db.row_factory = sqlite3.Row
        return [_hit(row) for row in db.execute(_MATCH, params)]
