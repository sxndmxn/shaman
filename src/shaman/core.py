# Copyright 2026 Shaman contributors

from __future__ import annotations

from contextlib import suppress
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Final

from shaman import _index
from shaman._files import file_pair, raw_target, read_text, scan_pairs, vault_path
from shaman._history import child_history
from shaman.models import (
    TIMEFRAME_WINDOW_DAYS,
    TIMEFRAMES,
    HeadspaceLayer,
    IndexStats,
    RawDocument,
    RawEntry,
    SearchHit,
    SearchScope,
    Timeframe,
)
from shaman.prompts import (
    PRECEDENCE,
    activity_excerpt,
    build_objective_prompt,
    build_rollup_prompt,
    format_layer,
    headspace_template,
    split_frontmatter,
    timestamp,
)

_CACHE_FILES: Final = (
    ".shaman_bm25.db",
    ".shaman_bm25.db-journal",
    ".shaman_bm25.db-wal",
    ".shaman_bm25.db-shm",
)


def _utc(now: datetime | None) -> datetime:
    if now is None:
        return datetime.now(UTC)
    if now.utcoffset() is None:
        msg = "Supply a time with a UTC offset."
        raise ValueError(msg)
    return now.astimezone(UTC)


def _check_dates(since: date | None, until: date | None) -> None:
    if since is not None and until is not None and since > until:
        msg = "The start date must be on or before the end date."
        raise ValueError(msg)


def _create_once(path: Path, text: str) -> None:
    with suppress(FileExistsError), path.open("x", encoding="utf-8") as stream:
        stream.write(text)


def _updated_at(value: str) -> datetime | None:
    with suppress(ValueError):
        return _utc(datetime.fromisoformat(value))
    return None


