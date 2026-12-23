"""Manifest (`t` file) creation, discovery, parsing, and validation."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote, urlparse

from .fs import path_exists, path_is_dir, path_is_file, path_is_symlink, path_lexists, path_resolve

DEFAULT_CATEGORY = "text"

T_FILE_RE = re.compile(r"^t(\d+)$")

KNOWN_FILE_EXTENSIONS = {
    ".gguf",
    ".safetensors",
    ".bin",
    ".pt",
    ".pth",
    ".ckpt",
    ".onnx",
    ".model",
    ".json",
    ".jsonl",
    ".yaml",
    ".yml",
    ".txt",
    ".md",
    ".py",
    ".zip",
    ".tar",
    ".gz",
    ".bz2",
    ".xz",
    ".mp4",
    ".webm",
    ".jpg",
    ".jpeg",
    ".png",
    ".tokenizer",
    ".tiktoken",
    ".parquet",
    ".csv",
    ".tsv",
    ".arrow",
    ".zst",
    ".lz4",
    ".h5",
    ".hdf5",
    ".sqlite",
    ".sqlite3",
    ".wav",
    ".mp3",
    ".flac",
    ".webp",
    ".pdf",
    ".tgz",
}

TEMPLATE_CONTENT = """# ModelManage download manifest
#
# Syntax:
#   <category>:                              Target category directory (default: text)
#   datasets:                                Store entries in DATASETS_ROOT (sibling datasets/ dir)
#   datasets/<subcat>:                       Store entries in DATASETS_ROOT/<subcat>
#   -<subfolder>                             Optional child directory under current category
#   owner/repo                               Whole Hugging Face repo (hf download)
#   owner/repo/subdir                        Hugging Face directory subtree (hf download --include)
#   owner/repo/model-Q8_0.gguf               Exact Hugging Face file (aria2c + HF token)
#   datasets/owner/repo                      Hugging Face dataset repo (stored in DATASETS_ROOT)
#   https://huggingface.co/.../model.gguf    Direct URL (aria2c)
#   https://github.com/owner/repo.git        Git repository (git clone)
#
# Example:
# text:
# unsloth/Qwen3-8B-GGUF/Qwen3-8B-Q8_0.gguf
#
# image:
# -MyModel
# https://huggingface.co/owner/repo/resolve/main/weights.safetensors
#
# datasets:
# HuggingFaceFW/fineweb
"""


@dataclass(frozen=True)
class TFileInfo:
    """Metadata about a numbered `t<N>` manifest file."""

    number: int
    path: Path
    size: int
    mtime: float


@dataclass(frozen=True)
class DownloadEntry:
    """A single parsed download instruction from a `t` manifest."""

    kind: str  # "git" | "direct_url" | "hf_repo" | "hf_file" | "hf_dir"
    line_number: int
    raw: str
    category: str
    subfolder: str | None
    base_dir: str
    url: str | None = None
    repo_id: str | None = None
    subpath: str | None = None
    target_dir: str | None = None
    filename: str | None = None
    storage: str = "models"  # "models" | "datasets"
    repo_type: str = "model"  # "model" | "dataset"


@dataclass(frozen=True)
class ManifestWarning:
    """A non-fatal parse warning for a line in a `t` manifest."""

    line_number: int
    raw: str
    message: str


@dataclass
class ParsedManifest:
    """Structured result of parsing a `t` manifest file."""

    entries: list[DownloadEntry] = field(default_factory=list)
    warnings: list[ManifestWarning] = field(default_factory=list)
    categories: list[str] = field(default_factory=list)
    source_path: Path | None = None


def is_probably_file(path: str) -> bool:
    """Return True if the final component of a Hugging Face shorthand path looks like a file."""
    name = path.rsplit("/", 1)[-1].lower()
    for ext in KNOWN_FILE_EXTENSIONS:
        if name.endswith(ext):
            return True
    return "." in name


def normalize_filename(filename: str, repo_name: str = "") -> str:
    """Normalize downloaded filenames while preserving quantization suffixes.

    - ``mmproj-BF16.gguf`` -> ``<repo>-mmproj-BF16.gguf``
    - ``Model-Q8_0.gguf`` -> ``model-Q8_0.gguf``
    """
    filename = unquote(filename)

    if filename.startswith("mmproj"):
        prefix = repo_name.lower().replace("-gguf", "")
        if prefix:
            return f"{prefix}-{filename}"
        return filename

    last_dash = filename.rfind("-")
    if last_dash != -1:
        return filename[:last_dash].lower() + filename[last_dash:]

    return filename.lower()


def is_dataset_category(category: str) -> bool:
    """Return True if a manifest category targets the datasets root."""
    cleaned = category.strip().strip("/").lower()
    return cleaned in {"dataset", "datasets"} or cleaned.startswith(("dataset/", "datasets/"))


def dataset_relative_category(category: str) -> str:
    """Strip a leading `dataset`/`datasets` prefix from a category path."""
    parts = [p for p in category.strip().strip("/").split("/") if p]
    if parts and parts[0].lower() in {"dataset", "datasets"}:
        parts = parts[1:]
    return "/".join(parts)


def is_hf_dataset_url(url: str) -> bool:
    """Return True if `url` points to a Hugging Face dataset."""
    parsed = urlparse(url)
    parts = [p for p in parsed.path.split("/") if p]
    return (
        parsed.netloc.lower() in {"huggingface.co", "www.huggingface.co"}
        and len(parts) >= 2
        and parts[0].lower() == "datasets"
    )


def hf_dataset_repo_from_url(url: str) -> str | None:
    """Return `owner/repo` if `url` is a plain HF dataset repo URL (no file/tree subpath)."""
    parsed = urlparse(url)
    parts = [p for p in parsed.path.split("/") if p]
    if (
        parsed.netloc.lower() in {"huggingface.co", "www.huggingface.co"}
        and len(parts) == 3
        and parts[0].lower() == "datasets"
    ):
        return f"{parts[1]}/{parts[2]}"
    return None


def get_hf_repo_from_url(url: str) -> str:
    """Extract the repository name from a Hugging Face URL."""
    parsed = urlparse(url)
    parts = [p for p in parsed.path.split("/") if p]
    if parsed.netloc.lower() in {"huggingface.co", "www.huggingface.co"}:
        if len(parts) >= 3 and parts[0].lower() in {"datasets", "spaces"}:
            return parts[2]
        if len(parts) >= 2:
            return parts[1]
    return ""


def get_filename_from_url(url: str) -> str:
    """Extract the unquoted basename from a URL path."""
    parsed = urlparse(url)
    return unquote(os.path.basename(parsed.path))


def list_t_files(ts_dir: Path) -> list[TFileInfo]:
    """Return all numbered `t<N>` files in `ts_dir`, sorted numerically."""
    if not path_is_dir(ts_dir):
        return []
    results: list[TFileInfo] = []
    try:
        entries = sorted(os.scandir(ts_dir), key=lambda e: e.name)
    except OSError:
        return []
    for entry in entries:
        match = T_FILE_RE.match(entry.name)
        if not match:
            continue
        try:
            if not entry.is_file(follow_symlinks=True):
                continue
            st = entry.stat(follow_symlinks=True)
        except OSError:
            continue
        results.append(
            TFileInfo(
                number=int(match.group(1)),
                path=ts_dir / entry.name,
                size=st.st_size,
                mtime=st.st_mtime,
            )
        )
    results.sort(key=lambda item: item.number)
    return results


def next_t_number(ts_dir: Path) -> int:
    """Return the next sequential `t` number based on existing files in `ts_dir`."""
    existing = list_t_files(ts_dir)
    if not existing:
        return 1
    return existing[-1].number + 1


def resolve_t_file(ts_dir: Path, ref: str | None = None) -> Path:
    """Resolve a user-supplied manifest reference (None -> latest, 't20', '20', or path)."""
    if ref is None:
        existing = list_t_files(ts_dir)
        if not existing:
            raise FileNotFoundError(f"No numbered t files found in {ts_dir}")
        return existing[-1].path

    candidate = Path(ref).expanduser()
    if path_is_file(candidate):
        return path_resolve(candidate)

    in_ts = ts_dir / ref
    if path_is_file(in_ts):
        return path_resolve(in_ts)

    if ref.isdigit():
        numbered = ts_dir / f"t{ref}"
        if path_is_file(numbered):
            return path_resolve(numbered)

    raise FileNotFoundError(f"Manifest file not found: {ref} (checked {ts_dir})")


def create_t_file(
    ts_dir: Path,
    number: int | None = None,
    *,
    template: bool = False,
    categories: list[str] | None = None,
    force: bool = False,
) -> Path:
    """Create a new `t<N>` file in `ts_dir`.

    By default creates a completely blank file with the next available number.
    """
    ts_dir.mkdir(parents=True, exist_ok=True)
    target_num = number if number is not None else next_t_number(ts_dir)
    if target_num <= 0:
        raise ValueError(f"t file number must be positive, got {target_num}")

    target_path = ts_dir / f"t{target_num}"
    if path_exists(target_path) and not force:
        raise FileExistsError(
            f"{target_path} already exists (pass --force to overwrite)"
        )

    parts: list[str] = []
    if template:
        parts.append(TEMPLATE_CONTENT.rstrip() + "\n")
    if categories:
        if parts:
            parts.append("\n")
        for cat in categories:
            cleaned = cat.strip().rstrip(":")
            if cleaned:
                parts.append(f"{cleaned}:\n\n")

    content = "".join(parts)
    target_path.write_text(content, encoding="utf-8")
    return target_path


def _make_base_dir(
    *,
    is_dataset: bool,
    category: str,
    subfolder: str | None,
    explicit_category: bool,
) -> str:
    if is_dataset:
        if is_dataset_category(category):
            cat_part = dataset_relative_category(category)
        elif explicit_category:
            cat_part = category.strip().strip("/")
        else:
            cat_part = ""
        parts = [p for p in (cat_part, subfolder or "") if p]
        return "/".join(parts)
    return f"{category}/{subfolder}" if subfolder else category


def _make_target(storage: str, *parts: str) -> str:
    cleaned = [p.strip("/") for p in parts if p and p.strip("/")]
    if storage == "datasets":
        return "/".join(cleaned) if cleaned else "."
    return "./" + "/".join(cleaned) if cleaned else "."


def parse_manifest(text: str, source_path: Path | None = None) -> ParsedManifest:
    """Parse a `t` manifest string into structured download entries and warnings."""
    result = ParsedManifest(source_path=source_path)
    current_category = DEFAULT_CATEGORY
    current_subfolder: str | None = None
    explicit_category = False
    seen_categories: set[str] = set()

    def _record_category(cat: str) -> None:
        if cat and cat not in seen_categories:
            seen_categories.add(cat)
            result.categories.append(cat)

    for line_no, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue

        if line.endswith(":"):
            current_category = line[:-1].strip()
            current_subfolder = None
            explicit_category = True
            _record_category(current_category)
            continue

        if line.startswith("-"):
            current_subfolder = line[1:].strip() or None
            continue

        in_dataset_section = is_dataset_category(current_category)

        # Git repositories
        if line.endswith(".git") or line.startswith("https://github"):
            _record_category(current_category)
            storage = "datasets" if in_dataset_section else "models"
            base_dir = _make_base_dir(
                is_dataset=in_dataset_section,
                category=current_category,
                subfolder=current_subfolder,
                explicit_category=explicit_category,
            )
            repo_name = line.rstrip("/").split("/")[-1]
            if repo_name.endswith(".git"):
                repo_name = repo_name[:-4]
            target = _make_target(storage, base_dir, f"{repo_name}-git")
            result.entries.append(
                DownloadEntry(
                    kind="git",
                    line_number=line_no,
                    raw=line,
                    category=current_category,
                    subfolder=current_subfolder,
                    base_dir=base_dir,
                    url=line,
                    target_dir=target,
                    storage=storage,
                    repo_type="dataset" if in_dataset_section else "model",
                )
            )
            continue

        # Explicit HTTP / HTTPS URL
        if line.startswith(("http://", "https://")):
            hf_ds_repo = hf_dataset_repo_from_url(line)
            if hf_ds_repo is not None:
                eff_category = current_category if explicit_category else "datasets"
                _record_category(eff_category)
                base_dir = _make_base_dir(
                    is_dataset=True,
                    category=current_category,
                    subfolder=current_subfolder,
                    explicit_category=explicit_category,
                )
                repo_name = hf_ds_repo.split("/", 1)[1]
                target = _make_target("datasets", base_dir, repo_name.lower())
                result.entries.append(
                    DownloadEntry(
                        kind="hf_repo",
                        line_number=line_no,
                        raw=line,
                        category=eff_category,
                        subfolder=current_subfolder,
                        base_dir=base_dir,
                        repo_id=hf_ds_repo,
                        target_dir=target,
                        storage="datasets",
                        repo_type="dataset",
                    )
                )
                continue

            is_ds = in_dataset_section or is_hf_dataset_url(line)
            eff_category = current_category if (explicit_category or not is_ds) else "datasets"
            _record_category(eff_category)
            storage = "datasets" if is_ds else "models"
            base_dir = _make_base_dir(
                is_dataset=is_ds,
                category=current_category,
                subfolder=current_subfolder,
                explicit_category=explicit_category,
            )

            filename = get_filename_from_url(line)
            if not filename:
                result.warnings.append(
                    ManifestWarning(
                        line_number=line_no,
                        raw=line,
                        message=f"Could not determine filename: {line}",
                    )
                )
                continue

            repo_name = get_hf_repo_from_url(line)
            target_name = normalize_filename(filename, repo_name=repo_name)
            result.entries.append(
                DownloadEntry(
                    kind="direct_url",
                    line_number=line_no,
                    raw=line,
                    category=eff_category,
                    subfolder=current_subfolder,
                    base_dir=base_dir,
                    url=line,
                    target_dir=_make_target(storage, base_dir),
                    filename=target_name,
                    storage=storage,
                    repo_type="dataset" if is_ds else "model",
                )
            )
            continue

        # Hugging Face shorthand
        parts = [p for p in line.split("/") if p]
        shorthand_dataset = False
        if len(parts) >= 3 and parts[0].lower() == "datasets":
            shorthand_dataset = True
            parts = parts[1:]

        is_ds = in_dataset_section or shorthand_dataset
        eff_category = current_category if (explicit_category or not is_ds) else "datasets"
        _record_category(eff_category)

        if len(parts) < 2:
            result.warnings.append(
                ManifestWarning(
                    line_number=line_no,
                    raw=line,
                    message=f"Invalid Hugging Face entry: {line}",
                )
            )
            continue

        storage = "datasets" if is_ds else "models"
        repo_type = "dataset" if is_ds else "model"
        base_dir = _make_base_dir(
            is_dataset=is_ds,
            category=current_category,
            subfolder=current_subfolder,
            explicit_category=explicit_category,
        )

        repo_id = f"{parts[0]}/{parts[1]}"
        repo_name = parts[1]
        repo_target_dir = repo_name.lower()

        if len(parts) == 2:
            result.entries.append(
                DownloadEntry(
                    kind="hf_repo",
                    line_number=line_no,
                    raw=line,
                    category=eff_category,
                    subfolder=current_subfolder,
                    base_dir=base_dir,
                    repo_id=repo_id,
                    target_dir=_make_target(storage, base_dir, repo_target_dir),
                    storage=storage,
                    repo_type=repo_type,
                )
            )
            continue

        subpath = "/".join(parts[2:])
        if is_probably_file(subpath):
            filename = parts[-1]
            target_name = normalize_filename(filename, repo_name=repo_name)
            url_prefix = (
                "https://huggingface.co/datasets"
                if repo_type == "dataset"
                else "https://huggingface.co"
            )
            url = f"{url_prefix}/{repo_id}/resolve/main/{subpath}"
            result.entries.append(
                DownloadEntry(
                    kind="hf_file",
                    line_number=line_no,
                    raw=line,
                    category=eff_category,
                    subfolder=current_subfolder,
                    base_dir=base_dir,
                    url=url,
                    repo_id=repo_id,
                    subpath=subpath,
                    target_dir=_make_target(storage, base_dir),
                    filename=target_name,
                    storage=storage,
                    repo_type=repo_type,
                )
            )
            continue

        result.entries.append(
            DownloadEntry(
                kind="hf_dir",
                line_number=line_no,
                raw=line,
                category=eff_category,
                subfolder=current_subfolder,
                base_dir=base_dir,
                repo_id=repo_id,
                subpath=subpath,
                target_dir=_make_target(storage, base_dir, repo_target_dir),
                storage=storage,
                repo_type=repo_type,
            )
        )

    return result


def parse_manifest_file(path: Path) -> ParsedManifest:
    """Read and parse a `t` manifest file from disk."""
    text = path.read_text(encoding="utf-8")
    return parse_manifest(text, source_path=path)
