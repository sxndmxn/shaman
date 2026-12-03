# Copyright 2026 Shaman contributors

from __future__ import annotations

import os
import sqlite3
from contextlib import closing
from datetime import UTC, date, datetime, timedelta, timezone
from typing import TYPE_CHECKING, Final

import pytest

from shaman import TIMEFRAMES, IndexStats, ShamanStore

if TYPE_CHECKING:
    from pathlib import Path

    from shaman import Timeframe

NOW: Final = datetime(2026, 12, 2, 12, tzinfo=UTC)
DAY: Final = NOW.date()


@pytest.fixture
def vault(tmp_path: Path) -> ShamanStore:
    """Create a fresh vault for each test."""
    store = ShamanStore(tmp_path / "vault")
    store.init_vault()
    return store


def _write(store: ShamanStore, path: str, text: str) -> Path:
    target = store.root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(text.encode())
    return target


def test_init_preserves_existing_files(vault: ShamanStore) -> None:
    """A second initialization must preserve existing notes and derived files."""
    paths = [
        _write(vault, name, "keep me")
        for name in ("raw/import.md", "objective/import.md", "headspace/weekly.md", ".gitignore")
    ]
    vault.init_vault()
    assert all(path.read_bytes() == b"keep me" for path in paths)
    assert {path.stem for path in (vault.root / "headspace").iterdir()} == set(TIMEFRAMES)
    yearly = vault.root / "headspace/yearly.md"
    assert "window_days: 365" in yearly.read_text()
    assert "## Tensions & Guardrails" in yearly.read_text()


def test_log_appends_original_text_on_utc_date(vault: ShamanStore) -> None:
    """A local date change must preserve both entries in the same UTC file."""
    original = b"Imported note\r\n"
    path = vault.root / "raw/2026-12-02.md"
    path.write_bytes(original)
    offset = timezone(timedelta(hours=-8))
    local = datetime(2026, 12, 1, 20, tzinfo=offset)
    assert vault.log_raw("  first\r\nline  ", now=local) == path
    first = path.read_bytes()
    vault.log_raw("second", now=NOW)
    assert first.startswith(original)
    assert b"2026-12-02T04:00:00Z\n\n  first\r\nline  " in first
    assert path.read_bytes().startswith(first)
    assert b"second" in path.read_bytes()[len(first) :]


def test_blank_log_leaves_raw_empty(vault: ShamanStore) -> None:
    """Reject blank text before creating a daily file."""
    with pytest.raises(ValueError, match="contain text"):
        vault.log_raw(" \t\n", now=NOW)
    assert not list((vault.root / "raw").iterdir())


def test_objective_search_returns_the_raw_source(vault: ShamanStore) -> None:
    """A literal term found only in the description must identify its original note."""
    _write(vault, "raw/import/2026-12-01.txt", "I rearranged the deck chairs.")
    _write(
        vault,
        "objective/import/2026-12-01.txt",
        "\ufeff---\r\nsource: privatekey\r\n---\r\nTask avoidance.",
    )
    hits = vault.search_raw("avoid")
    assert [hit.raw_path for hit in hits] == ["raw/import/2026-12-01.txt"]
    assert vault.search_raw("privatekey") == []
    hit = hits[0]
    assert hit.matched_in == "objective"
    assert hit.objective_path == "objective/import/2026-12-01.txt"
    assert hit.objective_snippet == "Task [avoidance]."
    assert "deck chairs" in hit.raw_snippet


def test_search_scopes_and_literal_terms(vault: ShamanStore) -> None:
    """Column filters must apply to punctuation-heavy terms after stemming."""
    _write(vault, "raw/2026-12-02.md", "cache queues")
    _write(vault, "objective/2026-12-02.md", "cache")
    _write(vault, "raw/2026-12-01.md", "other")
    _write(vault, "objective/2026-12-01.md", "cache queue")
    query = '"caches":(queue*)'
    assert [h.matched_in for h in vault.search_raw(query, scope="raw")] == ["raw"]
    assert [h.matched_in for h in vault.search_raw(query, scope="objective")] == ["objective"]
    hits = vault.search_raw(query)
    assert {h.matched_in for h in hits} == {"both", "objective"}
    assert vault.search_raw(":-*()") == []
    assert vault.search_raw("other OR caches") == []


def test_date_filters_include_both_endpoints(vault: ShamanStore) -> None:
    """Search and listing must use the same inclusive source dates."""
    for day in ("2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03"):
        _write(vault, f"raw/{day}.md", "match")
    start = date(2026, 12, 1)
    expected = [DAY, start]
    assert [e.doc_date for e in vault.list_raw(since=start, until=DAY)] == expected
    assert [h.doc_date for h in vault.search_raw("match", since=start, until=DAY)] == expected
    with pytest.raises(ValueError, match="start date"):
        vault.list_raw(since=DAY, until=start)


