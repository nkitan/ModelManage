"""Command-line interface for ModelManage."""

from __future__ import annotations

import argparse
import json
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Sequence

from . import __version__
from .cleanup import (
    CleanupItem,
    execute_cleanup,
    find_dangling_symlinks,
    find_empty_dirs,
    find_partial_downloads,
    find_weightless_repos,
)
from .config import WorkspaceConfig, default_config_paths
from .dedupe import (
    DEFAULT_CHUNK_MIB,
    DEFAULT_SAMPLE_MIB,
    HASH_ALGO,
    MIB,
    connect_cache,
    deduplicate_exact_groups,
    default_cache_db,
    find_duplicates,
    scan_ggufs,
)
from .doctor import run_doctor
from .fs import path_exists, path_is_dir, path_is_file, path_is_symlink, path_resolve, safe_iterdir
from .formatting import Style, format_bytes, format_timestamp, render_table
from .generator import (
    generate_dw_file,
    list_dw_files,
    next_dw_number,
    render_manifest_tree,
    resolve_dw_file,
)
from .inspect_model import inspect_path
from .self_upgrade import DEFAULT_UPSTREAM_URL, self_upgrade
from .sync import publish_models, sync_endpoint
from .inventory import (
    collect_disk_usage,
    execute_move,
    execute_remove,
    find_models,
    parse_size,
    plan_move,
    plan_remove,
    resolve_model_target,
    scan_model_dirs,
    scan_models,
)
from .linker import link_models
from .manifest import (
    create_t_file,
    list_t_files,
    next_t_number,
    parse_manifest_file,
    resolve_t_file,
)
from .stats import collect_stats
from .tmux_monitor import (
    TmuxError,
    attach_session,
    capture_pane,
    kill_session,
    list_sessions,
    render_sessions_table,
    start_script_session,
    watch_sessions,
)


EDITOR_FALLBACKS: tuple[str, ...] = ("nvim", "vim", "nano")


def _parse_editor_command(raw: str | None) -> list[str] | None:
    cleaned = (raw or "").strip()
    if not cleaned:
        return None
    try:
        parts = shlex.split(cleaned)
    except ValueError:
        return None
    if parts and shutil.which(parts[0]):
        return parts
    return None


def _resolve_editor(preferred: str | None = None) -> list[str] | None:
    """Resolve the editor command: configured editor -> $VISUAL -> $EDITOR -> nvim -> vim -> nano."""
    if preferred_cmd := _parse_editor_command(preferred):
        return preferred_cmd

    for env_var in ("VISUAL", "EDITOR"):
        if env_cmd := _parse_editor_command(os.environ.get(env_var)):
            return env_cmd

    for candidate in EDITOR_FALLBACKS:
        if shutil.which(candidate):
            return [candidate]
    return None


def _open_in_editor(path: Path, *, preferred_editor: str | None = None) -> bool:
    cmd = _resolve_editor(preferred=preferred_editor)
    if cmd is None:
        tried: list[str] = []
        if preferred_editor and preferred_editor.strip():
            tried.append(preferred_editor.strip())
        tried.extend(["$VISUAL", "$EDITOR", *EDITOR_FALLBACKS])
        print(
            f"{Style.yellow('Warning:')} No editor found "
            f"(tried {', '.join(tried)}). "
            f"Open {path} manually.",
            file=sys.stderr,
        )
        return False
    try:
        subprocess.run(cmd + [str(path)], check=False)
    except OSError as exc:
        print(
            f"{Style.yellow('Warning:')} Failed to launch editor {cmd[0]!r}: {exc}",
            file=sys.stderr,
        )
        return False
    return True


# ---------------------------------------------------------------------------
# Command handlers
# ---------------------------------------------------------------------------


def _cmd_t_new(args: argparse.Namespace, config: WorkspaceConfig) -> int:
    categories = None
    if args.categories:
        categories = [c.strip() for c in args.categories.split(",") if c.strip()]

    created = create_t_file(
        config.ts_dir,
        number=args.number,
        template=args.template,
        categories=categories,
        force=args.force,
    )
    print(f"{Style.green('Created')} {created}")
    if args.edit:
        _open_in_editor(created, preferred_editor=config.editor)
    return 0


def _cmd_t_list(args: argparse.Namespace, config: WorkspaceConfig) -> int:
    files = list_t_files(config.ts_dir)
    if not files:
        print(f"No numbered t files found in {config.ts_dir}")
        print(f"Next available: t{next_t_number(config.ts_dir)}")
        return 0

    rows: list[list[str]] = []
    for info in files:
        parsed = parse_manifest_file(info.path)
        cats = ", ".join(parsed.categories[:4])
        if len(parsed.categories) > 4:
            cats += f" (+{len(parsed.categories) - 4})"
        rows.append(
            [
                info.path.name,
                str(len(parsed.entries)),
                str(len(parsed.warnings)),
                cats or "-",
                format_bytes(info.size),
                format_timestamp(info.mtime),
            ]
        )
    print(
        render_table(
            ["FILE", "ENTRIES", "WARNINGS", "CATEGORIES", "SIZE", "MODIFIED"],
            rows,
            right_align={1, 2, 4},
        )
    )
    print(Style.dim(f"\nDirectory: {config.ts_dir}  |  Next: t{next_t_number(config.ts_dir)}"))
    return 0


def _cmd_t_show(args: argparse.Namespace, config: WorkspaceConfig) -> int:
    path = resolve_t_file(config.ts_dir, args.ref)
    parsed = parse_manifest_file(path)

    print(Style.bold(f"Manifest: {path}"))
    print(
        f"Entries: {len(parsed.entries)}  |  "
        f"Categories: {', '.join(parsed.categories) or '-'}  |  "
        f"Warnings: {len(parsed.warnings)}"
    )
    print()

    if getattr(args, "tree", False):
        print(
            render_manifest_tree(
                parsed,
                models_root=config.root,
                datasets_root=config.datasets_dir,
                category_dirs=config.category_dirs,
            )
        )
    elif parsed.entries:
        rows = [
            [
                str(e.line_number),
                f"{e.kind} (dataset)" if e.storage == "datasets" else e.kind,
                (
                    f"datasets/{e.base_dir}" if e.base_dir else "datasets"
                )
                if e.storage == "datasets"
                else e.base_dir,
                e.filename or e.target_dir or "-",
                e.raw if len(e.raw) <= 64 else e.raw[:61] + "...",
            ]
            for e in parsed.entries
        ]
        print(render_table(["LINE", "TYPE", "DEST", "TARGET", "SOURCE"], rows, right_align={0}))
    else:
        print(Style.dim("(no download entries)"))

    if parsed.warnings:
        print()
        print(Style.yellow("Warnings:"))
        for w in parsed.warnings:
            print(f"  line {w.line_number}: {w.message}")
    return 0


def _cmd_t_validate(args: argparse.Namespace, config: WorkspaceConfig) -> int:
    path = resolve_t_file(config.ts_dir, args.ref)
    parsed = parse_manifest_file(path)
    if parsed.warnings:
        print(Style.red(f"Validation found {len(parsed.warnings)} issue(s) in {path}:"))
        for w in parsed.warnings:
            print(f"  line {w.line_number}: {w.message}")
        return 1
    print(Style.green(f"OK: {path} ({len(parsed.entries)} valid entries)"))
    return 0


