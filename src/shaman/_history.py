# Copyright 2026 Shaman contributors

from __future__ import annotations

import shutil
import subprocess
from datetime import UTC, datetime, time
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    from datetime import date
    from pathlib import Path

    from shaman.models import Timeframe

_FALLBACK: Final = (
    "No Git history is available. Use the current child file and the activity digest."
)


def _git(binary: str, root: Path, *args: str) -> str | None:
    process = subprocess.run(  # noqa: S603 -- Fixed Git commands use separate arguments.
        [binary, "-C", str(root), "--no-pager", *args],
        capture_output=True,
        check=False,
        encoding="utf-8",
    )
    return process.stdout if process.returncode == 0 else None


def child_history(root: Path, child: Timeframe, *, start: date, now: datetime) -> str:
    """Read committed child files in date order within the target window."""
    binary = shutil.which("git")
    if binary is None:
        return _FALLBACK
    path = f"headspace/{child}.md"
    since = datetime.combine(start, time.min, tzinfo=UTC)
    revisions = _git(
        binary,
        root,
        "log",
        "--reverse",
        "--format=%H%x09%cI",
        "--no-renames",
        "--diff-filter=AMT",
        f"--since-as-filter={since.isoformat()}",
        f"--until={now.isoformat()}",
        "--",
        path,
    )
    versions: list[str] = []
    for revision in (revisions or "").splitlines():
        commit, committed_at = revision.split("\t", maxsplit=1)
        # The ./ path is relative to the vault, even when Git tracks a parent directory.
        body = _git(binary, root, "show", f"{commit}:./{path}")
        if body is not None:
            versions.append(f"#### {committed_at} ({commit[:12]})\n{body}")
    return "\n\n".join(versions) or _FALLBACK
