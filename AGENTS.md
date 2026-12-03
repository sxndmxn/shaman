# Shaman development

Keep original notes in `raw/`. Only `log_raw` can add text to these notes.
Keep each derived description at the same relative path under `objective/`.
The six files in `headspace/` summarize different time periods.

The command-line interface and the Model Context Protocol server use `ShamanStore` for all vault operations.
Keep model instructions in `prompts.py`.
Use temporary vaults for tests.

Run these checks from the repository root.

```sh
uv sync --group dev
uv run ruff check .
uv run ruff format --check .
uv run ty check
uv run pytest -v
uv build
```

Use feature branches and conventional commit messages. Merge completed changes into `master`.