def _cmd_dw_generate(args: argparse.Namespace, config: WorkspaceConfig) -> int:
    input_path = resolve_t_file(config.ts_dir, args.input)
    output_path = None
    stdout_only = bool(args.stdout)

    if args.output == "-":
        stdout_only = True
    elif args.output:
        output_path = Path(args.output)

    output_dir = None
    if args.in_root:
        output_dir = config.root
    elif args.output_dir:
        output_dir = Path(args.output_dir)

    models_root = Path(args.models_root).expanduser().resolve() if args.models_root else config.root
    if args.datasets_root:
        datasets_root = Path(args.datasets_root).expanduser().resolve()
    elif (
        args.models_root
        and args.datasets_dir is None
        and not os.environ.get("MODELMANAGE_DATASETS_DIR")
    ):
        datasets_root = models_root.parent / "datasets"
    else:
        datasets_root = config.datasets_dir

    umount_target = (
        Path(args.umount_target).expanduser().resolve() if args.umount_target else None
    )

    if args.dry_run:
        parsed = parse_manifest_file(input_path)
        print(
            f"{Style.yellow('[DRY-RUN]')} Folder structure for {Style.bold(input_path.name)} "
            f"({len(parsed.entries)} entr{'y' if len(parsed.entries) == 1 else 'ies'}, "
            f"{len(parsed.warnings)} warning{'s' if len(parsed.warnings) != 1 else ''})"
        )
        print()
        print(
            render_manifest_tree(
                parsed,
                models_root=models_root,
                datasets_root=datasets_root,
                category_dirs=config.category_dirs,
            )
        )
        if parsed.warnings:
            print(Style.yellow("\nManifest warnings:"))
            for w in parsed.warnings:
                print(f"  line {w.line_number}: {w.message}")
        return 0

    result = generate_dw_file(
        input_path,
        dws_dir=config.dws_dir,
        models_root=models_root,
        datasets_root=datasets_root,
        category_dirs=config.category_dirs,
        output_path=output_path,
        output_dir=output_dir,
        number=args.number,
        session_name=args.session,
        umount=bool(args.umount),
        shutdown=bool(args.shutdown),
        umount_target=umount_target,
        force=args.force,
        stdout_only=stdout_only,
    )

    if stdout_only:
        sys.stdout.write(result.content)
        return 0

    assert result.output_path is not None
    print(f"{Style.green('Generated')} {result.output_path}")
    post_actions: list[str] = []
    if args.umount:
        post_actions.append(
            f"umount ({umount_target})" if umount_target is not None else "umount (auto-detect root)"
        )
    if args.shutdown:
        post_actions.append("shutdown")
    summary_lines = [
        f"  Source:   {input_path}",
        f"  Entries:  {len(result.manifest.entries)}",
        f"  Warnings: {len(result.manifest.warnings)}",
        f"  Session:  {result.session_name}",
        f"  Root:     {models_root}",
        f"  Datasets: {datasets_root}",
    ]
    if post_actions:
        summary_lines.append(f"  Post-run: {', '.join(post_actions)}")
    print("\n".join(summary_lines))

    if result.manifest.warnings:
        print(Style.yellow("\nManifest warnings:"))
        for w in result.manifest.warnings:
            print(f"  line {w.line_number}: {w.message}")

    if args.run:
        start_script_session(result.output_path, result.session_name)
        print(
            f"\n{Style.green('Started')} tmux session '{result.session_name}'. "
            f"Monitor with: modelmanage tmux watch"
        )
    return 0


def _cmd_dw_list(args: argparse.Namespace, config: WorkspaceConfig) -> int:
    files = list_dw_files(config.dws_dir)
    if not files:
        print(f"No dw*.sh scripts found in {config.dws_dir}")
        print(f"Next available: dw{next_dw_number(config.dws_dir, config.root)}.sh")
        return 0

    rows = [
        [
            info.name,
            format_bytes(info.size),
            format_timestamp(info.mtime),
            str(info.path),
        ]
        for info in files
    ]
    print(render_table(["SCRIPT", "SIZE", "MODIFIED", "PATH"], rows, right_align={1}))
    print(
        Style.dim(
            f"\nDirectory: {config.dws_dir}  |  Next: dw{next_dw_number(config.dws_dir, config.root)}.sh"
        )
    )
    return 0


def _cmd_dw_run(args: argparse.Namespace, config: WorkspaceConfig) -> int:
    script_path = resolve_dw_file(config.dws_dir, args.ref, root_dir=config.root)
    session_name = args.session or script_path.stem
    script_args: list[str] = []
    if args.umount:
        script_args.append("--umount")
    if args.shutdown:
        script_args.append("--shutdown")
    if args.umount_target:
        script_args.extend(["--umount-target", str(Path(args.umount_target).expanduser().resolve())])
    start_script_session(script_path, session_name, script_args=script_args or None)
    print(f"{Style.green('Started')} {script_path.name} in tmux session '{session_name}'.")
    print(f"Attach: tmux attach -t {session_name}  |  Watch: modelmanage tmux watch")
    return 0


def _cmd_tmux_list(args: argparse.Namespace, config: WorkspaceConfig) -> int:
    sessions = list_sessions(pattern=args.filter, include_preview=True)
    if args.json:
        print(json.dumps([s.to_dict() for s in sessions], indent=2))
        return 0
    if not sessions:
        print("No matching tmux sessions are currently running.")
        return 0
    print(render_sessions_table(sessions))
    return 0


def _cmd_tmux_watch(args: argparse.Namespace, config: WorkspaceConfig) -> int:
    return watch_sessions(
        pattern=args.filter,
        interval=args.interval,
        tail_lines=args.lines,
        once=args.once,
    )


def _cmd_tmux_logs(args: argparse.Namespace, config: WorkspaceConfig) -> int:
    lines = capture_pane(args.session, lines=args.lines)
    if not lines:
        print(Style.dim(f"(no output captured from session '{args.session}')"))
        return 0
    print("\n".join(lines))
    return 0


def _cmd_tmux_attach(args: argparse.Namespace, config: WorkspaceConfig) -> int:
    target = args.session
    if not target:
        sessions = list_sessions(include_preview=False)
        if not sessions:
            print("No tmux sessions are currently running.", file=sys.stderr)
            return 1
        if len(sessions) == 1:
            target = sessions[0].name
        else:
            names = ", ".join(s.name for s in sessions)
            print(
                f"Multiple tmux sessions running ({names}). Specify one: modelmanage tmux attach <name>",
                file=sys.stderr,
            )
            return 1
    return attach_session(target)


def _cmd_tmux_kill(args: argparse.Namespace, config: WorkspaceConfig) -> int:
    kill_session(args.session)
    print(f"{Style.green('Killed')} tmux session '{args.session}'.")
    return 0


def _cmd_link(args: argparse.Namespace, config: WorkspaceConfig) -> int:
    target_dir = Path(args.target_dir).expanduser().resolve() if args.target_dir else config.all_dir
    extensions = [e.strip() for e in args.ext.split(",") if e.strip()]
    excludes = {d.strip() for d in (args.exclude or []) if d.strip()}

    report = link_models(
        config.root,
        target_dir,
        extensions=extensions,
        exclude_dirs=excludes,
        rebuild=args.rebuild,
        prune=not args.no_prune,
        relative=args.relative,
        dry_run=args.dry_run,
    )

    mode = Style.yellow("[DRY-RUN]") if report.dry_run else Style.green("[DONE]")
    print(f"{mode} Model linking: {report.root} -> {report.target_dir}")
    print(
        f"  Created:        {len(report.created)}\n"
        f"  Already linked: {len(report.already_linked)}\n"
        f"  Pruned broken:  {len(report.pruned)}\n"
        f"  Cleared old:    {len(report.removed)}\n"
        f"  Collisions:     {len(report.collisions)}"
    )

    if args.verbose:
        for link_path, target in report.created:
            print(f"  [LINK]  {link_path.name} -> {target}")
        for link_path in report.pruned:
            print(f"  [PRUNE] {link_path.name}")

    if report.collisions:
        print(Style.yellow("\nSkipped filename collisions:"))
        for c in report.collisions:
            print(f"  {c.filename}: kept {c.existing_target}, skipped {c.skipped_source}")
    return 0


