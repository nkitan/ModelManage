# ModelManage

A zero-dependency Python CLI for managing a local AI model library: creating numbered download manifests (`t` files), generating `dw<X>.sh` download scripts, monitoring running `tmux` download sessions, symlinking models into a flat index, deduplicating GGUF files, and safely cleaning up disk space.

## Features

- **Manifest (`t` file) management**: Auto-increment and create blank `dws/ts/t<N>` files, list existing manifests, inspect parsed entries, and validate syntax.
- **Download script (`dw<X>.sh`) generation**: Auto-number scripts based on `dws/`, convert Hugging Face repos/directories/files, direct URLs, and GitHub repos into `aria2c`, `hf download`, and `git clone` commands with automatic HF token discovery and tmux wrapping.
- **Tmux session monitoring**: List running tmux sessions with active processes and latest download progress lines, inspect pane logs, attach/kill sessions, or watch a live auto-refreshing dashboard.
- **Model linking (`all/`)**: Scan model categories for `.gguf` (or custom extensions), symlink into `all/`, prune dangling links, detect filename collisions, and support `--dry-run` / `--rebuild`.
- **Safe model cleanup**: Dry-run by default (`--apply` to execute). Detects dangling symlinks, stale partial downloads (`*.aria2`, `*.part`, `*.tmp`), empty directories, and weightless/code-only repositories.
- **HDD-friendly GGUF deduplication**: 3-stage pipeline (size grouping -> 3-point sample hash -> full hash) with persistent SQLite cache, supporting both byte-exact and tensor-payload duplicate detection, plus optional `--action symlink|delete`.
- **Model inventory & inspection (`ls`, `find`, `info`, `du`, `rm`, `mv`)**: List and search local models across categories (with quantization detection, size filters, `--dirs`, `--paths`, and `--json`), inspect GGUF / safetensors / `config.json` metadata without external dependencies, view drive free space and largest models, and safely move or delete models (dry-run by default) while keeping `all/` symlinks in sync.
- **Podlab inventory sync (`sync`)**: Publishes the scanned model inventory (name, quant/format, size, type/category, folder, storage type, device ID) to the Podlab lists endpoint, including models on attached external disks from `model_store_paths` tagged `systemTag: external`, `storageType: external` and `tags: [external]`.
- **Diagnostics & config (`doctor`, `config`, `stats`)**: Check workspace directories, disk space, CLI tools, HF auth, and symlink health; inspect active `mm.conf` resolution and per-category disk usage.

## Requirements

- Python 3.10+ (no required third-party dependencies)
- Runtime tools used by generated scripts / monitoring: `bash`, `tmux`, `aria2c`, `hf` (Hugging Face CLI), `git`
- Optional: `blake3` (`pip install '.[fast-hash]'`) for faster GGUF hashing (automatically falls back to stdlib `blake2b` when not installed)

## Quickstart

See [docs/QUICKSTART.md](docs/QUICKSTART.md) for a 5-minute walkthrough and command cheat sheet.

## Installation

Install editable from the repository root:

```bash
git clone https://github.com/nkitan/ModelManage.git
cd ModelManage
pip install -e .
```

Or with `uv`:

```bash
uv tool install -e .
```

Once installed, both `modelmanage` and the short alias `mm` are available on your `PATH`.

### Standalone Single-File Executable (No `pip` Required)

Build and install the portable single-file Python `zipapp` executable (`dist/mm` -> `~/.local/bin/mm`) in one step using only the Python standard library:

```bash
./scripts/setup.sh
mm --help
```

`scripts/setup.sh` accepts `--bin-dir DIR` (default `~/.local/bin`), `--symlink` (symlink `dist/mm` instead of copying), and `--no-compress`.

Or build `dist/mm` manually without installing:

```bash
python3 scripts/build_zipapp.py
./dist/mm --help
```

Pass `-o /path/to/output` to choose a custom destination.

You can also invoke it without installing or building via:

```bash
PYTHONPATH=src python3 -m modelmanage --help
```

## Workspace Configuration

By default, `modelmanage` uses the current working directory as the models root (`--root`), with:

- `<root>/dws/` for `dw*.sh` scripts (`--dws-dir`)
- `<root>/dws/ts/` for `t*` manifests (`--ts-dir`)
- `<root>/all/` for flattened model symlinks (`--all-dir`)
- `<root>/../datasets/` (sibling `datasets/` directory on the same mount) for datasets (`--datasets-dir`)

You can override these via CLI flags, environment variables, or an `mm.conf` config file.

### Precedence Order (Highest to Lowest)

