# Copyright 2026 Shaman contributors

from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastmcp import Client
from fastmcp.client.transports import StdioTransport

from shaman import ShamanStore


def _cli(*args: str, cwd: Path, vault: Path | None = None) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    if vault is None:
        env.pop("SHAMAN_DIR", None)
    else:
        env["SHAMAN_DIR"] = str(vault)
    return subprocess.run(  # noqa: S603 -- Run the installed entry point with literal arguments.
        [Path(sys.executable).with_name("shaman"), *args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_cli_uses_the_selected_vault(tmp_path: Path) -> None:
    """The explicit directory overrides the environment, which overrides the current directory."""
    explicit = tmp_path / "explicit"
    env = tmp_path / "environment"
    assert _cli("--dir", str(explicit), "init", cwd=tmp_path, vault=env).returncode == 0
    assert (explicit / "raw").is_dir()
    assert not env.exists()
    assert _cli("init", cwd=tmp_path, vault=env).returncode == 0
    assert (env / "raw").is_dir()
    assert not (tmp_path / "raw").exists()
    assert _cli("init", cwd=tmp_path).returncode == 0
    assert (tmp_path / "raw").is_dir()


def test_cli_reads_and_searches_linked_text(tmp_path: Path) -> None:
    """The public commands expose original text, literal matches, and summary prompts."""
    assert _cli("init", cwd=tmp_path).returncode == 0
    result = _cli("log", "kept tweaking dotfiles instead of finishing auth", cwd=tmp_path)
    assert result.returncode == 0
    raw = tmp_path / result.stdout.strip()
    target = raw.stem
    assert "dysphemisms" in _cli("objective", target, cwd=tmp_path).stdout
    (tmp_path / "objective" / raw.name).write_text("Task avoidance.")
    result = _cli("search", "avoid", "--scope", "objective", "-n", "1", cwd=tmp_path)
    assert result.returncode == 0
    assert f"raw/{raw.name}" in result.stdout
    assert "matched_in=objective" in result.stdout
    assert "[avoidance]" in result.stdout
    assert _cli("read", target, "--no-objective", cwd=tmp_path).stdout == raw.read_text()
    assert "Task avoidance." in _cli("read", target, cwd=tmp_path).stdout
    assert (
        "objective=current"
        in _cli("list", "--since", target, "--until", target, cwd=tmp_path).stdout
    )
    assert "yearly.md [STALE]" in _cli("context", cwd=tmp_path).stdout
    assert raw.read_text() in _cli("rollup", "3day", cwd=tmp_path).stdout


@pytest.mark.parametrize(
    "args",
    [
        ("log", "  "),
        ("read", "../headspace/weekly.md"),
        ("search", "x", "-n", "0"),
        ("list", "--since", "2026-12-02", "--until", "2026-11-30"),
        ("list", "--since", "bad"),
        ("search", "q", "--scope", "invalid"),
        ("rollup", "daily"),
    ],
)
def test_cli_errors_use_stderr(tmp_path: Path, args: tuple[str, ...]) -> None:
    """Invalid input must produce an error status and a diagnostic on standard error."""
    result = _cli(*args, cwd=tmp_path)
    assert result.returncode != 0
    assert result.stdout == ""
    assert result.stderr
    assert "Traceback" not in result.stderr


def test_history_reads_child_versions_in_a_nested_vault(tmp_path: Path) -> None:
    """A longer summary must include prior committed child views inside its date range."""
    binary = shutil.which("git")
    if binary is None:
        pytest.skip("Git is unavailable.")
    store = ShamanStore(tmp_path / "nested" / "vault")
    store.init_vault()
    child = store.root / "headspace/3day.md"

    def git(*args: str, day: str = "01") -> None:
        stamp = f"2026-12-{day}T12:00:00Z"
        subprocess.run(  # noqa: S603 -- Use only the temporary repository.
            [
                binary,
                "-c",
                "user.name=Shaman Test",
                "-c",
                "user.email=test@example.invalid",
                "-c",
                "commit.gpgSign=false",
                "-c",
                f"core.hooksPath={os.devnull}",
                *args,
            ],
            cwd=tmp_path,
            check=True,
            capture_output=True,
            env={**os.environ, "GIT_AUTHOR_DATE": stamp, "GIT_COMMITTER_DATE": stamp},
        )

    git("init")
    for day, body in [
        ("01", "expired version"),
        ("02", "first version"),
        ("06", "later version"),
        ("09", "future version"),
    ]:
        child.write_text(body)
        git("add", "--", str(child.relative_to(tmp_path)))
        git("commit", "-m", body, day=day)
    child.write_text("uncommitted view")
    prompt = store.prepare_rollup("weekly", now=datetime(2026, 12, 8, 12, tzinfo=UTC))
    assert "first version" in prompt
    assert "later version" in prompt
    assert prompt.index("first version") < prompt.index("later version")
    assert "uncommitted view" in prompt
    assert "expired version" not in prompt
    assert "future version" not in prompt


async def _exercise_server(root: Path) -> None:
    args = ["--dir", str(root), "mcp"]
    transport = StdioTransport(command=str(Path(sys.executable).with_name("shaman")), args=args)
    async with Client(transport, timeout=15) as client:
        assert {tool.name for tool in await client.list_tools()} == {
            "get_headspace",
            "log_raw",
            "list_raw",
            "search_raw",
            "read_raw",
            "prepare_objective",
            "prepare_rollup",
        }
        assert [str(resource.uri) for resource in await client.list_resources()] == [
            "shaman://headspace"
        ]
        context = (await client.call_tool("get_headspace")).data
        resource = (await client.read_resource("shaman://headspace"))[0]
        assert hasattr(resource, "text")
        assert resource.text == context
        assert "yearly.md [STALE]" in context
        path = (await client.call_tool("log_raw", {"text": "changed dotfiles"})).data
        assert isinstance(path, str)
        (root / "objective" / Path(path).name).write_text("Task avoidance.")
        listing = (await client.call_tool("list_raw")).structured_content
        assert listing
        assert listing["result"][0]["objective_status"] == "current"
        hit = (
            await client.call_tool("search_raw", {"query": "avoid", "scope": "objective"})
        ).structured_content
        assert hit
        assert hit["result"][0]["raw_path"] == path
        doc = (await client.call_tool("read_raw", {"target": path})).structured_content
        assert doc
        assert doc["objective_text"] == "Task avoidance."
        assert "changed dotfiles" in doc["raw_text"]
        prompt = (await client.call_tool("prepare_objective", {"target": path})).data
        assert "dysphemisms" in prompt
        assert "changed dotfiles" in prompt
        rollup = (await client.call_tool("prepare_rollup", {"timeframe": "3day"})).data
        assert "Task avoidance." in rollup
        error = await client.call_tool(
            "read_raw", {"target": "../outside.md"}, raise_on_error=False
        )
        assert error.is_error


def test_stdio_tools_and_resource(tmp_path: Path) -> None:
    """A client must reach every tool and the context resource over standard streams."""
    ShamanStore(tmp_path).init_vault()
    asyncio.run(_exercise_server(tmp_path))