def _cmd_cleanup(args: argparse.Namespace, config: WorkspaceConfig) -> int:
    run_all = args.all
    any_selected = (
        args.dangling_links
        or args.partial
        or args.empty_dirs
        or args.weightless_repos
        or run_all
    )

    check_dangling = run_all or args.dangling_links or not any_selected
    check_partial = run_all or args.partial or not any_selected
    check_empty = run_all or args.empty_dirs or not any_selected
    check_weightless = run_all or args.weightless_repos

    items: list[CleanupItem] = []
    seen_items: set[tuple[str, Path]] = set()
    excludes = args.exclude or []
    scan_roots = [config.root]
    if path_is_dir(config.datasets_dir) and config.datasets_dir != config.root:
        scan_roots.append(config.datasets_dir)

    def _add_items(found: list[CleanupItem]) -> None:
        for item in found:
            key = (item.category, item.path)
            if key not in seen_items:
                seen_items.add(key)
                items.append(item)

    if check_dangling:
        for scan_root in scan_roots:
            _add_items(find_dangling_symlinks(scan_root, exclude_patterns=excludes))
    if check_partial:
        for scan_root in scan_roots:
            _add_items(
                find_partial_downloads(
                    scan_root,
                    min_age_hours=args.min_age_hours,
                    exclude_patterns=excludes,
                )
            )
    if check_empty:
        for scan_root in scan_roots:
            _add_items(find_empty_dirs(scan_root, exclude_patterns=excludes))
    if check_weightless:
        _add_items(find_weightless_repos(config.root, exclude_patterns=excludes))

    summary = execute_cleanup(items, apply=args.apply)

    header = (
        Style.red("LIVE CLEANUP (--apply)")
        if args.apply
        else Style.yellow("DRY-RUN CLEANUP (pass --apply to execute)")
    )
    print(Style.bold(header))

    if not summary.items:
        print(Style.green("Nothing to clean up."))
        return 0

    rows = [
        [
            item.category,
            item.action,
            format_bytes(item.size_bytes),
            str(item.path),
            item.reason,
        ]
        for item in summary.items
    ]
    print()
    print(render_table(["CATEGORY", "ACTION", "SIZE", "PATH", "REASON"], rows, right_align={2}))
    print()

    if args.apply:
        print(
            f"{Style.green('Executed:')} {len(summary.executed)}/{len(summary.items)} item(s)  |  "
            f"Reclaimed: {Style.bold(format_bytes(summary.freed_bytes))}"
        )
    else:
        print(
            f"Candidates: {len(summary.items)} item(s)  |  "
            f"Estimated reclaimable: {Style.bold(format_bytes(summary.total_bytes))}"
        )

    if summary.errors:
        print(Style.red(f"\nErrors ({len(summary.errors)}):"))
        for item, err in summary.errors:
            print(f"  {item.path}: {err}")
        return 1
    return 0


def _cmd_dedupe(args: argparse.Namespace, config: WorkspaceConfig) -> int:
    scan_root = path_resolve(Path(args.path).expanduser()) if args.path else config.root
    if not path_is_dir(scan_root):
        print(f"Error: not a directory: {scan_root}", file=sys.stderr)
        return 2
    if args.sample_mib <= 0 or args.chunk_mib <= 0:
        print("Error: --sample-mib and --chunk-mib must be > 0", file=sys.stderr)
        return 2
    if args.action != "report" and args.quick_only:
        print("Error: --action symlink/delete cannot be combined with --quick-only", file=sys.stderr)
        return 2

    sample_bytes = args.sample_mib * MIB
    chunk_bytes = args.chunk_mib * MIB
    cache_path = Path(args.cache).expanduser() if args.cache else default_cache_db()

    files = scan_ggufs(scan_root)
    if not args.quiet:
        print(
            f"Found {len(files)} GGUF file(s) under {scan_root} (hasher: {HASH_ALGO})",
            file=sys.stderr,
        )
    if len(files) < 2:
        print("Not enough GGUF files to compare.")
        return 0

    db = connect_cache(cache_path, sample_bytes)
    try:
        exact = []
        payload = []

        if args.mode in ("exact", "both"):
            exact = find_duplicates(
                files,
                db,
                kind="exact",
                sample_bytes=sample_bytes,
                chunk_bytes=chunk_bytes,
                quick_only=args.quick_only,
                quiet=args.quiet,
            )
            title = (
                "Probable exact duplicates (sample match)"
                if args.quick_only
                else "Confirmed exact duplicates"
            )
            print(f"\n=== {title} ===")
            if not exact:
                print("None found.")
            else:
                for i, group in enumerate(exact, 1):
                    wasted = group[0].size * (len(group) - 1)
                    print(
                        f"\nGroup {i}: {len(group)} byte-identical files "
                        f"({format_bytes(wasted)} reclaimable)"
                    )
                    for fi in sorted(group, key=lambda x: str(x.path)):
                        print(f"  {fi.path}")

        if args.mode in ("payload", "both"):
            payload = find_duplicates(
                files,
                db,
                kind="payload",
                sample_bytes=sample_bytes,
                chunk_bytes=chunk_bytes,
                quick_only=args.quick_only,
                quiet=args.quiet,
            )
            if args.mode == "both" and not args.quick_only and exact:
                exact_sets = {frozenset(str(x.path) for x in g) for g in exact}
                payload = [
                    g
                    for g in payload
                    if frozenset(str(x.path) for x in g) not in exact_sets
                ]
            title = (
                "Probable identical tensor payloads (sample match)"
                if args.quick_only
                else "Identical tensor payloads (differing GGUF metadata)"
            )
            print(f"\n=== {title} ===")
            if not payload:
                print("None found.")
            else:
                for i, group in enumerate(payload, 1):
                    print(f"\nGroup {i}: {len(group)} files with identical GGUF tensor payload")
                    for fi in sorted(group, key=lambda x: str(x.path)):
                        print(f"  {fi.path}")

        if args.action in ("symlink", "delete") and exact:
            ops = deduplicate_exact_groups(exact, action=args.action, apply=args.apply)
            tag = Style.green("APPLIED") if args.apply else Style.yellow("DRY-RUN")
            print(f"\n=== Deduplication ({args.action}) [{tag}] ===")
            total_freed = 0
            for op_name, dup_path, canonical_path, size in ops:
                total_freed += size
                print(f"  [{op_name.upper()}] {dup_path} -> keep {canonical_path} ({format_bytes(size)})")
            print(f"Total space affected: {format_bytes(total_freed)}")
            if not args.apply:
                print("Pass --apply to execute these deduplication actions.")
    finally:
        db.close()

    if args.quick_only:
        print(
            "\nNOTE: --quick-only uses sampled fingerprints and is not proof of "
            "full-file equality. Re-run without it to confirm."
        )
    return 0


def _cmd_stats(args: argparse.Namespace, config: WorkspaceConfig) -> int:
    stats = collect_stats(config)
    print(Style.bold(f"ModelManage Workspace: {stats.root}"))
    print()

    if stats.categories:
        rows = [
            [
                c.name,
                str(c.gguf_count),
                str(c.weight_count),
                str(c.total_files),
                format_bytes(c.total_bytes),
            ]
            for c in stats.categories
        ]
        print(
            render_table(
                ["CATEGORY", "GGUF", "WEIGHTS", "FILES", "SIZE"],
                rows,
                right_align={1, 2, 3, 4},
            )
        )
        print()

    datasets_summary = (
        f"{stats.datasets_dir} ({stats.dataset_files} files, {format_bytes(stats.dataset_bytes)})"
        if stats.dataset_exists
        else f"{stats.datasets_dir} (not created)"
    )
    config_summary = (
        ", ".join(str(p) for p in stats.config_files)
        if stats.config_files
        else "(none)"
    )
    print(
        f"Total Size:     {Style.bold(format_bytes(stats.total_bytes))}\n"
        f"Model Weights:  {stats.total_weights} ({stats.total_ggufs} GGUF)\n"
        f"Datasets:       {datasets_summary}\n"
        f"Config:         {config_summary}\n"
        f"all/ Symlinks:  {stats.valid_links} valid, {stats.dangling_links} dangling\n"
        f"Manifests (t):  {stats.t_count} (next: t{stats.next_t})\n"
        f"Scripts (dw):   {stats.dw_count} (next: dw{stats.next_dw}.sh)"
    )

    try:
        sessions = list_sessions(include_preview=False)
        print(f"Tmux Sessions:  {len(sessions)}")
    except TmuxError:
        print("Tmux Sessions:  (unavailable)")
    return 0


def _parse_ext_arg(raw_ext: str | None) -> list[str] | None:
    if raw_ext is None:
        return None
    parts = [p.strip() for p in raw_ext.split(",") if p.strip()]
    return parts or None