1. CLI flags (`--root`, `--datasets-dir`, `--dws-dir`, `--ts-dir`, `--all-dir`, `--config`)
2. Environment variables (`MODELMANAGE_ROOT`, `MODELMANAGE_DATASETS_DIR`, `MODELMANAGE_DWS_DIR`, `MODELMANAGE_TS_DIR`, `MODELMANAGE_ALL_DIR`, `MODELMANAGE_EDITOR`, `MODELMANAGE_SYNC_ENDPOINT`, `MODELMANAGE_SYSTEM_TAG`, `MODELMANAGE_MODEL_STORE_PATHS`)
3. Config files:
   - Explicit `--config <path>` (CLI flag; only this file is loaded)
   - `MODELMANAGE_CONF` environment variable (explicit path; only this file is loaded)
   - Default search when neither `--config` nor `MODELMANAGE_CONF` is set (all existing files are loaded and layered, highest priority first):
     - Priority 1: `~/.config/mm/mm.conf`
     - Priority 2: `../mm.conf` only when the current working directory is a `models` directory (portable external-drive layout)
     - Priority 3: `<repo>/mm.conf` only when the running executable is `<repo>/dist/mm` (built zipapp checkout)
4. Defaults derived from the current working directory

Use `mm config` to see the active files, the exact default search paths for the current invocation, and whether each candidate exists.

### Config File (`mm.conf`)

Relative paths inside `mm.conf` are resolved relative to the directory containing that `mm.conf` file (not the `mm` binary or CWD), making `../mm.conf` on an external drive portable across mount points. Values can also reference previously defined keys or `{config_dir}` using `{var}` templates:

```ini
# ~/.config/mm/mm.conf (priority 1), portable ../mm.conf (priority 2),
# or <repo>/mm.conf when running <repo>/dist/mm (priority 3)
root = ../..
models_dir = {root}/models
datasets_dir = {root}/datasets
dws_dir = {models_dir}/dws
ts_dir = {dws_dir}/ts
all_dir = {models_dir}/all
editor = nvim

# Optional Podlab inventory sync and additional model stores:
[model_manage]
sync_endpoint = http://podlab.swj:8000/api/v1/lists/models/sync
system_tag = my-host
model_store_paths = ["/mnt/shared/models", "/mnt/localllms/all"]

# Optional per-category model download path overrides:
[categories]
video = {models_dir}/video
```

Supported aliases: `root` (`models_root`, `models_dir`), `datasets_dir` (`datasets_root`, `datasets`), `dws_dir` (`dws`), `ts_dir` (`ts`), `all_dir` (`all`), `editor` (`default_editor`, defaults to `nvim`), `sync_endpoint` (`endpoint`), `system_tag`, and `model_store_paths`. Built-in template variable: `{config_dir}` (the directory containing that `mm.conf`).

`model_store_paths` accepts a JSON list (`["/path/a", "/path/b"]`), a comma-separated list, or a single path. Relative entries resolve against the config file directory, and duplicates are ignored. Each configured location is scanned as an additional model store: a directory containing weight files directly (including symlinked weights such as `/mnt/localllms/all`) becomes one category, while any other directory has its top-level subdirectories scanned as categories. Models discovered in these additional stores are published by `mm sync` with `storageType: external`, `systemTag: external` and `tags: [external]` (models under the primary `root` are `internal` with the configured host `system_tag` unless that path is also listed in `model_store_paths`). `MODELMANAGE_MODEL_STORE_PATHS` overrides the config value using `os.pathsep` (`:` on Linux) as the separator.

```bash
export MODELMANAGE_CONF=/mnt/modelsext/models/ModelManage/mm.conf
# Or override individual directories directly:
export MODELMANAGE_ROOT=/mnt/modelsext/models
export MODELMANAGE_DATASETS_DIR=/mnt/modelsext/datasets
export MODELMANAGE_DWS_DIR=/mnt/modelsext/models/dws
export MODELMANAGE_TS_DIR=/mnt/modelsext/models/dws/ts
export MODELMANAGE_ALL_DIR=/mnt/modelsext/models/all
export MODELMANAGE_SYNC_ENDPOINT=http://podlab.swj:8000/api/v1/lists/models/sync
export MODELMANAGE_MODEL_STORE_PATHS=/mnt/shared/models:/mnt/localllms/all
```

Because `datasets` defaults to the sibling directory of `--root`, mounting the external drive at any mount point (e.g. `/mnt/modelsext`, `/media/user/ext`) automatically resolves `<mount>/models` -> `<mount>/datasets`. Generated `dw<X>.sh` scripts also honor `MODELS_ROOT` and `DATASETS_ROOT` environment overrides at runtime.

