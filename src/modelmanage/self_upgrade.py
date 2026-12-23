"""Self-upgrade engine for ModelManage (git checkout pull + zipapp/pip/uv reinstall)."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path

from . import __version__
from .formatting import Style

DEFAULT_UPSTREAM_URL = "https://github.com/nkitan/ModelManage.git"
_VERSION_RE = re.compile(r'__version__\s*=\s*["\']([^"\']+)["\']')


def parse_semver(raw: str) -> tuple[int, int, int]:
    """Parse an X.Y.Z version string, ignoring pre-release/build suffixes."""
    match = re.match(r"^\s*(\d+)\.(\d+)\.(\d+)", raw.strip())
    if not match:
        raise ValueError(f"Invalid semantic version: {raw!r}")
    return int(match.group(1)), int(match.group(2)), int(match.group(3))


def version_is_less(current: str, candidate: str) -> bool:
    """Return True when ``current`` is strictly older than ``candidate``."""
    try:
        return parse_semver(current) < parse_semver(candidate)
    except ValueError:
        return False


def _extract_version_text(text: str) -> str | None:
    match = _VERSION_RE.search(text)
    return match.group(1).strip() if match else None


def _read_version_from_path(repo_root: Path) -> str | None:
    init_file = repo_root / "src" / "modelmanage" / "__init__.py"
    try:
        if not init_file.is_file():
            return None
        return _extract_version_text(init_file.read_text(encoding="utf-8"))
    except OSError:
        return None


def _read_version_from_git(repo_root: Path, git_ref: str) -> str | None:
    for rel in ("src/modelmanage/__init__.py", "pyproject.toml"):
        res = _git_show(repo_root, git_ref, rel)
        if res is None:
            continue
        ver = _extract_version_text(res) if rel.endswith(".py") else None
        if ver is None:
            match = re.search(r'^version\s*=\s*["\']([^"\']+)["\']', res, re.MULTILINE)
            ver = match.group(1).strip() if match else None
        if ver:
            return ver
    return None


def _git_show(repo_root: Path, git_ref: str, rel_path: str) -> str | None:
    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    try:
        res = subprocess.run(
            ["git", "-C", str(repo_root), "show", f"{git_ref}:{rel_path}"],
            capture_output=True,
            text=True,
            env=env,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return res.stdout if res.returncode == 0 else None


def _clone_upstream_to(temp_root: Path, upstream_url: str, *, name: str = "ModelManage") -> Path:
    target = temp_root / name
    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    res = subprocess.run(
        ["git", "clone", "--depth", "1", upstream_url, str(target)],
        capture_output=True,
        text=True,
        env=env,
        timeout=180,
        check=False,
    )
    if res.returncode != 0:
        err = res.stderr.strip().splitlines()[-1] if res.stderr.strip() else "git clone failed"
        raise RuntimeError(err)
    return target


@dataclass(frozen=True)
class UpgradeTarget:
    repo_root: Path | None
    method: str
    zipapp_path: Path | None


def _git_run(repo_root: Path, args: list[str], *, timeout: int = 30) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    return subprocess.run(
        ["git", "-C", str(repo_root), *args],
        capture_output=True,
        text=True,
        env=env,
        timeout=timeout,
        check=False,
    )


def _is_modelmanage_checkout(path: Path) -> bool:
    return (
        (path / ".git").is_dir()
        and (path / "src" / "modelmanage" / "__init__.py").is_file()
    )


def _running_zipapp_path() -> Path | None:
    """Return the resolved path to the running zipapp executable if invoked as one."""
    if not sys.argv:
        return None
    argv0 = Path(sys.argv[0])
    if not argv0.exists():
        which = shutil.which(sys.argv[0])
        if which:
            argv0 = Path(which)
    try:
        resolved = argv0.expanduser().resolve()
    except OSError:
        return None
    if resolved.is_file() and zipfile.is_zipfile(resolved):
        return resolved
    return None


def find_repo_checkout(explicit_repo: Path | None = None) -> Path | None:
    """Locate the local ModelManage git checkout if available."""
    if explicit_repo is not None:
        candidate = explicit_repo.expanduser().resolve()
        return candidate if _is_modelmanage_checkout(candidate) else None

    candidates: list[Path] = []
    # 1. Source tree (editable install or python3 -m modelmanage)
    try:
        candidates.append(Path(__file__).resolve().parents[2])
    except IndexError:
        pass

    # 2. Zipapp inside <repo>/dist/mm
    zip_path = _running_zipapp_path()
    if zip_path is not None:
        candidates.append(zip_path.parent.parent)

    # 3. MODELMANAGE_HOME env var
    env_home = os.environ.get("MODELMANAGE_HOME")
    if env_home:
        candidates.append(Path(env_home).expanduser().resolve())

    # 4. Current working directory
    candidates.append(Path.cwd().resolve())

    seen: set[Path] = set()
    for cand in candidates:
        if cand in seen:
            continue
        seen.add(cand)
        if _is_modelmanage_checkout(cand):
            return cand
    return None


def resolve_upgrade_target(
    *,
    explicit_repo: Path | None = None,
    method: str = "auto",
    zipapp_output: Path | None = None,
) -> UpgradeTarget:
    """Resolve the ModelManage source checkout, install method, and optional zipapp path."""
    repo_root = find_repo_checkout(explicit_repo)
    running_zip = _running_zipapp_path()

    resolved_method = method
    if resolved_method == "auto":
        if zipapp_output is not None or running_zip is not None:
            resolved_method = "zipapp"
        elif repo_root is not None and (repo_root / "dist" / "mm").is_file() and shutil.which("pip") is None:
            resolved_method = "zipapp"
        else:
            resolved_method = "pip"

    target_zip: Path | None = None
    if resolved_method == "zipapp":
        if zipapp_output is not None:
            target_zip = zipapp_output.expanduser().resolve()
        elif running_zip is not None:
            target_zip = running_zip
        elif repo_root is not None:
            target_zip = (repo_root / "dist" / "mm").resolve()

    return UpgradeTarget(
        repo_root=repo_root,
        method=resolved_method,
        zipapp_path=target_zip,
    )


def _verify_binary(binary_path: Path) -> str:
    """Execute the placed binary with `--version` and return its version string."""
    res = subprocess.run(
        [str(binary_path), "--version"],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if res.returncode != 0:
        err = res.stderr.strip() or res.stdout.strip() or f"exit code {res.returncode}"
        raise RuntimeError(f"built binary verification failed ({binary_path}): {err}")
    ver = res.stdout.strip()
    if not ver:
        raise RuntimeError(f"built binary produced empty --version output ({binary_path})")
    return ver


def _rebuild_zipapp(repo_root: Path, target_zip: Path) -> str:
    """Build a fresh zipapp from `repo_root`, atomically place at `target_zip`, and verify `--version`."""
    build_script = repo_root / "scripts" / "build_zipapp.py"
    if not build_script.is_file():
        raise FileNotFoundError(f"Zipapp build script not found: {build_script}")

    target_zip.parent.mkdir(parents=True, exist_ok=True)
    # Stage in target_zip.parent so os.replace stays on the same filesystem (no EXDEV).
    with tempfile.TemporaryDirectory(prefix=".modelmanage_upgrade_", dir=target_zip.parent) as tmp:
        staged_out = Path(tmp) / "mm"
        res = subprocess.run(
            [sys.executable, str(build_script), "-o", str(staged_out)],
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        if res.returncode != 0:
            err = res.stderr.strip() or res.stdout.strip() or "build_zipapp.py failed"
            raise RuntimeError(err)
        os.replace(staged_out, target_zip)
    return _verify_binary(target_zip)


def _reinstall_package(repo_root: Path, method: str) -> str:
    """Reinstall ModelManage from `repo_root` via pip or uv and verify `--version`."""
    if method == "pip":
        cmd = [sys.executable, "-m", "pip", "install", "-e", str(repo_root)]
        verify_cmd = [sys.executable, "-m", "modelmanage", "--version"]
    elif method == "uv":
        if not shutil.which("uv"):
            raise RuntimeError("uv executable not found on PATH")
        cmd = ["uv", "tool", "install", "--force", "-e", str(repo_root)]
        verify_cmd = ["mm", "--version"]
    else:
        raise ValueError(f"Unsupported install method: {method}")

    res = subprocess.run(cmd, capture_output=True, text=True, timeout=300, check=False)
    if res.returncode != 0:
        err = res.stderr.strip().splitlines()[-1] if res.stderr.strip() else f"{method} install failed"
        raise RuntimeError(err)

    v_res = subprocess.run(verify_cmd, capture_output=True, text=True, timeout=30, check=False)
    if v_res.returncode != 0 or not v_res.stdout.strip():
        raise RuntimeError(f"post-install version verification failed for {method}")
    return v_res.stdout.strip()


def self_upgrade(
    *,
    explicit_repo: Path | None = None,
    upstream_url: str = DEFAULT_UPSTREAM_URL,
    method: str = "auto",
    zipapp_output: Path | None = None,
    no_pull: bool = False,
    check_only: bool = False,
    dry_run: bool = False,
    force: bool = False,
) -> int:
    """Upgrade ModelManage from its git checkout (or upstream URL if standalone)."""
    if explicit_repo is not None and find_repo_checkout(explicit_repo) is None:
        print(
            Style.red(f"Error: not a valid ModelManage git checkout: {explicit_repo}"),
            file=sys.stderr,
        )
        return 1

    target = resolve_upgrade_target(
        explicit_repo=explicit_repo,
        method=method,
        zipapp_output=zipapp_output,
    )

    if dry_run:
        print(Style.bold("Dry run: self-upgrade plan"))
        print(f"  current version : {__version__}")
        print(f"  method          : {target.method}")
        print(f"  repo checkout   : {target.repo_root or Style.dim(f'(none; would clone {upstream_url})')}")
        if target.zipapp_path is not None:
            print(f"  zipapp target   : {target.zipapp_path}")
        print(f"  git pull        : {'skip (--no-pull)' if no_pull else 'yes'}")
        return 0

    # Standalone zipapp/install with no local checkout: clone upstream to temp dir
    if target.repo_root is None:
        if no_pull:
            print(
                Style.red("Error: --no-pull requires a local ModelManage git checkout (pass --repo PATH)."),
                file=sys.stderr,
            )
            return 1

        try:
            with tempfile.TemporaryDirectory(prefix="modelmanage_clone_") as tmp:
                tmp_repo = _clone_upstream_to(Path(tmp), upstream_url)
                remote_ver = _read_version_from_path(tmp_repo)
                current_ver = __version__
                newer = bool(remote_ver and version_is_less(current_ver, remote_ver))
                if check_only:
                    env = os.environ.copy()
                    env["GIT_TERMINAL_PROMPT"] = "0"
                    r_ls = subprocess.run(
                        ["git", "ls-remote", upstream_url, "HEAD"],
                        capture_output=True,
                        text=True,
                        env=env,
                        timeout=30,
                        check=False,
                    )
                    remote_sha = r_ls.stdout.split()[0][:7] if r_ls.returncode == 0 and r_ls.stdout.strip() else "unknown"
                    if newer:
                        print(
                            Style.yellow(
                                f"Update available: {current_ver} -> {remote_ver} "
                                f"(upstream {remote_sha}, {upstream_url})."
                            )
                        )
                    else:
                        print(
                            Style.green(
                                f"ModelManage is up to date ({current_ver}; upstream {remote_ver or remote_sha} @ {remote_sha})."
                            )
                        )
                    return 0

                if remote_ver and not newer and not force:
                    print(
                        Style.green(
                            f"ModelManage is already up to date ({current_ver}; remote {remote_ver})."
                        )
                    )
                    return 0

                if target.method == "zipapp" and target.zipapp_path is not None:
                    try:
                        verified_ver = _rebuild_zipapp(tmp_repo, target.zipapp_path)
                    except (FileNotFoundError, RuntimeError, OSError) as exc:
                        print(Style.red(f"Error: {exc}"), file=sys.stderr)
                        return 1
                    print(
                        Style.green(
                            f"Upgraded zipapp at {target.zipapp_path} from {upstream_url} "
                            f"(verified: {verified_ver})."
                        )
                    )
                    return 0
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
            print(Style.red(f"Error: {exc}"), file=sys.stderr)
            return 1

        if target.method in ("pip", "uv"):
            cmd = (
                [sys.executable, "-m", "pip", "install", "--upgrade", f"git+{upstream_url}"]
                if target.method == "pip"
                else ["uv", "tool", "install", "--force", f"git+{upstream_url}"]
            )
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=300, check=False)
            if res.returncode != 0:
                err = res.stderr.strip().splitlines()[-1] if res.stderr.strip() else "upgrade failed"
                print(Style.red(f"Error: {err}"), file=sys.stderr)
                return 1
            print(Style.green(f"Upgraded ModelManage via {target.method} from {upstream_url}."))
            return 0

    repo_root = target.repo_root
    assert repo_root is not None

    # Determine remote & branch
    r_rem = _git_run(repo_root, ["remote"], timeout=10)
    remotes = [x.strip() for x in r_rem.stdout.splitlines() if x.strip()]
    remote = "origin" if "origin" in remotes else (remotes[0] if remotes else "")
    branch = _git_run(repo_root, ["branch", "--show-current"], timeout=10).stdout.strip() or "main"
    before_sha = _git_run(repo_root, ["rev-parse", "--short", "HEAD"], timeout=10).stdout.strip()

    if check_only:
        if not remote:
            print(Style.red(f"Error: no git remote configured in {repo_root}"), file=sys.stderr)
            return 1
        r_fetch = _git_run(
            repo_root,
            ["fetch", remote, f"+refs/heads/{branch}:refs/remotes/{remote}/{branch}"],
            timeout=60,
        )
        if r_fetch.returncode != 0:
            err = r_fetch.stderr.strip().splitlines()[-1] if r_fetch.stderr.strip() else "git fetch failed"
            print(Style.red(f"Error: {err}"), file=sys.stderr)
            return 1
        remote_sha = _git_run(repo_root, ["rev-parse", "--short", f"{remote}/{branch}"], timeout=10).stdout.strip()
        remote_ver = _read_version_from_git(repo_root, f"{remote}/{branch}")
        current_ver = __version__
        if remote_ver and version_is_less(current_ver, remote_ver):
            ahead_behind = _git_run(
                repo_root, ["rev-list", "--count", f"HEAD..{remote}/{branch}"], timeout=10
            ).stdout.strip()
            print(
                Style.yellow(
                    f"Update available: {current_ver} -> {remote_ver} "
                    f"({before_sha} -> {remote_sha}, {ahead_behind or '?'} commit(s) behind {remote}/{branch})."
                )
            )
        elif before_sha == remote_sha:
            print(Style.green(f"ModelManage is up to date ({current_ver} @ {before_sha})."))
        else:
            print(
                Style.green(
                    f"ModelManage is up to date ({current_ver}; local checkout {before_sha}, "
                    f"upstream {remote_ver or remote_sha})."
                )
            )
        return 0

    if not no_pull:
        if not remote:
            print(Style.red(f"Error: no git remote configured in {repo_root}"), file=sys.stderr)
            return 1

        # Fetch latest refs and only upgrade when the remote version is newer.
        r_fetch_pre = _git_run(
            repo_root,
            ["fetch", remote, f"+refs/heads/{branch}:refs/remotes/{remote}/{branch}"],
            timeout=60,
        )
        if r_fetch_pre.returncode != 0:
            err = r_fetch_pre.stderr.strip().splitlines()[-1] if r_fetch_pre.stderr.strip() else "git fetch failed"
            print(Style.red(f"Error: {err}"), file=sys.stderr)
            return 1
        remote_ver = _read_version_from_git(repo_root, f"{remote}/{branch}")
        if remote_ver and __version__ and not version_is_less(__version__, remote_ver) and not force:
            if parse_semver(__version__) > parse_semver(remote_ver):
                print(
                    Style.green(
                        f"ModelManage local version {__version__} is newer than remote {remote_ver}; no upgrade performed."
                    )
                )
            else:
                print(
                    Style.green(
                        f"ModelManage is already up to date ({__version__}; remote {remote_ver})."
                    )
                )
            return 0

        # Verify working tree cleanliness before pulling
        if not force:
            r_dirty = _git_run(repo_root, ["status", "--porcelain"], timeout=15)
            if r_dirty.returncode == 0 and r_dirty.stdout.strip():
                print(
                    Style.red(
                        f"Error: uncommitted changes in {repo_root}; "
                        "commit/stash them or pass --force."
                    ),
                    file=sys.stderr,
                )
                return 1

        r_pull = _git_run(repo_root, ["pull", "--ff-only", remote, branch], timeout=120)
        if r_pull.returncode != 0:
            err = r_pull.stderr.strip().splitlines()[-1] if r_pull.stderr.strip() else "git pull failed"
            print(Style.red(f"Error: {err}"), file=sys.stderr)
            return 1

    after_sha = _git_run(repo_root, ["rev-parse", "--short", "HEAD"], timeout=10).stdout.strip()

    try:
        if target.method == "zipapp":
            assert target.zipapp_path is not None
            verified_ver = _rebuild_zipapp(repo_root, target.zipapp_path)
            reinstall_note = f"rebuilt zipapp {target.zipapp_path}, verified: {verified_ver}"
        else:
            verified_ver = _reinstall_package(repo_root, target.method)
            reinstall_note = f"reinstalled via {target.method}, verified: {verified_ver}"
    except (FileNotFoundError, RuntimeError, ValueError, OSError) as exc:
        print(Style.red(f"Error: {exc}"), file=sys.stderr)
        return 1

    if before_sha and after_sha and before_sha != after_sha:
        print(Style.green(f"Upgraded ModelManage: {before_sha} -> {after_sha} ({reinstall_note})."))
    elif no_pull:
        print(Style.green(f"Rebuilt ModelManage @ {after_sha or __version__} ({reinstall_note})."))
    else:
        print(Style.green(f"ModelManage is already up to date ({after_sha or __version__}; {reinstall_note})."))
    return 0