def _cmd_ls(args: argparse.Namespace, config: WorkspaceConfig) -> int:
    min_size = parse_size(args.min_size) if args.min_size else None
    max_size = parse_size(args.max_size) if args.max_size else None
    if min_size is not None and max_size is not None and min_size > max_size:
        raise ValueError("--min-size cannot be larger than --max-size")

    if args.dirs:
        dirs = scan_model_dirs(
            config,
            category=args.category,
            include_datasets=args.datasets,
            min_size=min_size,
            sort_by=args.sort,
            reverse=args.reverse,
        )
        if args.limit and args.limit > 0:
            dirs = dirs[: args.limit]

        if args.json:
            payload = [
                {
                    "category": d.category,
                    "name": d.rel_path,
                    "path": str(d.path),
                    "size_bytes": d.total_bytes,
                    "weight_files": d.weight_files,
                    "gguf_files": d.gguf_files,
                    "total_files": d.total_files,
                    "mtime": d.latest_mtime,
                }
                for d in dirs
            ]
            print(json.dumps(payload, indent=2))
            return 0

        if args.paths:
            for d in dirs:
                print(d.path)
            return 0

        if not dirs:
            scope = f"category '{args.category}'" if args.category else str(config.root)
            print(f"No model directories found in {scope}.")
            return 0

        rows = [
            [
                d.category,
                d.rel_path,
                str(d.weight_files),
                str(d.gguf_files),
                format_bytes(d.total_bytes),
                format_timestamp(d.latest_mtime) if d.latest_mtime else "-",
            ]
            for d in dirs
        ]
        print(
            render_table(
                ["CATEGORY", "DIRECTORY", "WEIGHTS", "GGUFS", "SIZE", "MODIFIED"],
                rows,
                right_align={2, 3, 4},
            )
        )
        total = sum(d.total_bytes for d in dirs)
        print(f"\n{len(dirs)} director{'y' if len(dirs) == 1 else 'ies'} | Total: {format_bytes(total)}")
        return 0

    entries = scan_models(
        config,
        category=args.category,
        extensions=_parse_ext_arg(args.ext),
        include_datasets=args.datasets,
        min_size=min_size,
        max_size=max_size,
        sort_by=args.sort,
        reverse=args.reverse,
    )
    if args.limit and args.limit > 0:
        entries = entries[: args.limit]

    if args.json:
        payload = [
            {
                "category": e.category,
                "rel_path": e.rel_path,
                "path": str(e.path),
                "size_bytes": e.size_bytes,
                "ext": e.ext,
                "quant": e.quant,
                "mtime": e.mtime,
                "is_dataset": e.is_dataset,
            }
            for e in entries
        ]
        print(json.dumps(payload, indent=2))
        return 0

    if args.paths:
        for e in entries:
            print(e.path)
        return 0

    if not entries:
        scope = f"category '{args.category}'" if args.category else str(config.root)
        print(f"No models found in {scope}.")
        return 0

    rows = [
        [
            e.category,
            e.rel_path,
            e.quant,
            format_bytes(e.size_bytes),
            format_timestamp(e.mtime),
        ]
        for e in entries
    ]
    print(
        render_table(
            ["CATEGORY", "MODEL", "QUANT", "SIZE", "MODIFIED"],
            rows,
            right_align={3},
        )
    )
    total = sum(e.size_bytes for e in entries)
    print(f"\n{len(entries)} model{'s' if len(entries) != 1 else ''} | Total: {format_bytes(total)}")
    return 0


def _cmd_find(args: argparse.Namespace, config: WorkspaceConfig) -> int:
    matches = find_models(
        config,
        args.query,
        category=args.category,
        extensions=_parse_ext_arg(args.ext),
        include_datasets=args.datasets,
        sort_by=args.sort,
        reverse=args.reverse,
    )
    if args.limit and args.limit > 0:
        matches = matches[: args.limit]

    if args.json:
        payload = [
            {
                "category": e.category,
                "rel_path": e.rel_path,
                "path": str(e.path),
                "size_bytes": e.size_bytes,
                "ext": e.ext,
                "quant": e.quant,
                "mtime": e.mtime,
            }
            for e in matches
        ]
        print(json.dumps(payload, indent=2))
        return 0

    if args.paths:
        for e in matches:
            print(e.path)
        return 0

    if not matches:
        print(f"No models matching {args.query!r}.")
        return 0

    rows = [
        [
            e.category,
            e.rel_path,
            e.quant,
            format_bytes(e.size_bytes),
            format_timestamp(e.mtime),
        ]
        for e in matches
    ]
    print(
        render_table(
            ["CATEGORY", "MODEL", "QUANT", "SIZE", "MODIFIED"],
            rows,
            right_align={3},
        )
    )
    total = sum(e.size_bytes for e in matches)
    print(f"\n{len(matches)} match{'es' if len(matches) != 1 else ''} | Total: {format_bytes(total)}")
    return 0


def _cmd_info(args: argparse.Namespace, config: WorkspaceConfig) -> int:
    target = resolve_model_target(config, args.target)
    info = inspect_path(target)

    if args.json:
        payload = {
            "kind": info.kind,
            "path": str(info.path),
            "size_bytes": info.size_bytes,
            "mtime": info.mtime,
            "summary": info.summary,
            "files": [{"path": p, "size_bytes": sz} for p, sz in info.files],
        }
        if args.all_kv:
            payload["metadata"] = info.metadata
        print(json.dumps(payload, indent=2, default=str))
        return 0

    print(Style.bold(f"{info.kind.upper()}: {info.path}"))
    print(f"Size:       {format_bytes(info.size_bytes)}")
    print(f"Modified:   {format_timestamp(info.mtime)}")
    for key, val in info.summary.items():
        label = key.replace("_", " ").capitalize() + ":"
        if key == "parameters" and isinstance(val, int) and val > 0:
            if val >= 1_000_000_000:
                val_str = f"{val / 1_000_000_000:.2f}B ({val:,})"
            elif val >= 1_000_000:
                val_str = f"{val / 1_000_000:.2f}M ({val:,})"
            else:
                val_str = f"{val:,}"
        elif key == "header_bytes" and isinstance(val, int):
            val_str = format_bytes(val)
        else:
            val_str = str(val)
        print(f"{label:<18} {val_str}")

    if info.files:
        print("\nWeight files:")
        rows = [[rel, format_bytes(sz)] for rel, sz in info.files[:20]]
        print(render_table(["FILE", "SIZE"], rows, right_align={1}))
        if len(info.files) > 20:
            print(f"  ... ({len(info.files) - 20} more files)")

    if args.all_kv and info.metadata:
        print("\nMetadata:")
        for key in sorted(info.metadata):
            val = str(info.metadata[key])
            if len(val) > 120:
                val = val[:117] + "..."
            print(f"  {key} = {val}")

    return 0


