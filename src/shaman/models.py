# Copyright 2026 Shaman contributors

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime  # noqa: TC003 -- FastMCP reads these field types at runtime.
from types import MappingProxyType
from typing import Final, Literal

type Timeframe = Literal["yearly", "quarterly", "monthly", "biweekly", "weekly", "3day"]
type SearchScope = Literal["both", "raw", "objective"]
type ObjectiveStatus = Literal["current", "stale", "missing"]

TIMEFRAMES: Final[tuple[Timeframe, ...]] = (
    "yearly",
    "quarterly",
    "monthly",
    "biweekly",
    "weekly",
    "3day",
)
TIMEFRAME_WINDOW_DAYS: Final[MappingProxyType[Timeframe, int]] = MappingProxyType(
    dict(zip(TIMEFRAMES, (365, 90, 30, 14, 7, 3), strict=True)),
)


@dataclass(frozen=True, slots=True)
class RawEntry:
    """Identify a raw file and the state of its plain-language description."""

    raw_path: str
    doc_date: date
    objective_path: str | None
    objective_status: ObjectiveStatus


@dataclass(frozen=True, slots=True)
class RawDocument:
    """Hold the complete text of a raw file and its optional description."""

    raw_path: str
    doc_date: date
    raw_text: str
    objective_path: str | None
    objective_text: str | None


@dataclass(frozen=True, slots=True)
class SearchHit:
    """Identify the source, matching columns, excerpts, and BM25 score."""

    raw_path: str
    doc_date: date
    objective_path: str | None
    score: float
    matched_in: SearchScope
    raw_snippet: str
    objective_snippet: str | None


@dataclass(frozen=True, slots=True)
class IndexStats:
    """Count source pairs by the action taken during synchronization."""

    added: int
    updated: int
    deleted: int
    unchanged: int


@dataclass(frozen=True, slots=True)
class HeadspaceLayer:
    """Hold one time window, its update information, and its Markdown text."""

    timeframe: Timeframe
    window_days: int
    updated_at: datetime | None
    covers: str | None
    stale: bool
    text: str
