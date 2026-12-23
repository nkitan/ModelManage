# AGENTS.md

Operational and engineering standards for agents working in `ModelManage`.

## Shared standards

This repository follows the shared agent operating standards in `~/Work/public-repos/agentsmd/AGENTS.md`
(toolchains & commands, coding standards, documentation layout, git workflow, verification).
Local reference copies live in `docs/` (`ARCHITECTURE.md`, `GIT_WORKFLOW.md`, `STANDARDS.md`, `UI_AND_TOOLCHAINS.md`, `UI_CATALOG.md`).
Key updated rules: read full files before wide edits, cap noisy command dumps (`head -c 4000` / `tail -c 4000`), use non-interactive git (`GIT_TERMINAL_PROMPT=0`, `--no-pager`), stage explicit paths (no `git add -A` / `git add .` with parallel agents), and no emojis in commits/PRs/code.
Repo-specific rules below supplement that file.

## Verification

Run the full test suite after any code change:

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

When modifying script generation (`src/modelmanage/generator.py`), verify generated bash output passes `bash -n` (covered by `tests/test_generator.py`). Every bug fix or new feature must ship with tests covering both the happy path and failure/edge cases.

## Documentation Rule

Place all documentation files in `docs/` (guides, references, specs, architecture notes). Only `README.md` and `AGENTS.md` live at the repository root.

## Defensive Coding (Assume Every Bug Will Be Hit)

Code as if every failure mode will occur in production on multi-terabyte model storage:

- **Validate at every boundary:** Check paths, numeric bounds, file types, and subprocess exit codes explicitly before acting. Return actionable error messages instead of tracebacks or silent no-ops.
- **Handle failure and edge cases explicitly:** Account for missing binaries (`tmux`, `aria2c`, `hf`), stopped servers, empty directories, broken symlinks, filename collisions, spaces/special characters in paths, truncated files, and `OSError` / `KeyboardInterrupt`.
- **Dry-run by default for destructive actions:** `cleanup` and `dedupe --action symlink|delete` preview changes unless `--apply` is explicitly passed; `link` supports `--dry-run`. Preserve at least one canonical copy in `dedupe` so a group can never be wiped out.
- **Safe shell & filesystem handling:** Pass argument lists to `subprocess.run` (avoid `shell=True`), quote every interpolated value in generated bash scripts with `shlex.quote`, and guard symlink/file/directory checks (`is_symlink()`, `is_file()`, `is_dir()`) before unlinking or traversing.
- **Isolate filesystem tests:** `dws/` holds real historical scripts and manifests, and `/mnt/modelsext/models` holds live models. Write all tests against `tempfile.TemporaryDirectory()` and keep `dws/` and `legacy/` untouched unless the task explicitly targets them.

## Coding Standards

- **Zero required runtime dependencies:** Keep `src/modelmanage/` pure Python 3.10+ stdlib. Optional accelerators (e.g. `blake3`) must degrade cleanly to stdlib fallbacks (`hashlib.blake2b` in `dedupe.py`).
- **Typed, modular, single-responsibility code:** Use `from __future__ import annotations`, full type hints on public functions/dataclasses, and small cohesive functions. Keep parsing/planning pure and separate from I/O or terminal rendering.
- **Narrow exception handling:** Catch specific exception types (`OSError`, `ValueError`, `TmuxError`) and surface or report errors rather than swallowing them.
- **Explicit dependency & config injection:** Resolve paths exclusively through `WorkspaceConfig.resolve` (`src/modelmanage/config.py`: CLI flags -> `MODELMANAGE_*` env vars -> `Path.cwd()`). Inject external runners (such as `runner: Runner` in `tmux_monitor.py`) so tests never depend on live host state.
- **Single source of truth:** `src/modelmanage/manifest.py` owns `t<N>` discovery, auto-numbering (`^t(\d+)$`), filename normalization, and line parsing; `generator.py` consumes `ParsedManifest` directly. `next_dw_number` scans `dws/` (and `output_dir`/`root` when applicable) for `dw<N>.sh` while ignoring non-numbered scripts (`dw.sh`, `dwn.sh`).
- **Preserve `legacy/`:** Keep the original scripts in `legacy/` intact as historical reference; implement all new behavior in `src/modelmanage/`.

## Pointers

- [`README.md`](README.md) — CLI command reference, manifest syntax, and environment variables. Update when adding or renaming subcommands or flags.
- [`docs/QUICKSTART.md`](docs/QUICKSTART.md) — End-to-end user walkthrough and cheat sheet. Update when changing default workflows or top-level aliases (`new-t`, `gen`, `monitor`).

## Versioning & Hooks

- Keep `src/modelmanage/__init__.py` and `pyproject.toml` versions in sync via `scripts/bump_version.py`.
- `scripts/hooks/pre-commit` auto-bumps the patch version on every commit; install with `scripts/install_hooks.sh` (also run by `scripts/setup.sh`).
- `self-upgrade` compares semantic versions and only upgrades when the remote version is newer (unless `--force`).
