# Shaman development

Keep original notes in `raw/`. Only `log_raw` can add text to these notes.
Keep each derived description at the same relative path under `objective/`.
The six files in `headspace/` summarize different time periods.

The command-line interface (`src/cli.blood`) and the Model Context Protocol server (`src/mcp.blood`) use `ShamanStore` (`src/store.blood`) for all vault operations.
Keep model instructions in `src/prompts.blood`.
Use hermetic Blood providers (`std.sys.MemFs`, `std.sys.Clock.Test`, `std.sys.Env.Test`, `std.sys.Stdio.Capture`, `std.sys.Process.Test`) for unit and interface tests, and `std.r#test.TempDir` for Git integration tests.

Run these checks from the repository root.

```sh
blood check
blood test
blood lint src/
blood build -o ./shaman
```

Use feature branches and conventional commit messages. Merge completed changes into `master`.
