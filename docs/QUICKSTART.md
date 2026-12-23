# ModelManage Quickstart

Get from install to your first managed model download in under 5 minutes.

## 1. Install

From the repository root:

```bash
git clone https://github.com/nkitan/ModelManage.git
cd ModelManage
pip install -e .
```

Verify the CLI is available (`modelmanage` and the short alias `mm` are identical):

```bash
mm --version
mm --help
```

> Prefer not to use `pip`? Build and install the standalone `zipapp` executable into `~/.local/bin/mm` in one command:
>
> ```bash
> ./scripts/setup.sh
> mm --version
> ```
>
> Or run directly from source without building: `PYTHONPATH=src python3 -m modelmanage`.

## 2. Point at Your Models Directory

`mm` resolves paths in this order: CLI flags → `MODELMANAGE_*` env vars → config file → current working directory.

Config file selection:

1. `--config <path>` (only that file is loaded)
2. `$MODELMANAGE_CONF` (only that file is loaded)
3. Otherwise all existing default files are layered, highest priority first:
   1. `~/.config/mm/mm.conf`
   2. `../mm.conf` only when the current directory is a `models` directory
   3. `<repo>/mm.conf` only when running `<repo>/dist/mm`

Point `MODELMANAGE_CONF` at an `mm.conf` file in your shell profile (`~/.bashrc` or `~/.zshrc`):

```bash
export MODELMANAGE_CONF=/mnt/modelsext/models/ModelManage/mm.conf
```

Or create `~/.config/mm/mm.conf` (or a portable `../mm.conf` on your external drive when running from its `models/` directory):

```ini
root = /mnt/modelsext/models
datasets_dir = /mnt/modelsext/datasets
dws_dir = /mnt/modelsext/models/dws
ts_dir = /mnt/modelsext/models/dws/ts
all_dir = /mnt/modelsext/models/all
editor = nvim

[model_manage]
sync_endpoint = http://podlab.swj:8000/api/v1/lists/models/sync
system_tag = my-host
model_store_paths = ["/mnt/shared/models", "/mnt/localllms/all"]
```

Use `mm config` to verify which config files were loaded and which default search paths existed.

Or export `MODELMANAGE_ROOT` in your shell profile (`~/.bashrc` or `~/.zshrc`):

```bash
export MODELMANAGE_ROOT=/mnt/modelsext/models
# Datasets automatically resolve to the sibling directory (/mnt/modelsext/datasets);
# override only if you store datasets elsewhere:
# export MODELMANAGE_DATASETS_DIR=/path/to/datasets
```

Check that your workspace is detected:

```bash
mm stats
```

## 3. Create a New Download Manifest (`t` File)

`mm t new` (or `mm new-t`) inspects `dws/ts/` and creates the next numbered blank file (for example, `t21` if `t2..t20` exist), then opens it in `$VISUAL`/`$EDITOR` or `nvim`/`vim`/`nano` (pass `--no-edit` to skip opening an editor):

```bash
mm new-t
```

Add the models you want to download and save:

```text
text:
unsloth/Qwen3-8B-GGUF/Qwen3-8B-Q8_0.gguf

image:
-MyModel
https://huggingface.co/owner/repo/resolve/main/weights.safetensors
owner/full-hf-repo

datasets:
HuggingFaceFW/fineweb
```

Validate the manifest or preview its resulting folder structure before generating a script:

```bash
mm t show
mm gen --dry-run
mm t validate
```

## 4. Generate and Launch `dw<X>.sh`

Generate the next numbered download script in `dws/` from your latest `t` file:

```bash
mm gen
```

To generate **and** start it immediately in a detached `tmux` session (named `dw<X>`):

```bash
mm gen --run
```

Or launch an existing script later:

```bash
mm dw run
```

For overnight runs, you can gracefully unmount the storage root and/or shut down when downloads finish (either at generation time, via `mm dw run`, or by passing `--umount` / `--shutdown` directly to `dw<X>.sh`):

```bash
mm gen --umount --shutdown --run
mm dw run dw24.sh --umount --shutdown
```

## 5. Monitor Running Downloads

Open the live auto-refreshing `tmux` dashboard:

```bash
mm monitor
```

Useful monitoring variants:

```bash
mm tmux list --filter 'dw*'   # compact one-shot table
mm tmux logs dw24 -n 50       # tail recent output without attaching
mm tmux attach dw24           # attach interactively (Ctrl+B then D to detach)
```

## 6. Post-Download Housekeeping

Once downloads finish:

```bash
# 1. Symlink all .gguf files into all/ and prune broken links
mm link --dry-run
mm link

# 2. Preview cleanup (dangling links, stale .aria2/.part files, empty dirs, weightless repos)
mm cleanup --all
mm cleanup --all --apply

# 3. Check for duplicate GGUF files (byte-exact and tensor-payload)
mm dedupe --mode exact --quick-only
mm dedupe --mode exact --action symlink           # preview
mm dedupe --mode exact --action symlink --apply   # replace duplicates with symlinks
```

## Cheat Sheet

| Task | Command |
| --- | --- |
| List local models (or `--dirs`) | `mm ls` / `mm ls text --sort size` |
| Search models by name/glob/quant | `mm find qwen` / `mm find '*Q8_0*'` |
| Inspect GGUF / safetensors / repo | `mm info <model>` |
| Drive free space & largest models | `mm du` / `mm du --files` |
| Safe model remove (dry-run / apply) | `mm rm <model>` / `mm rm <model> --apply` |
| Safe model move & relink | `mm mv <src> <category> --apply` |
| Check workspace & tools health | `mm doctor` |
| Print version / command help | `mm version` / `mm help <command>` |
| Upgrade only when a newer version exists | `mm self-upgrade --check` / `mm self-upgrade` |
| Show resolved config | `mm config` |
| Show active config & `mm.conf` | `mm config` |
| Create next blank `t<N>` file and open in editor | `mm new-t` |
| Create next blank `t<N>` file without editing | `mm new-t --no-edit` |
| List all `t` manifests | `mm t list` |
| Preview `t` manifest folder structure | `mm gen <t_file> --dry-run` / `mm t show --tree` |
| Generate next `dw<X>.sh` from latest `t` | `mm gen` |
| Generate and run in `tmux` | `mm gen --run` |
| Live `tmux` download dashboard | `mm monitor` |
| Inspect a session's recent output | `mm tmux logs <session>` |
| Symlink `.gguf` models into `all/` | `mm link` |
| Preview cleanup | `mm cleanup --all` |
| Apply cleanup | `mm cleanup --all --apply` |
| Find duplicate GGUFs | `mm dedupe` |
| Disk usage & workspace overview | `mm stats` |