## Usage

### 1. Manifest (`t`) Files

```bash
# Create the next blank t<N> file (e.g. t21 if t1..t20 exist in dws/ts) and open it in nvim/vim/nano (or $VISUAL/$EDITOR)
mm t new
mm new-t                    # top-level shortcut

# Create without opening an editor, or pre-populate with template/categories
mm new-t --no-edit
mm t new --template
mm t new --categories text,image,video

# List, inspect, and validate manifests
mm t list
mm t show                   # defaults to latest t file
mm t show t20
mm t show t20 --tree        # preview resolved download folder structure
mm t validate t20
```

#### Manifest Syntax

```text
# Comments and blank lines are ignored
image:
markldn/Unlimited-SVG-GGUF                                                    # Whole HF repo -> hf download
https://huggingface.co/unsloth/Model-GGUF/resolve/main/Model-Q8_0.gguf        # Direct URL -> aria2c

video:
-MySubfolder                                                                  # Optional child folder
https://github.com/org/repo.git                                               # Git repo -> git clone
unsloth/Foo-GGUF/Foo-Q8_0.gguf                                                # Exact HF file -> aria2c + HF token
AtomicChat/Ling-3.0-GGUF/AD-IQ3_M                                             # HF subdirectory -> hf download --include

datasets:                                                                     # Stored in <mount>/datasets (DATASETS_ROOT)
HuggingFaceFW/fineweb                                                         # HF dataset repo -> hf download --repo-type dataset
org/MyDataset/train.parquet                                                   # Exact HF dataset file -> aria2c
datasets/vision:                                                              # Stored in DATASETS_ROOT/vision
-OCR
https://huggingface.co/datasets/org/ocr-ds/resolve/main/shard-000.parquet
```

### 2. Generating & Running `dw<X>.sh` Scripts

```bash
# Auto-generate the next dw<X>.sh in dws/ from the latest t file
mm dw generate
mm gen                      # top-level shortcut

# Generate from a specific t file, or preview its folder structure without writing a script
mm dw generate t20
mm gen t20 --dry-run

# Generate into the models root directory instead of dws/, or print to stdout
mm dw generate t20 --in-root
mm dw generate t20 --stdout

# Generate and immediately launch in a detached tmux session
mm dw generate t20 --run

# Gracefully unmount the storage root and/or shut down after downloads complete
mm dw generate t20 --umount
mm dw generate t20 --umount --shutdown
mm dw generate t20 --umount --umount-target /mnt/modelsext

# List existing dw*.sh scripts or run one in tmux (optionally enabling umount/shutdown)
mm dw list
mm dw run dw24.sh
mm dw run dw24.sh --umount --shutdown
```

Each auto-numbered `dw<X>.sh` defaults its tmux session name to `dw<X>` (override with `--session NAME`), allowing multiple download batches to run concurrently in separate tmux sessions. Generated scripts also accept `--umount`/`--no-umount`, `--shutdown`/`--no-shutdown`, and `--umount-target PATH` (or `AUTO_UMOUNT=1`, `AUTO_SHUTDOWN=1`, `UMOUNT_TARGET=...`) at runtime; unmount auto-detects the mountpoint containing `MODELS_ROOT`, leaves the mount directory (`cd /`), flushes writes (`sync`), retries `sudo umount`, and skips shutdown if unmount fails.

### 3. Monitoring Tmux Sessions

```bash
# Show all running tmux sessions, active process, uptime, and latest output line
mm tmux list
mm tmux list --filter 'dw*'
mm tmux list --json

# Live auto-refreshing dashboard
mm tmux watch
mm monitor                  # top-level shortcut
mm monitor --filter 'dw*' --interval 2 --lines 6
mm monitor --once           # single snapshot

# Inspect logs, attach, or kill a session
mm tmux logs dw24 -n 50
mm tmux attach dw24
mm tmux kill dw24
```

### 4. Local Model Inventory, Inspection & Management

