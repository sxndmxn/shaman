# shaman

[![Written in Blood](https://img.shields.io/badge/written_in-Blood-b3202a.svg)](https://github.com/anomalyco/blood)

**Local memory for you and your AI agents, in plain text files.**

```bash
./shaman search "review"
```

![A terminal: two notes are logged, then a search for review finds both](art/shaman.webp)

shaman keeps your notes as text files and searches them.
It also writes prompts that turn the notes into six summaries, from three days to one year. It never calls a model by itself.

## Install

Install these tools first:

- [Blood](https://github.com/anomalyco/blood) 0.0.23
- Clang 16 or later

Then build the program:

```bash
git clone https://github.com/sxndmxn/shaman.git
cd shaman
blood build -o ./shaman
```

The project pins Blood 0.0.23. With a later version, run `blood toolchain install 0.0.23` once, and put `BLOOD_TOOLCHAIN=0.0.23` before each build command:

```bash
BLOOD_TOOLCHAIN=0.0.23 blood build -o ./shaman
```

## Use

```bash
export SHAMAN_DIR="$HOME/shaman-vault"
./shaman init
./shaman log "Moved the review to Friday."
./shaman search "review"
```

Without `SHAMAN_DIR` or `--dir PATH`, shaman uses the current directory.

| Command | Does |
|---|---|
| `init` | Makes the folders and empty summaries |
| `log TEXT` | Adds a note to today's file |
| `search QUERY` | Shows the best 5 matches in notes and descriptions. `-n` changes the number. |
| `list` | Lists notes. `--since` and `--until` set the dates, both included. |
| `read TARGET` | Prints one note and its description. `--no-objective` leaves the description out. |
| `objective TARGET` | Prints a prompt for a plain-language description |
| `rollup TIMEFRAME` | Prints a prompt for one summary |
| `context` | Prints all six summaries, longest period first |
| `mcp` | Starts the server for agents |

## Connect an agent

Add this command to your agent as a Model Context Protocol (MCP) server that uses standard input and output:

```bash
./shaman --dir /path/to/vault mcp
```

The resource `shaman://headspace` holds all six summaries. The tools are `get_headspace`, `search_raw`, `list_raw`, `read_raw`, `log_raw`, `prepare_objective` and `prepare_rollup`.

## The vault

| Folder | Contents |
|---|---|
| `raw/` | Your notes, as `.md` or `.txt`. You can add your own files and subfolders. |
| `objective/` | A plain-language description of each note |
| `headspace/` | The six summaries |

A file name that starts with `YYYY-MM-DD` sets the date of the note. Other files use the date they were last changed. All dates are UTC.

The search index is `.shaman_bm25.db`. shaman builds it again if you delete it. If your vault already has a `.gitignore`, add `.shaman_bm25.db*` to it.

## Describe a note

A description helps search find words that the note doesn't use.

1. Run `./shaman objective "$(date -u +%F)"` and give the prompt to your model.
2. Check the answer. Save it in `objective/` under the same path as the note.

`list` marks a description as stale when the note is newer. `search --scope raw` or `--scope objective` searches only one of the two.

## Write a summary

1. Run `./shaman rollup 3day` and give the prompt to your model.
2. Check the answer. Save it as `headspace/3day.md`.
3. Optional: run `git init` in the vault once, then commit each summary. Longer summaries then read its older versions too.

| Summary | Days | Built from |
|---|---:|---|
| `3day` | 3 | All notes and descriptions |
| `weekly` | 7 | `3day` |
| `biweekly` | 14 | `weekly` |
| `monthly` | 30 | `biweekly` |
| `quarterly` | 90 | `monthly` |
| `yearly` | 365 | `quarterly` |

Longer summaries also get dated excerpts from the notes. A summary is stale when it is older than its period, or when its update time is missing.

## Work on it

```bash
blood check
blood test
blood lint src/
```