def _cmd_du(args: argparse.Namespace, config: WorkspaceConfig) -> int:
    report = collect_disk_usage(
        config,
        category=args.category,
        include_datasets=args.datasets,
        files_mode=args.files,
        top=args.top,
    )

    if args.json:
        payload = {
            "mounts": [
                {
                    "label": m.label,
                    "path": str(m.path),
                    "total_bytes": m.total_bytes,
                    "used_bytes": m.used_bytes,
                    "free_bytes": m.free_bytes,
                }
                for m in report.mounts
            ],
            "total_scanned_bytes": report.total_scanned_bytes,
            "items": (
                [
                    {
                        "category": f.category,
                        "name": f.rel_path,
                        "path": str(f.path),
                        "size_bytes": f.size_bytes,
                    }
                    for f in report.file_items
                ]
                if args.files
                else [
                    {
                        "category": d.category,
                        "name": d.rel_path,
                        "path": str(d.path),
                        "size_bytes": d.total_bytes,
                        "weight_files": d.weight_files,
                    }
                    for d in report.dir_items
                ]
            ),
        }
        print(json.dumps(payload, indent=2))
        return 0

    if report.mounts:
        print(Style.bold("Filesystem Capacity"))
        mount_rows = []
        for m in report.mounts:
            pct = (m.used_bytes / m.total_bytes * 100.0) if m.total_bytes else 0.0
            mount_rows.append(
                [
                    m.label,
                    str(m.path),
                    format_bytes(m.used_bytes),
                    format_bytes(m.free_bytes),
                    format_bytes(m.total_bytes),
                    f"{pct:.1f}%",
                ]
            )
        print(
            render_table(
                ["SCOPE", "PATH", "USED", "FREE", "TOTAL", "USE%"],
                mount_rows,
                right_align={2, 3, 4, 5},
            )
        )
        print()

    if args.files:
        if not report.file_items:
            print("No model files found.")
            return 0
        print(Style.bold(f"Largest Model Files (top {len(report.file_items)})"))
        rows = []
        for f in report.file_items:
            pct = (f.size_bytes / report.total_scanned_bytes * 100.0) if report.total_scanned_bytes else 0.0
            rows.append([f.category, f.rel_path, format_bytes(f.size_bytes), f"{pct:.1f}%"])
        print(render_table(["CATEGORY", "FILE", "SIZE", "SHARE"], rows, right_align={2, 3}))
    else:
        if not report.dir_items:
            print("No model directories found.")
            return 0
        print(Style.bold(f"Largest Model Directories (top {len(report.dir_items)})"))
        rows = []
        for d in report.dir_items:
            pct = (d.total_bytes / report.total_scanned_bytes * 100.0) if report.total_scanned_bytes else 0.0
            rows.append(
                [d.category, d.rel_path, str(d.weight_files), format_bytes(d.total_bytes), f"{pct:.1f}%"]
            )
        print(
            render_table(
                ["CATEGORY", "DIRECTORY", "WEIGHTS", "SIZE", "SHARE"],
                rows,
                right_align={2, 3, 4},
            )
        )

    print(f"\nScanned total: {Style.bold(format_bytes(report.total_scanned_bytes))}")
    return 0


def _cmd_rm(args: argparse.Namespace, config: WorkspaceConfig) -> int:
    plan = plan_remove(config, args.targets)
    mode = Style.red("APPLY") if args.apply else Style.yellow("DRY-RUN")
    print(f"Remove [{mode}]: {len(plan.targets)} target(s), {format_bytes(plan.total_bytes)} reclaimable")

    rows = [
        [
            "DIR" if t.is_dir else "FILE",
            str(t.path),
            format_bytes(t.size_bytes),
            str(len(t.affected_links)),
        ]
        for t in plan.targets
    ]
    print(render_table(["TYPE", "PATH", "SIZE", "ALL/ LINKS"], rows, right_align={2, 3}))

    if not args.apply:
        if plan.total_links:
            print(f"\nWould also prune {plan.total_links} affected symlink(s) in {config.all_dir}.")
        print(Style.dim("Dry-run complete. Re-run with --apply to execute deletions."))
        return 0

    removed, pruned, freed, errors = execute_remove(
        plan,
        apply=True,
        prune_links=not args.keep_links,
    )
    print(
        f"\n{Style.green('Removed')} {removed} target(s), freed {format_bytes(freed)}"
        + (f", pruned {pruned} symlink(s)" if pruned else "")
        + "."
    )
    if errors:
        for path, err in errors:
            print(f"  {Style.red('Error')} {path}: {err}", file=sys.stderr)
        return 1
    if removed and sync_endpoint(config):
        publish_models(config, quiet=True)
    return 0


def _cmd_mv(args: argparse.Namespace, config: WorkspaceConfig) -> int:
    plan = plan_move(config, args.source, args.destination, force=args.force)
    mode = Style.green("APPLY") if args.apply else Style.yellow("DRY-RUN")
    kind = "directory" if plan.is_dir else "file"
    print(f"Move [{mode}] ({kind}, {format_bytes(plan.size_bytes)}):")
    print(f"  From: {plan.source}")
    print(f"  To:   {plan.destination}")
    if plan.affected_links:
        print(f"  Affected all/ symlinks: {len(plan.affected_links)}")

    if not args.apply:
        print(Style.dim("\nDry-run complete. Re-run with --apply to execute move."))
        return 0

    moved, updated, errors = execute_move(
        plan,
        apply=True,
        force=args.force,
        update_links=not args.no_relink,
    )
    if moved:
        print(
            f"\n{Style.green('Moved')} to {plan.destination}"
            + (f" (updated {updated} symlink(s) in {config.all_dir})" if updated else "")
        )
    if errors:
        for path, err in errors:
            print(f"  {Style.red('Error')} {path}: {err}", file=sys.stderr)
        return 1
    if moved and sync_endpoint(config):
        publish_models(config, quiet=True)
    return 0


def _cmd_doctor(args: argparse.Namespace, config: WorkspaceConfig) -> int:
    report = run_doctor(config)

    if args.json:
        payload = {
            "ok": report.ok_count,
            "warnings": report.warn_count,
            "errors": report.error_count,
            "checks": [
                {
                    "section": c.section,
                    "name": c.name,
                    "status": c.status,
                    "detail": c.detail,
                }
                for c in report.checks
            ],
        }
        print(json.dumps(payload, indent=2))
        return 1 if report.error_count else 0

    status_styles = {
        "ok": Style.green("OK  "),
        "warn": Style.yellow("WARN"),
        "error": Style.red("ERR "),
        "info": Style.dim("INFO"),
    }
    current_section = ""
    for item in report.checks:
        if item.section != current_section:
            if current_section:
                print()
            print(Style.bold(item.section.upper()))
            current_section = item.section
        badge = status_styles.get(item.status, item.status.upper())
        print(f"  [{badge}] {item.name:<16} {item.detail}")

    print(
        f"\nSummary: {report.ok_count} ok, {report.warn_count} warning(s), {report.error_count} error(s)"
    )
    return 1 if report.error_count else 0


def _cmd_sync(args: argparse.Namespace, config: WorkspaceConfig) -> int:
    return publish_models(config)


def _cmd_self_upgrade(args: argparse.Namespace, _config: WorkspaceConfig | None = None) -> int:
    return self_upgrade(
        explicit_repo=args.repo,
        upstream_url=args.url,
        method=args.method,
        zipapp_output=args.output,
        no_pull=args.no_pull,
        check_only=args.check,
        dry_run=args.dry_run,
        force=args.force,
    )


def _cmd_version(_args: argparse.Namespace, _config: WorkspaceConfig | None = None) -> int:
    print(f"modelmanage {__version__}")
    return 0


def _cmd_help(args: argparse.Namespace, _config: WorkspaceConfig | None = None) -> int:
    parser = build_parser()
    target = getattr(args, "topic", None)
    if target:
        try:
            parser.parse_args([target, "--help"])
        except SystemExit as exc:
            return int(exc.code or 0)
        return 0
    parser.print_help()
    return 0


def _cmd_config(args: argparse.Namespace, config: WorkspaceConfig) -> int:
    search_paths = default_config_paths()
    env_vars = {
        key: os.environ[key]
        for key in (
            "MODELMANAGE_CONF",
            "MODELMANAGE_ROOT",
            "MODELMANAGE_DATASETS_DIR",
            "MODELMANAGE_DWS_DIR",
            "MODELMANAGE_TS_DIR",
            "MODELMANAGE_ALL_DIR",
            "MODELMANAGE_EDITOR",
            "MODELMANAGE_SYNC_ENDPOINT",
            "MODELMANAGE_SYSTEM_TAG",
            "MODELMANAGE_MODEL_STORE_PATHS",
        )
        if os.environ.get(key)
    }

    if args.json:
        payload = {
            "root": str(config.root),
            "datasets_dir": str(config.datasets_dir),
            "dws_dir": str(config.dws_dir),
            "ts_dir": str(config.ts_dir),
            "all_dir": str(config.all_dir),
            "editor": config.editor,
            "sync_endpoint": config.sync_endpoint,
            "system_tag": config.system_tag,
            "model_store_paths": [str(p) for p in config.model_store_paths],
            "category_dirs": {k: str(v) for k, v in sorted(config.category_dirs.items())},
            "loaded_config_files": [str(p) for p in config.config_files],
            "default_search_paths": [
                {"path": str(p), "exists": path_exists(p)} for p in search_paths
            ],
            "env_vars": env_vars,
        }
        print(json.dumps(payload, indent=2))
        return 0

    print(Style.bold("Resolved Workspace Paths"))
    print(f"  root:          {config.root}")
    print(f"  datasets_dir:  {config.datasets_dir}")
    print(f"  dws_dir:       {config.dws_dir}")
    print(f"  ts_dir:        {config.ts_dir}")
    print(f"  all_dir:       {config.all_dir}")
    print(f"  editor:        {config.editor}")
    print(f"  sync_endpoint: {config.sync_endpoint or '(not configured)'}")
    print(f"  system_tag:    {config.system_tag or '(hostname)'}")
    if config.model_store_paths:
        print(f"  model_stores:  {', '.join(str(p) for p in config.model_store_paths)}")
    else:
        print("  model_stores:  (none)")

    if config.category_dirs:
        print(f"\n{Style.bold('Category Overrides')}")
        for cat, path in sorted(config.category_dirs.items()):
            print(f"  {cat:<14} {path}")

    print(f"\n{Style.bold('Loaded Config Files')}")
    if config.config_files:
        for p in config.config_files:
            print(f"  {p}")
    else:
        print("  (none)")

    print(f"\n{Style.bold('Environment Variables')}")
    if env_vars:
        for k, v in env_vars.items():
            print(f"  {k}={v}")
    else:
        print("  (none set)")

    print(f"\n{Style.bold('Default Config Search Order')}")
    for idx, p in enumerate(search_paths, start=1):
        tag = Style.green("exists") if path_exists(p) else Style.dim("missing")
        print(f"  {idx}. {p} [{tag}]")

    return 0