def test_bm25_order_and_limit(vault: ShamanStore) -> None:
    """The best match must precede a newer file with weaker evidence."""
    _write(vault, "raw/2026-12-01.md", "cache cache cache")
    _write(vault, "raw/2026-12-02.md", "cache and many other topics throughout the entry")
    hits = vault.search_raw("cache")
    assert [h.raw_path for h in hits] == ["raw/2026-12-01.md", "raw/2026-12-02.md"]
    assert hits[0].score < hits[1].score
    assert vault.search_raw("cache", limit=1) == hits[:1]


def test_sync_tracks_changes_to_either_file(vault: ShamanStore) -> None:
    """A change to either file must replace both cached columns as one pair."""
    raw = _write(vault, "raw/a.md", "original")
    assert vault.sync_index() == IndexStats(1, 0, 0, 0)
    assert vault.sync_index() == IndexStats(0, 0, 0, 1)
    raw.write_text("revised note")
    assert vault.sync_index().updated == 1
    assert vault.search_raw("original") == []
    obj = _write(vault, "objective/a.md", "first description")
    assert vault.sync_index().updated == 1
    assert len(vault.search_raw("first")) == 1
    obj.write_text("replacement")
    assert vault.search_raw("first") == []
    assert len(vault.search_raw("replacement")) == 1
    obj.unlink()
    assert vault.search_raw("replacement") == []
    assert vault.search_raw("revised")[0].objective_path is None
    obj.write_text("orphan")
    raw.unlink()
    assert vault.sync_index().deleted == 1
    assert vault.search_raw("revised") == vault.search_raw("orphan") == []


def test_schema_change_rebuilds_both_columns(vault: ShamanStore) -> None:
    """A different database version must rebuild even unchanged source pairs."""
    _write(vault, "raw/a.md", "source")
    _write(vault, "objective/a.md", "companion")
    vault.sync_index()
    with closing(sqlite3.connect(vault.root / ".shaman_bm25.db")) as db, db:
        db.execute("DELETE FROM docs_fts")
        db.execute("PRAGMA user_version = 99")
    assert [h.matched_in for h in vault.search_raw("source companion")] == ["both"]


def test_failed_sync_preserves_previous_index(vault: ShamanStore) -> None:
    """A read error during replacement must leave the previous searchable row intact."""
    raw = _write(vault, "raw/a.md", "previous")
    vault.sync_index()
    raw.write_bytes(b"\xff")
    with pytest.raises(UnicodeDecodeError):
        vault.sync_index()
    with closing(sqlite3.connect(vault.root / ".shaman_bm25.db")) as db:
        assert db.execute("SELECT raw_body FROM docs_fts").fetchall() == [("previous",)]
    raw.write_text("repaired")
    assert [h.raw_path for h in vault.search_raw("repaired")] == ["raw/a.md"]


def test_list_reports_import_date_and_freshness(vault: ShamanStore) -> None:
    """Imported files use their UTC modification date and reflect changes to the source."""
    raw = _write(vault, "raw/notes/imported.TXT", "note")
    _write(vault, "raw/2026-12-01.md", "older")
    obj = _write(vault, "objective/notes/imported.TXT", "literal note")
    stamp = NOW.timestamp()
    os.utime(raw, (stamp, stamp))
    os.utime(obj, (stamp - 1, stamp - 1))
    entries = vault.list_raw()
    assert [(e.doc_date, e.objective_status) for e in entries] == [
        (DAY, "stale"),
        (date(2026, 12, 1), "missing"),
    ]
    os.utime(obj, (stamp, stamp))
    assert vault.list_raw()[0].objective_status == "current"


def test_read_preserves_complete_text(vault: ShamanStore) -> None:
    """A date lookup must preserve original line endings and trailing spaces."""
    text = "first\r\nsecond \t"
    _write(vault, "raw/2026-12-02.txt", text)
    _write(vault, "objective/2026-12-02.txt", "literal\r\n")
    doc = vault.read_raw("2026-12-02")
    assert doc.raw_text == text
    assert doc == vault.read_raw("raw/2026-12-02.txt")
    assert doc.objective_text == "literal\r\n"
    assert vault.read_raw("2026-12-02.txt", include_objective=False).objective_text is None


def test_read_rejects_parent_and_absolute_paths(vault: ShamanStore) -> None:
    """Reject access outside raw, including access to a sibling vault directory."""
    outside = _write(vault, "headspace/note.md", "outside")
    for target in ("../headspace/note.md", "raw/../headspace/note.md", str(outside)):
        with pytest.raises(ValueError, match="relative path"):
            vault.read_raw(target)


