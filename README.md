# Shaman

Shaman keeps original notes in local text files. It searches each note and its optional plain-language description together.
It also prepares prompts for six summaries that cover different time periods.

This branch (`port/blood`) implements Shaman in native [Blood 0.0.19](https://github.com/anomalyco/blood) using first-party `bsqlite` (SQLite FTS5), `jsonrpc` (MCP stdio), and `walk`, with zero Python runtime dependencies and sub-millisecond CLI startup.

## Quick start

Build the native binary from the repository root using Blood 0.0.19 (`blood`):

```sh
blood build -o ./shaman
export SHAMAN_DIR="$HOME/shaman-vault"
./shaman init
./shaman log "Moved the review to Friday."
./shaman search "review"
./shaman list
```

Set `--dir PATH` before the command to select a different vault.
Shaman uses the current directory when neither `--dir` nor `SHAMAN_DIR` specifies a vault.

## Recall a note

The `raw/` directory holds UTF-8 Markdown and text files. Each log entry uses Coordinated Universal Time (UTC).
Imported notes can use subdirectories. Shaman reads the source date from a valid `YYYY-MM-DD` filename prefix.
For other filenames, it uses the UTC file modification date.

```sh
./shaman read "$(date -u +%F)" --no-objective
./shaman search "review" --scope raw -n 3
./shaman list --since 2026-12-01 --until 2026-12-02
```

Both date limits include the specified date. A search updates the local SQLite FTS5 index (`.shaman_bm25.db`, powered by first-party `bsqlite` with `porter unicode61`) and ranks matches with the BM25 text relevance algorithm.
Each result identifies its raw file and shows the matching text.
Shaman rebuilds the index after you remove `.shaman_bm25.db`.
For a vault with an existing `.gitignore`, add `.shaman_bm25.db*` to exclude the index files.

## Add a plain-language description

1. Run `./shaman objective "$(date -u +%F)"` to print the rewrite prompt for today's note.
2. Give the prompt to your chosen model.
3. Review the response and save it under `objective/` at the same relative path as its source.

For example, `objective/notes/review.txt` describes `raw/notes/review.txt`.
Search can find a term such as `avoid` through the word `avoidance` in the description.
Use `--scope objective` to search descriptions. The default scope searches both columns with equal weight.
The `list` command marks a description as stale when its source file has a later modification time.

## Update a summary

1. Run `./shaman rollup 3day` to print a prompt with three UTC dates of source text.
2. Review the model's response and save it as `headspace/3day.md`.
3. Commit the summary in the vault's Git repository to make this version available to longer summaries.
4. Repeat the process for the longer periods that you need.

| Summary | Days | Input from a shorter period |
| --- | ---: | --- |
| `3day` | 3 | Full raw notes and descriptions |
| `weekly` | 7 | `3day` |
| `biweekly` | 14 | `weekly` |
| `monthly` | 30 | `biweekly` |
| `quarterly` | 90 | `monthly` |
| `yearly` | 365 | `quarterly` |

Each longer prompt includes dated excerpts across its full window, the shorter summary, and available committed versions of that summary.
When Git history is unavailable, the prompt uses the current files and the dated excerpts.
The prompt also includes the current summary and its parent, when one exists.
It requests a summary of up to 600 words with dated evidence for changes and conflicts.

Run `./shaman context` to read the six summaries, starting with the longest period.
A summary becomes stale when its age exceeds its window. A missing or invalid update time also marks it as stale.

## Connect an agent

Start the Model Context Protocol (MCP) server with `./shaman --dir /path/to/vault mcp`.
Configure the client to run that command and communicate through standard input and output (newline-delimited JSON-RPC 2.0 via first-party `jsonrpc`).
The `shaman://headspace` resource provides the full summary stack.
The server also exposes `get_headspace`, `search_raw`, `list_raw`, `read_raw`, `log_raw`, `prepare_objective`, and `prepare_rollup`.

## Development

```sh
blood check
blood test
blood lint src/
blood build -o ./shaman
```

Core vault tests run hermetically in memory using Blood's `std.sys.MemFs`, `std.sys.Clock.Test`, `std.sys.Env.Test`, `std.sys.Stdio.Capture`, and `std.sys.Process.Test` providers with zero real-disk fixtures, alongside an integration test for nested Git vault history.