# ---------------------------------------------------------------------------
# Argument parser construction
# ---------------------------------------------------------------------------


def _add_t_new_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "-n", "--number", type=int, default=None,
        help="Explicit t file number (default: auto-increment next number in dws/ts)",
    )
    parser.add_argument(
        "--template", action="store_true",
        help="Populate with commented syntax examples instead of a blank file",
    )
    parser.add_argument(
        "--categories", type=str, default=None,
        help="Comma-separated category headers to pre-populate (e.g. text,image,video)",
    )
    edit_group = parser.add_mutually_exclusive_group()
    edit_group.add_argument(
        "-e", "--edit", dest="edit", action="store_true",
        help="Open the newly created t file in $VISUAL / $EDITOR / nvim / vim / nano (default)",
    )
    edit_group.add_argument(
        "--no-edit", dest="edit", action="store_false",
        help="Create the t file without opening an editor",
    )
    parser.add_argument(
        "-f", "--force", action="store_true",
        help="Overwrite if the target t file already exists",
    )
    parser.set_defaults(edit=True, handler=_cmd_t_new)


def _add_dw_generate_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "input", nargs="?", default=None,
        help="Input t manifest (path, 't20', '20', or omit for latest in dws/ts)",
    )
    parser.add_argument(
        "-o", "--output", type=str, default=None,
        help="Explicit output script path, or '-' for stdout",
    )
    parser.add_argument(
        "--output-dir", type=str, default=None,
        help="Directory for auto-numbered dw<X>.sh (default: dws/)",
    )
    parser.add_argument(
        "--in-root", action="store_true",
        help="Write the auto-numbered dw<X>.sh into the models root directory instead of dws/",
    )
    parser.add_argument(
        "-n", "--number", type=int, default=None,
        help="Explicit dw<X>.sh number (default: auto-increment from dws/)",
    )
    parser.add_argument(
        "--session", type=str, default=None,
        help="Tmux session name embedded in the script (default: dw<X>)",
    )
    parser.add_argument(
        "--models-root", type=str, default=None,
        help="MODELS_ROOT path embedded in the generated script (default: workspace root)",
    )
    parser.add_argument(
        "--datasets-root", type=str, default=None,
        help="DATASETS_ROOT path embedded in the generated script (default: workspace datasets dir)",
    )
    parser.add_argument(
        "--stdout", action="store_true",
        help="Print generated script to stdout instead of writing a file",
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Preview the resulting download folder structure without writing a dw<X>.sh script",
    )
    parser.add_argument(
        "-f", "--force", action="store_true",
        help="Overwrite output file if it already exists",
    )
    parser.add_argument(
        "--umount", action="store_true",
        help="Gracefully unmount the storage mountpoint after downloads complete",
    )
    parser.add_argument(
        "--shutdown", action="store_true",
        help="Gracefully shut down the system after downloads complete",
    )
    parser.add_argument(
        "--umount-target", type=str, default=None,
        help="Explicit mountpoint path to unmount (default: auto-detected from MODELS_ROOT)",
    )
    parser.add_argument(
        "--run", action="store_true",
        help="Immediately launch the generated script in a detached tmux session",
    )
    parser.set_defaults(handler=_cmd_dw_generate)