```bash
# List models across categories (with quant detection, sorting, size filters, and --paths/--json)
mm ls
mm ls text --sort size --limit 20
mm ls --dirs --sort size                    # model directories instead of individual files
mm ls --ext gguf --min-size 4G --paths      # pipeable paths (e.g. into fzf or llama-server)

# Search models by name, glob, or quantization
mm find qwen
mm find '*Q8_0*' --category text --paths

# Inspect GGUF headers, safetensors headers, or model directories (config.json)
mm info Qwen3-8B-Q8_0.gguf
mm info Qwen3-8B-Q8_0.gguf --all-kv
mm info image/flux

# Drive free space and largest models
mm du
mm du --files -n 15

# Safe dry-run-first model removal & moving (keeps all/ symlinks updated)
mm rm Qwen3-8B-Q8_0.gguf                    # dry-run preview
mm rm Qwen3-8B-Q8_0.gguf --apply            # delete and prune affected all/ symlinks
mm mv text/OldModel archive                 # dry-run preview
mm mv text/OldModel archive --apply         # move and update affected all/ symlinks

# Diagnostics & resolved configuration
mm doctor
mm config

# Self-upgrade from the local git checkout (or upstream) and rebuild/reinstall
mm sync
mm self-upgrade --dry-run
mm self-upgrade --check
mm self-upgrade
mm upgrade --method zipapp
```

### 5. Model Linking, Cleanup, Deduplication & Stats

```bash
# Symlink all .gguf files into all/ (pruning broken links)
mm link --dry-run
mm link
mm link --rebuild --verbose
mm link --ext .gguf,.safetensors

# Safe cleanup (strictly dry-run unless --apply is passed)
mm cleanup                           # dangling links, partial downloads, empty dirs
mm cleanup --all                     # also flag weightless/code-only model subdirs
mm cleanup --partial --min-age-hours 12 --apply
mm cleanup --all --apply

# HDD-friendly GGUF deduplication
mm dedupe                            # exact + tensor-payload scan
mm dedupe --mode exact --quick-only  # fast sampled pre-check
mm dedupe --mode exact --action symlink           # preview replacing dupes with symlinks
mm dedupe --mode exact --action symlink --apply   # execute

# Workspace summary
mm stats
```

## Standard CLI Commands

Every installation exposes the same core command set:

| Command | Purpose |
| --- | --- |
| `mm version` / `mm --version` / `mm -V` | Print the installed semantic version. |
| `mm help [COMMAND]` / `mm --help` | Show top-level or command-specific help. |
| `mm doctor [--json]` | Check config, workspace paths, disk space, tools, auth, symlinks, and upgrade/version-hook setup. |
| `mm config [--json]` | Show resolved paths, loaded config files, and environment overrides. |
| `mm status` / `mm stats` | Show workspace inventory and health summary. |
| `mm self-upgrade` | Fetch/compare versions and upgrade only when the remote version is strictly newer (`--check`, `--dry-run`, `--force`). |

Every commit to this repository automatically bumps the patch version in `src/modelmanage/__init__.py` and `pyproject.toml` via `scripts/hooks/pre-commit` (install with `scripts/install_hooks.sh`; `scripts/setup.sh` does this automatically). `scripts/bump_version.py` supports manual `patch|minor|major` or `--set X.Y.Z` bumps.

## Repository Layout

```text
ModelManage/
├── pyproject.toml              # Package metadata and CLI entry points (`modelmanage`, `mm`)
├── README.md
├── LICENSE
├── scripts/
│   ├── build_zipapp.py         # Zero-dependency stdlib zipapp builder (`dist/mm`)
│   └── setup.sh                # Build and install `mm` into `~/.local/bin/mm`
├── src/modelmanage/
│   ├── cli.py                  # Command-line interface & subcommand wiring
│   ├── self_upgrade.py         # Git pull + zipapp/pip/uv reinstall engine
│   ├── config.py               # Workspace path resolution
│   ├── inventory.py            # Model listing, search, disk usage, safe rm & mv
│   ├── inspect_model.py        # Stdlib GGUF, safetensors, and model dir inspector
│   ├── doctor.py               # Workspace, disk, tool, auth, and symlink diagnostics
│   ├── manifest.py             # t-file creation, numbering, parsing, and validation
│   ├── generator.py            # dw<X>.sh script numbering and generation
│   ├── tmux_monitor.py         # Tmux session inspection and live watch dashboard
│   ├── linker.py               # Flat all/ directory model symlinking
│   ├── cleanup.py              # Dry-run-first cleanup detectors and executor
│   ├── dedupe.py               # 3-stage cached GGUF duplicate finder
│   ├── stats.py                # Disk usage and inventory summary
│   └── formatting.py           # Terminal tables, sizes, and ANSI styling
├── tests/                      # Unit and end-to-end CLI tests
├── dws/                        # Historical dw*.sh scripts and ts/t* manifests
└── legacy/                     # Original standalone shell/Python scripts
```

## Running Tests

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
# Or, with the dev extras installed (`pip install -e '.[dev]'`):
PYTHONPATH=src python3 -m pytest
```

## License

MIT — see [LICENSE](LICENSE).
