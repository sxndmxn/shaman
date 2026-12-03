# Shaman

Shaman keeps original notes in local text files. It can search each note and its optional plain-language description together.

## Quick start

Run these commands from the repository. The `uv` package manager installs Shaman and its dependencies.

```sh
uv sync --group dev
export SHAMAN_DIR="$PWD/vault"
uv run shaman init
uv run shaman log "Moved the review to Friday."
uv run shaman search "review"
uv run shaman list
```