def test_read_rejects_symbolic_links(vault: ShamanStore) -> None:
    """Raw files and their mirrors must stay inside their own directories."""
    outside = _write(vault, "headspace/note.md", "outside")
    link = vault.root / "raw/link.md"
    link.symlink_to(outside)
    with pytest.raises(ValueError, match="symbolic link"):
        vault.read_raw("link.md")
    _write(vault, "raw/other.md", "source")
    (vault.root / "objective/other.md").symlink_to(outside)
    with pytest.raises(ValueError, match="symbolic link"):
        vault.read_raw("other.md")


def test_headspace_marks_only_expired_layers(vault: ShamanStore) -> None:
    """A layer expires after its whole window, including the last second."""
    _write(
        vault,
        "headspace/weekly.md",
        "---\nupdated_at: 2026-11-25T04:00:00-08:00\ncovers: 2026-11-19..2026-11-25\n---\nReport.",
    )
    _write(vault, "headspace/monthly.md", "---\nupdated_at: invalid\n---\n")
    (vault.root / "headspace/yearly.md").unlink()
    layers = vault.get_headspace(now=NOW)
    assert tuple(layer.timeframe for layer in layers) == TIMEFRAMES
    assert [layer.timeframe for layer in layers if not layer.stale] == ["weekly"]
    assert layers[-2].covers == "2026-11-19..2026-11-25"
    context = vault.format_context(now=NOW)
    assert "headspace/weekly.md [STALE]" not in context
    assert "3day.md [STALE]" in context
    assert "inertia" in context
    assert "tensions" in context
    assert "headspace/weekly.md [STALE]" in vault.format_context(now=NOW + timedelta(seconds=1))


def test_objective_prompt_includes_source_and_neutral_rules(vault: ShamanStore) -> None:
    """The prompt must retain source detail and require a neutral, literal rewrite."""
    note = "I 'cleaned house'.\r\nDetails unknown.  "
    _write(vault, "raw/a.md", note)
    _write(vault, "objective/a.md", "Earlier description")
    prompt = vault.prepare_objective("a.md")
    assert note in prompt
    for term in (
        "Earlier description",
        "objective/a.md",
        "euphemisms",
        "dysphemisms",
        "moral judgment",
        "uncertainty",
        "## Canonical Terms",
    ):
        assert term in prompt
    assert vault.read_raw("a.md").raw_text == note


def test_three_day_prompt_keeps_full_window_text(vault: ShamanStore) -> None:
    """The shortest window must retain the full text from exactly three UTC dates."""
    long_note = "verbatim\r\n" * 80
    _write(vault, "raw/2026-11-30.md", long_note)
    _write(vault, "objective/2026-11-30.md", "linked first day")
    _write(vault, "raw/2026-12-02.txt", "final day")
    _write(vault, "raw/2026-11-29.md", "outside before")
    _write(vault, "raw/2026-12-03.md", "outside after")
    _write(vault, "headspace/weekly.md", "Weekly parent")
    prompt = vault.prepare_rollup("3day", now=NOW)
    assert long_note in prompt
    assert "linked first day" in prompt
    assert "final day" in prompt
    assert "outside before" not in prompt
    assert "outside after" not in prompt
    assert "Weekly parent" in prompt
    assert "2026-11-30..2026-12-02" in prompt


@pytest.mark.parametrize(
    ("timeframe", "days", "child", "parent"),
    [
        ("weekly", 7, "3day", "biweekly"),
        ("biweekly", 14, "weekly", "monthly"),
        ("monthly", 30, "biweekly", "quarterly"),
        ("quarterly", 90, "monthly", "yearly"),
        ("yearly", 365, "quarterly", None),
    ],
)
def test_rollup_covers_first_day_without_git(
    vault: ShamanStore,
    timeframe: Timeframe,
    days: int,
    child: str,
    parent: str | None,
) -> None:
    """Every longer window needs its earliest evidence even without a child commit."""
    first = DAY - timedelta(days=days - 1)
    _write(vault, f"raw/{first}.md", "earliest evidence " + "padding " * 100)
    _write(vault, f"objective/{first}.md", "literal first event")
    _write(vault, f"raw/{first - timedelta(days=1)}.md", "outside the window")
    _write(vault, f"raw/{DAY}.md", "latest event")
    _write(vault, f"headspace/{child}.md", "child view")
    _write(vault, f"headspace/{timeframe}.md", "current view")
    if parent is not None:
        _write(vault, f"headspace/{parent}.md", "parent view")
    prompt = vault.prepare_rollup(timeframe, now=NOW)
    assert "earliest evidence" in prompt
    assert prompt.index("literal first event") < prompt.index("latest event")
    assert "outside the window" not in prompt
    assert "padding " * 80 not in prompt
    assert "child view" in prompt
    assert "current view" in prompt
    assert ("parent view" in prompt) == (parent is not None)
    for term in ("No Git history", "Activity digest", "contested", "fading", "next cycle"):
        assert term in prompt