def _add_tmux_watch_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--filter", type=str, default=None,
        help="Glob pattern to filter session names (e.g. 'dw*', 'hf_*')",
    )
    parser.add_argument(
        "-i", "--interval", type=float, default=2.0,
        help="Refresh interval in seconds (default: 2.0)",
    )
    parser.add_argument(
        "-l", "--lines", type=int, default=5,
        help="Recent output lines to show per session (default: 5)",
    )
    parser.add_argument(
        "--once", action="store_true",
        help="Render a single snapshot and exit",
    )
    parser.set_defaults(handler=_cmd_tmux_watch)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="modelmanage",
        description="AI model downloading, manifest generation, tmux monitoring, linking, deduplication, and cleanup CLI.",
    )
    parser.add_argument(
        "-V", "--version", action="version", version=f"%(prog)s {__version__}",
    )
    parser.add_argument(
        "--no-color", action="store_true",
        help="Disable ANSI color output",
    )
    parser.add_argument(
        "--root", type=str, default=None,
        help="Models root directory (default: $MODELMANAGE_ROOT or current directory)",
    )
    parser.add_argument(
        "--dws-dir", type=str, default=None,
        help="Directory storing dw*.sh scripts (default: <root>/dws)",
    )
    parser.add_argument(
        "--ts-dir", type=str, default=None,
        help="Directory storing t* manifest files (default: <dws-dir>/ts)",
    )
    parser.add_argument(
        "--all-dir", type=str, default=None,
        help="Flat symlink index directory (default: <root>/all)",
    )
    parser.add_argument(
        "--datasets-dir", type=str, default=None,
        help="Datasets root directory (default: $MODELMANAGE_DATASETS_DIR or sibling 'datasets' next to --root)",
    )
    parser.add_argument(
        "--config", type=str, default=None,
        help=(
            "Explicit mm.conf path (default: $MODELMANAGE_CONF, then "
            "~/.config/mm/mm.conf, portable ../mm.conf when CWD is a models dir, "
            "and repo mm.conf when running <repo>/dist/mm)"
        ),
    )

    subparsers = parser.add_subparsers(dest="command", metavar="<command>")

    # 1. `t` manifest management
    t_parser = subparsers.add_parser("t", help="Create, list, inspect, and validate t manifest files")
    t_sub = t_parser.add_subparsers(dest="t_command", metavar="<subcommand>")

    t_new = t_sub.add_parser(
        "new", help="Create the next blank t<N> manifest file in dws/ts and open it in an editor"
    )
    _add_t_new_args(t_new)

    t_list = t_sub.add_parser("list", aliases=["ls"], help="List all t manifest files")
    t_list.set_defaults(handler=_cmd_t_list)

    t_show = t_sub.add_parser("show", help="Parse and display a t manifest (default: latest)")
    t_show.add_argument("ref", nargs="?", default=None, help="Manifest path, 't20', or '20'")
    t_show.add_argument(
        "--tree", action="store_true",
        help="Display the resolved download folder structure as a tree",
    )
    t_show.set_defaults(handler=_cmd_t_show)

    t_val = t_sub.add_parser("validate", help="Validate a t manifest for syntax issues")
    t_val.add_argument("ref", nargs="?", default=None, help="Manifest path, 't20', or '20'")
    t_val.set_defaults(handler=_cmd_t_validate)

    # Shortcut: `new-t`
    new_t_shortcut = subparsers.add_parser(
        "new-t", help="Shortcut for `t new`: create the next blank t<N> file and open it in an editor"
    )
    _add_t_new_args(new_t_shortcut)

    # 2. `dw` download scripts
    dw_parser = subparsers.add_parser("dw", help="Generate, list, and run dw<X>.sh download scripts")
    dw_sub = dw_parser.add_subparsers(dest="dw_command", metavar="<subcommand>")

    dw_gen = dw_sub.add_parser(
        "generate", aliases=["gen"], help="Generate the next dw<X>.sh script from a t file"
    )
    _add_dw_generate_args(dw_gen)

    dw_list = dw_sub.add_parser("list", aliases=["ls"], help="List dw*.sh download scripts")
    dw_list.set_defaults(handler=_cmd_dw_list)

    dw_run = dw_sub.add_parser("run", help="Launch a dw<X>.sh script in a detached tmux session")
    dw_run.add_argument("ref", nargs="?", default=None, help="Script path, 'dw23.sh', or '23' (default: latest)")
    dw_run.add_argument("--session", type=str, default=None, help="Custom tmux session name")
    dw_run.add_argument(
        "--umount", action="store_true",
        help="Pass --umount to gracefully unmount the storage mountpoint after completion",
    )
    dw_run.add_argument(
        "--shutdown", action="store_true",
        help="Pass --shutdown to gracefully shut down the system after completion",
    )
    dw_run.add_argument(
        "--umount-target", type=str, default=None,
        help="Pass --umount-target PATH to override the unmount target",
    )
    dw_run.set_defaults(handler=_cmd_dw_run)

    # Shortcuts: `generate` / `gen`
    gen_shortcut = subparsers.add_parser(
        "generate", aliases=["gen"], help="Shortcut for `dw generate`"
    )
    _add_dw_generate_args(gen_shortcut)

    # 3. `tmux` session monitoring
    tmux_parser = subparsers.add_parser("tmux", help="Monitor, inspect, attach, and manage tmux sessions")
    tmux_sub = tmux_parser.add_subparsers(dest="tmux_command", metavar="<subcommand>")

    tmux_list = tmux_sub.add_parser(
        "list", aliases=["ls", "status"], help="List running tmux sessions and latest output"
    )
    tmux_list.add_argument("--filter", type=str, default=None, help="Glob pattern to filter session names")
    tmux_list.add_argument("--json", action="store_true", help="Output JSON")
    tmux_list.set_defaults(handler=_cmd_tmux_list)

    tmux_watch = tmux_sub.add_parser("watch", help="Live auto-refreshing monitor for tmux sessions")
    _add_tmux_watch_args(tmux_watch)

    tmux_logs = tmux_sub.add_parser(
        "logs", aliases=["peek", "tail"], help="Capture recent output from a tmux session"
    )
    tmux_logs.add_argument("session", type=str, help="Tmux session or pane target")
    tmux_logs.add_argument("-n", "--lines", type=int, default=40, help="Number of lines to capture (default: 40)")
    tmux_logs.set_defaults(handler=_cmd_tmux_logs)

    tmux_attach = tmux_sub.add_parser("attach", help="Attach to a tmux session")
    tmux_attach.add_argument("session", nargs="?", default=None, help="Session name (optional if only one exists)")
    tmux_attach.set_defaults(handler=_cmd_tmux_attach)

    tmux_kill = tmux_sub.add_parser("kill", help="Kill a running tmux session")
    tmux_kill.add_argument("session", type=str, help="Session name to terminate")
    tmux_kill.set_defaults(handler=_cmd_tmux_kill)

    # Shortcut: `monitor`
    monitor_shortcut = subparsers.add_parser(
        "monitor", help="Shortcut for `tmux watch`: live dashboard of running tmux sessions"
    )
    _add_tmux_watch_args(monitor_shortcut)

    # 4. `link`
    link_parser = subparsers.add_parser("link", help="Symlink model files (e.g. .gguf) into all/")
    link_parser.add_argument("--target-dir", type=str, default=None, help="Destination link directory (default: <root>/all)")
    link_parser.add_argument("--ext", type=str, default=".gguf", help="Comma-separated file extensions (default: .gguf)")
    link_parser.add_argument("--exclude", action="append", default=[], help="Directory name to exclude (repeatable)")
    link_parser.add_argument("--rebuild", action="store_true", help="Clear existing symlinks in target dir before relinking")
    link_parser.add_argument("--no-prune", action="store_true", help="Do not remove broken symlinks")
    link_parser.add_argument("--relative", action="store_true", help="Create relative symlinks instead of absolute")
    link_parser.add_argument("--dry-run", action="store_true", help="Preview changes without modifying disk")
    link_parser.add_argument("-v", "--verbose", action="store_true", help="Print each created/pruned link")
    link_parser.set_defaults(handler=_cmd_link)

    # 5. `cleanup`
    clean_parser = subparsers.add_parser(
        "cleanup", help="Find and clean dangling links, partial downloads, empty dirs, and weightless repos (dry-run by default)"
    )
    clean_parser.add_argument("--dangling-links", action="store_true", help="Check for broken symlinks")
    clean_parser.add_argument("--partial", action="store_true", help="Check for incomplete download files (*.aria2, *.part, *.tmp)")
    clean_parser.add_argument("--empty-dirs", action="store_true", help="Check for empty directories")
    clean_parser.add_argument("--weightless-repos", action="store_true", help="Check for model subdirectories containing zero weight files")
    clean_parser.add_argument("--all", action="store_true", help="Run all cleanup checks")
    clean_parser.add_argument("--min-age-hours", type=float, default=0.0, help="Only flag partial downloads older than N hours")
    clean_parser.add_argument("--exclude", action="append", default=[], help="Glob pattern to exclude (repeatable)")
    clean_parser.add_argument("--apply", action="store_true", help="Execute deletions (default is dry-run)")
    clean_parser.set_defaults(handler=_cmd_cleanup)

    # 6. `dedupe`
    dedupe_parser = subparsers.add_parser("dedupe", help="HDD-friendly recursive GGUF duplicate finder")
    dedupe_parser.add_argument("path", nargs="?", default=None, help="Root directory to scan (default: workspace root)")
    dedupe_parser.add_argument("--mode", choices=("exact", "payload", "both"), default="both", help="Duplicate check mode (default: both)")
    dedupe_parser.add_argument("--sample-mib", type=int, default=DEFAULT_SAMPLE_MIB, help="MiB per first/mid/last sample (default: 4)")
    dedupe_parser.add_argument("--chunk-mib", type=int, default=DEFAULT_CHUNK_MIB, help="Full-hash read chunk in MiB (default: 16)")
    dedupe_parser.add_argument("--cache", type=str, default=None, help="SQLite cache path")
    dedupe_parser.add_argument("--quick-only", action="store_true", help="Stop after sampled fingerprints")
    dedupe_parser.add_argument("--action", choices=("report", "symlink", "delete"), default="report", help="Action on confirmed exact duplicates (default: report)")
    dedupe_parser.add_argument("--apply", action="store_true", help="Execute --action symlink/delete (default is dry-run)")
    dedupe_parser.add_argument("-q", "--quiet", action="store_true", help="Suppress progress messages on stderr")
    dedupe_parser.set_defaults(handler=_cmd_dedupe)

    # 7. `stats`
    stats_parser = subparsers.add_parser(
        "stats", aliases=["status"], help="Show workspace disk usage, model counts, link health, and script counts"
    )
    stats_parser.set_defaults(handler=_cmd_stats)

    # 8. `ls` (list models)
    ls_parser = subparsers.add_parser("ls", aliases=["list"], help="List local models (or model directories) across categories")
    ls_parser.add_argument("category", nargs="?", default=None, help="Filter by category (e.g. text, image, video, datasets)")
    ls_parser.add_argument("--ext", type=str, default=None, help="Comma-separated extensions (e.g. gguf,safetensors or 'all')")
    ls_parser.add_argument("--dirs", "--repos", action="store_true", dest="dirs", help="List top-level model directories instead of individual files")
    ls_parser.add_argument("--datasets", action="store_true", help="Include datasets directory")
    ls_parser.add_argument("--sort", choices=("name", "size", "mtime", "category"), default="name", help="Sort order (default: name)")
    ls_parser.add_argument("-r", "--reverse", action="store_true", help="Reverse sort order")
    ls_parser.add_argument("--min-size", type=str, default=None, help="Minimum size filter (e.g. 500M, 4G)")
    ls_parser.add_argument("--max-size", type=str, default=None, help="Maximum size filter (e.g. 20G)")
    ls_parser.add_argument("-n", "--limit", type=int, default=0, help="Show at most N results")
    ls_parser.add_argument("--paths", action="store_true", help="Print full paths only (one per line)")
    ls_parser.add_argument("--json", action="store_true", help="Output JSON")
    ls_parser.set_defaults(handler=_cmd_ls)

    # 9. `find` (search models)
    find_parser = subparsers.add_parser("find", aliases=["search"], help="Search for models by name, glob, or quantization")
    find_parser.add_argument("query", type=str, help="Case-insensitive substring or glob pattern (e.g. qwen, '*Q8_0*')")
    find_parser.add_argument("-c", "--category", type=str, default=None, help="Restrict search to a category")
    find_parser.add_argument("--ext", type=str, default=None, help="Comma-separated extensions (e.g. gguf,safetensors or 'all')")
    find_parser.add_argument("--datasets", action="store_true", help="Include datasets directory")
    find_parser.add_argument("--sort", choices=("name", "size", "mtime", "category"), default="name", help="Sort order (default: name)")
    find_parser.add_argument("-r", "--reverse", action="store_true", help="Reverse sort order")
    find_parser.add_argument("-n", "--limit", type=int, default=0, help="Show at most N results")
    find_parser.add_argument("--paths", action="store_true", help="Print full paths only (one per line)")
    find_parser.add_argument("--json", action="store_true", help="Output JSON")
    find_parser.set_defaults(handler=_cmd_find)

    # 10. `info` (inspect model)
    info_parser = subparsers.add_parser("info", aliases=["inspect"], help="Inspect a GGUF file, safetensors file, or model directory")
    info_parser.add_argument("target", type=str, help="Model path, filename, or unique workspace query")
    info_parser.add_argument("--all-kv", action="store_true", help="Print all parsed metadata key/value pairs")
    info_parser.add_argument("--json", action="store_true", help="Output JSON")
    info_parser.set_defaults(handler=_cmd_info)

    # 11. `du` (disk usage & space hogs)
    du_parser = subparsers.add_parser("du", aliases=["disk"], help="Show drive free space and largest model directories or files")
    du_parser.add_argument("category", nargs="?", default=None, help="Restrict to a category")
    du_parser.add_argument("--files", action="store_true", help="Show largest individual weight files instead of directories")
    du_parser.add_argument("--datasets", action="store_true", help="Include datasets directory")
    du_parser.add_argument("-n", "--top", type=int, default=20, help="Number of largest entries to show (default: 20, 0 = all)")
    du_parser.add_argument("--json", action="store_true", help="Output JSON")
    du_parser.set_defaults(handler=_cmd_du)

    # 12. `rm` (safe dry-run-first removal)
    rm_parser = subparsers.add_parser("rm", aliases=["remove"], help="Safely remove model files or directories (dry-run by default)")
    rm_parser.add_argument("targets", nargs="+", help="Model path(s), filename(s), or unique workspace query")
    rm_parser.add_argument("--keep-links", action="store_true", help="Do not prune affected symlinks in all/")
    rm_parser.add_argument("--apply", action="store_true", help="Execute deletions (default is dry-run)")
    rm_parser.set_defaults(handler=_cmd_rm)

    # 13. `mv` (safe dry-run-first move / recategorize)
    mv_parser = subparsers.add_parser("mv", aliases=["move"], help="Move or recategorize a model and update all/ symlinks (dry-run by default)")
    mv_parser.add_argument("source", type=str, help="Source model path, filename, or unique workspace query")
    mv_parser.add_argument("destination", type=str, help="Destination category name or path")
    mv_parser.add_argument("-f", "--force", action="store_true", help="Overwrite destination if it already exists")
    mv_parser.add_argument("--no-relink", action="store_true", help="Do not update affected symlinks in all/")
    mv_parser.add_argument("--apply", action="store_true", help="Execute move (default is dry-run)")
    mv_parser.set_defaults(handler=_cmd_mv)

    # 14. `doctor` (workspace & tool diagnostics)
    doctor_parser = subparsers.add_parser("doctor", aliases=["check"], help="Check workspace directories, disk space, CLI tools, HF auth, and symlink health")
    doctor_parser.add_argument("--json", action="store_true", help="Output JSON")
    doctor_parser.set_defaults(handler=_cmd_doctor)

    # 15. `config` (show active configuration)
    config_parser = subparsers.add_parser(
        "config",
        help="Show resolved workspace paths, loaded mm.conf files, sync settings, model stores, and env overrides",
    )
    config_parser.add_argument("--json", action="store_true", help="Output JSON")
    config_parser.set_defaults(handler=_cmd_config)

    # 16. `sync` (publish model inventory to Podlab lists endpoint)
    sync_parser = subparsers.add_parser(
        "sync",
        help="Publish local model inventory (including external disks) to the configured Podlab lists endpoint",
        description="POST scanned model metadata to sync_endpoint with system_tag; models from model_store_paths are tagged storageType=external.",
    )
    sync_parser.set_defaults(handler=_cmd_sync)

    # 17. `self-upgrade` (pull latest ModelManage and rebuild/reinstall)
    self_parser = subparsers.add_parser(
        "self-upgrade",
        aliases=["upgrade"],
        help="Pull latest ModelManage changes and rebuild/reinstall",
        description=(
            "Upgrade ModelManage by pulling its git checkout and rebuilding the zipapp "
            "or reinstalling via pip/uv."
        ),
    )
    self_parser.add_argument("--repo", type=Path, default=None, help="Path to local ModelManage git checkout")
    self_parser.add_argument(
        "--url",
        default=DEFAULT_UPSTREAM_URL,
        help=f"Upstream git URL when no local checkout is present (default: {DEFAULT_UPSTREAM_URL})",
    )
    self_parser.add_argument(
        "--method",
        choices=["auto", "zipapp", "pip", "uv"],
        default="auto",
        help="Reinstall method (default: auto)",
    )
    self_parser.add_argument("-o", "--output", type=Path, default=None, help="Custom zipapp output path")
    self_parser.add_argument("--no-pull", action="store_true", help="Skip git pull and only rebuild/reinstall")
    self_parser.add_argument("--check", action="store_true", help="Check if updates are available without modifying files")
    self_parser.add_argument("--dry-run", action="store_true", help="Preview detected checkout, method, and actions")
    self_parser.add_argument("--force", action="store_true", help="Pull even if local ModelManage checkout has uncommitted changes")
    self_parser.set_defaults(handler=_cmd_self_upgrade)

    # 18. `version` and `help` standard subcommands
    version_parser = subparsers.add_parser("version", help="Print CLI version")
    version_parser.set_defaults(handler=_cmd_version)
    help_parser = subparsers.add_parser("help", help="Show help (optionally for a command)")
    help_parser.add_argument("topic", nargs="?", default=None, help="Command to show help for")
    help_parser.set_defaults(handler=_cmd_help)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    prev_disabled = Style._forced_disabled
    if args.no_color:
        Style.set_enabled(False)
    try:
        if not getattr(args, "handler", None):
            # Print subcommand help if a group was invoked without a subcommand
            if args.command in {"t", "dw", "tmux"}:
                parser.parse_args([args.command, "--help"])
            else:
                parser.print_help()
            return 0

        # Version/help and self-upgrade must not depend on a valid workspace/config file.
        if args.handler in (_cmd_self_upgrade, _cmd_version, _cmd_help):
            return args.handler(args, None)
        config = WorkspaceConfig.resolve(
            root=args.root,
            dws_dir=args.dws_dir,
            ts_dir=args.ts_dir,
            all_dir=args.all_dir,
            datasets_dir=args.datasets_dir,
            config_file=args.config,
        )
        return args.handler(args, config)
    except BrokenPipeError:
        return 0
    except (FileNotFoundError, FileExistsError, ValueError, TmuxError) as exc:
        print(f"{Style.red('Error:')} {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    finally:
        Style.set_enabled(not prev_disabled)


if __name__ == "__main__":
    raise SystemExit(main())
