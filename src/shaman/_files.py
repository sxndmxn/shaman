# Copyright 2026 Shaman contributors

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Final

from shaman.models import RawDocument, RawEntry

if TYPE_CHECKING:
    from collections.abc import Iterator
    from os import stat_result

    from shaman.models import ObjectiveStatus

_DATE: Final = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_EXTENSIONS: Final = {".md", ".txt"}


def vault_path(root: Path, relative: Path | str) -> Path:
    """Resolve a vault path without crossing a parent directory or a symbolic link."""
    rel = Path(relative)
    if rel.is_absolute() or ".." in rel.parts:
        msg = f"Expected a relative path inside the vault: {relative}"
        raise ValueError(msg)
    path = root
    for part in rel.parts:
        path /= part
        if path.is_symlink():
            msg = f"Vault path contains a symbolic link: {path}"
            raise ValueError(msg)
    return path


def read_text(path: Path) -> str:
    """Read UTF-8 text and preserve its original line endings."""
    with path.open(encoding="utf-8", newline="") as stream:
        return stream.read()


def raw_target(root: Path, target: str) -> Path:
    """Resolve a raw date, a raw-relative path, or a vault-relative raw path."""
    rel = Path(target.removeprefix("raw/"))
    if _DATE.fullmatch(target):
        date.fromisoformat(target)
        rel = Path(target + ".md")
        if not vault_path(root, "raw" / rel).exists():
            alternate = Path(target + ".txt")
            if vault_path(root, "raw" / alternate).is_file():
                rel = alternate
    path = vault_path(root, "raw" / rel)
    if rel.suffix.lower() not in _EXTENSIONS:
        msg = f"Expected a .md or .txt raw file: {target}"
        raise ValueError(msg)
    return path


def _doc_date(raw: Path, raw_stat: stat_result) -> date:
    match = _DATE.match(raw.stem)
    if match:
        try:
            return date.fromisoformat(match[0])
        except ValueError:
            pass
    return datetime.fromtimestamp(raw_stat.st_mtime, tz=UTC).date()


@dataclass(frozen=True, slots=True)
class FilePair:
    """Keep file locations and their corresponding index metadata together."""

    entry: RawEntry
    raw: Path
    objective: Path | None
    raw_stat: stat_result
    objective_stat: stat_result | None

    def document(self) -> RawDocument:
        """Read the full contents of this file pair."""
        return RawDocument(
            self.entry.raw_path,
            self.entry.doc_date,
            read_text(self.raw),
            self.entry.objective_path,
            read_text(self.objective) if self.objective else None,
        )


def file_pair(root: Path, raw: Path, *, include_objective: bool = True) -> FilePair:
    """Read file metadata without loading document bodies."""
    raw_stat = raw.stat()
    relative = raw.relative_to(root / "raw")
    objective = vault_path(root, "objective" / relative) if include_objective else None
    objective_stat = None
    status: ObjectiveStatus = "missing"
    if objective is not None and objective.is_file():
        objective_stat = objective.stat()
        status = "stale" if objective_stat.st_mtime_ns < raw_stat.st_mtime_ns else "current"
    else:
        objective = None
    entry = RawEntry(
        raw.relative_to(root).as_posix(),
        _doc_date(raw, raw_stat),
        objective.relative_to(root).as_posix() if objective else None,
        status,
    )
    return FilePair(entry, raw, objective, raw_stat, objective_stat)


def scan_pairs(root: Path) -> Iterator[FilePair]:
    """Yield regular raw files and their optional mirrors, including nested files."""
    raw_dir = vault_path(root, "raw")
    for raw in raw_dir.rglob("*"):
        if raw.suffix.lower() in _EXTENSIONS and not raw.is_symlink() and raw.is_file():
            yield file_pair(root, raw)