class ShamanStore:
    """Read source notes and prepare derived views in one local vault."""

    def __init__(self, directory: Path | str) -> None:
        """Select the vault root."""
        self.root = Path(directory).expanduser().resolve()

    def init_vault(self) -> None:
        """Create the vault directories and any missing starter files."""
        for name in ("raw", "objective", "headspace"):
            vault_path(self.root, name).mkdir(parents=True, exist_ok=True)
        for timeframe in TIMEFRAMES:
            path = vault_path(self.root, f"headspace/{timeframe}.md")
            _create_once(path, headspace_template(timeframe))
        _create_once(vault_path(self.root, ".gitignore"), "\n".join(_CACHE_FILES) + "\n")

    def log_raw(self, text: str, *, now: datetime | None = None) -> Path:
        """Append the original text to its UTC daily log."""
        if not text.strip():
            msg = "The raw entry must contain text."
            raise ValueError(msg)
        current = _utc(now)
        path = vault_path(self.root, f"raw/{current.date()}.md")
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("ab") as stream:
            stream.write(f"\n## {timestamp(current)}\n\n{text}\n".encode())
        return path

    def _database(self) -> Path:
        for name in _CACHE_FILES:
            vault_path(self.root, name)
        return self.root / _CACHE_FILES[0]

    def sync_index(self) -> IndexStats:
        """Update the disposable index from the current file pairs."""
        return _index.sync(self._database(), scan_pairs(self.root))

    def search_raw(
        self,
        query: str,
        *,
        limit: int = 5,
        since: date | None = None,
        until: date | None = None,
        scope: SearchScope = "both",
    ) -> list[SearchHit]:
        """Return ranked hits from the selected columns within the inclusive date range."""
        _check_dates(since, until)
        if limit < 1:
            msg = "The search limit must be positive."
            raise ValueError(msg)
        if scope not in ("both", "raw", "objective"):
            msg = "Use the search scope both, raw, or objective."
            raise ValueError(msg)
        self.sync_index()
        return _index.search(
            self._database(), query, scope=scope, since=since, until=until, limit=limit
        )

    def list_raw(self, *, since: date | None = None, until: date | None = None) -> list[RawEntry]:
        """List raw notes by descending source date with objective freshness."""
        _check_dates(since, until)
        entries = (pair.entry for pair in scan_pairs(self.root))
        return sorted(
            (
                entry
                for entry in entries
                if (since is None or since <= entry.doc_date)
                and (until is None or entry.doc_date <= until)
            ),
            key=lambda entry: (-entry.doc_date.toordinal(), entry.raw_path),
        )

    def read_raw(self, target: str, *, include_objective: bool = True) -> RawDocument:
        """Read a full raw file and, when requested, its linked description."""
        path = raw_target(self.root, target)
        return file_pair(self.root, path, include_objective=include_objective).document()

    def _layer(self, timeframe: Timeframe, now: datetime) -> HeadspaceLayer:
        path = vault_path(self.root, f"headspace/{timeframe}.md")
        text = read_text(path) if path.exists() else headspace_template(timeframe)
        fields, _ = split_frontmatter(text)
        updated = _updated_at(fields.get("updated_at", ""))
        covers = fields.get("covers")
        window = TIMEFRAME_WINDOW_DAYS[timeframe]
        return HeadspaceLayer(
            timeframe,
            window,
            updated,
            None if covers in ("", "null") else covers,
            updated is None or now - updated > timedelta(days=window),
            text,
        )

    def get_headspace(self, *, now: datetime | None = None) -> list[HeadspaceLayer]:
        """Read the six summaries from longest to shortest and flag stale layers."""
        current = _utc(now)
        return [self._layer(timeframe, current) for timeframe in TIMEFRAMES]

    def format_context(self, *, now: datetime | None = None) -> str:
        """Render the six summaries with their precedence rules and staleness notices."""
        return "\n\n".join(
            [PRECEDENCE, *(format_layer(layer) for layer in self.get_headspace(now=now))]
        )

    def prepare_objective(self, target: str) -> str:
        """Build a plain-language rewrite prompt for one raw file."""
        return build_objective_prompt(self.read_raw(target), now=_utc(None))

    def _window_evidence(self, start: date, end: date, *, digest: bool) -> str:
        entries = sorted(
            self.list_raw(since=start, until=end),
            key=lambda entry: (entry.doc_date, entry.raw_path),
        )
        sections: list[str] = []
        for entry in entries:
            doc = self.read_raw(entry.raw_path)
            raw = activity_excerpt(doc.raw_text) if digest else doc.raw_text
            text = f"#### {doc.doc_date} | {doc.raw_path}\n{raw}"
            if doc.objective_text is not None:
                obj = activity_excerpt(doc.objective_text) if digest else doc.objective_text
                text += f"\n\n{doc.objective_path}\n{obj}"
            sections.append(text)
        return "\n\n".join(sections) or "(no raw entries in this window)"

    def prepare_rollup(self, timeframe: Timeframe, *, now: datetime | None = None) -> str:
        """Build a summary prompt with the evidence for the complete sliding window."""
        if timeframe not in TIMEFRAMES:
            msg = f"Unknown timeframe: {timeframe}"
            raise ValueError(msg)
        current = _utc(now)
        index = TIMEFRAMES.index(timeframe)
        target = self._layer(timeframe, current)
        start = current.date() - timedelta(days=target.window_days - 1)
        parent = self._layer(TIMEFRAMES[index - 1], current) if index else None
        if timeframe == "3day":
            evidence = "### Raw and objective files\n" + self._window_evidence(
                start,
                current.date(),
                digest=False,
            )
        else:
            child = TIMEFRAMES[index + 1]
            history = child_history(self.root, child, start=start, now=current)
            digest = self._window_evidence(start, current.date(), digest=True)
            evidence = (
                f"### Current child timeframe\n{format_layer(self._layer(child, current))}\n\n"
                f"### Child history within the window\n{history}\n\n"
                f"### Activity digest by source date\n{digest}"
            )
        return build_rollup_prompt(target, parent, evidence, start=start, now=current)
