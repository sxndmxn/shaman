# Copyright 2026 Shaman contributors

from __future__ import annotations

from typing import TYPE_CHECKING

from fastmcp import FastMCP

from shaman.models import Timeframe  # noqa: TC001 -- FastMCP reads this annotation at runtime.

if TYPE_CHECKING:
    from shaman.core import ShamanStore


def create_server(store: ShamanStore) -> FastMCP:
    """Register the tools and context resource for the selected vault."""
    server = FastMCP("Shaman")

    def get_headspace() -> str:
        """Read all six summaries, their precedence rules, and their staleness notices."""
        return store.format_context()

    def log_raw(text: str) -> str:
        """Append text to the UTC daily log and return its vault-relative path."""
        return store.log_raw(text).relative_to(store.root).as_posix()

    def prepare_rollup(timeframe: Timeframe) -> str:
        """Build a summary prompt with dated evidence for the selected timeframe."""
        return store.prepare_rollup(timeframe)

    server.resource("shaman://headspace", mime_type="text/markdown")(get_headspace)
    server.tool(get_headspace)
    server.tool(store.search_raw)
    server.tool(store.list_raw)
    server.tool(store.read_raw)
    server.tool(log_raw)
    server.tool(store.prepare_objective)
    server.tool(prepare_rollup)
    return server
