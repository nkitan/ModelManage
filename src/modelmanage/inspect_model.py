"""Zero-dependency model inspection for GGUF, safetensors, and model directories."""

from __future__ import annotations

import json
import math
import os
import struct
from dataclasses import dataclass, field
from pathlib import Path

from .fs import path_exists, path_is_dir, path_is_file, path_is_symlink, path_resolve
from typing import Any

from .cleanup import WEIGHT_EXTENSIONS
from .dedupe import (
    FIXED_TYPE_SIZES,
    GGUF_ARRAY,
    GGUF_STRING,
    _gguf_string,
    _read_exact,
    _read_scalar,
    _skip_value,
    _u32,
    _u64,
)
from .inventory import detect_quant_tag

MAX_SAFETENSORS_HEADER_BYTES = 100 * 1024 * 1024  # 100 MiB safety cap
MAX_CONFIG_JSON_BYTES = 10 * 1024 * 1024          # 10 MiB safety cap
MAX_STRING_VALUE_BYTES = 64 * 1024                # Skip giant embedded blobs

# Standard llama.cpp GGUF general.file_type enum values.
GGUF_FILE_TYPES: dict[int, str] = {
    0: "ALL_F32",
    1: "MOSTLY_F16",
    2: "MOSTLY_Q4_0",
    3: "MOSTLY_Q4_1",
    7: "MOSTLY_Q8_0",
    8: "MOSTLY_Q5_0",
    9: "MOSTLY_Q5_1",
    10: "MOSTLY_Q2_K",
    11: "MOSTLY_Q3_K_S",
    12: "MOSTLY_Q3_K_M",
    13: "MOSTLY_Q3_K_L",
    14: "MOSTLY_Q4_K_S",
    15: "MOSTLY_Q4_K_M",
    16: "MOSTLY_Q5_K_S",
    17: "MOSTLY_Q5_K_M",
    18: "MOSTLY_Q6_K",
    19: "MOSTLY_IQ2_XXS",
    20: "MOSTLY_IQ2_XS",
    21: "MOSTLY_Q2_K_S",
    22: "MOSTLY_IQ3_XS",
    23: "MOSTLY_IQ3_XXS",
    24: "MOSTLY_IQ1_S",
    25: "MOSTLY_IQ4_NL",
    26: "MOSTLY_IQ3_S",
    27: "MOSTLY_IQ3_M",
    28: "MOSTLY_IQ2_S",
    29: "MOSTLY_IQ2_M",
    30: "MOSTLY_IQ4_XS",
    31: "MOSTLY_IQ1_M",
    32: "MOSTLY_BF16",
    36: "MOSTLY_TQ1_0",
    37: "MOSTLY_TQ2_0",
    38: "MOSTLY_MXFP4_MOE",
}


@dataclass(frozen=True)
class ModelInspection:
    """Unified inspection result for a model file or directory."""

    kind: str  # "gguf" | "safetensors" | "directory" | "file"
    path: Path
    size_bytes: int
    mtime: float
    summary: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)
    files: tuple[tuple[str, int], ...] = ()


def _inspect_gguf(path: Path, size_bytes: int, mtime: float) -> ModelInspection:
    kv: dict[str, Any] = {}
    array_lengths: dict[str, int] = {}

    with path.open("rb") as f:
        magic = _read_exact(f, 4)
        if magic != b"GGUF":
            raise ValueError(f"Not a valid GGUF file (bad magic): {path}")

        version = _u32(f)
        if version not in (2, 3):
            raise ValueError(f"Unsupported GGUF version {version} in {path}")

        tensor_count = _u64(f)
        kv_count = _u64(f)
        if tensor_count > 10_000_000 or kv_count > 10_000_000:
            raise ValueError(f"Unreasonable GGUF header counts in {path}")

        for _ in range(kv_count):
            key = _gguf_string(f, return_value=True)
            typ = _u32(f)
            if typ in FIXED_TYPE_SIZES:
                kv[key] = _read_scalar(f, typ)
            elif typ == GGUF_STRING:
                str_len = _u64(f)
                if str_len > (1 << 40):
                    raise ValueError(f"Unreasonable GGUF string length: {str_len}")
                if str_len <= MAX_STRING_VALUE_BYTES:
                    kv[key] = _read_exact(f, str_len).decode("utf-8", "replace")
                else:
                    f.seek(str_len, os.SEEK_CUR)
                    kv[key] = f"<{str_len} bytes>"
            elif typ == GGUF_ARRAY:
                elem_type = _u32(f)
                count = _u64(f)
                if count > (1 << 34):
                    raise ValueError(f"Unreasonable GGUF array length: {count}")
                array_lengths[key] = count
                if elem_type in FIXED_TYPE_SIZES:
                    f.seek(FIXED_TYPE_SIZES[elem_type] * count, os.SEEK_CUR)
                else:
                    for _ in range(count):
                        _skip_value(f, elem_type)
            else:
                raise ValueError(f"Unsupported GGUF metadata type {typ} in {path}")

    arch = str(kv.get("general.architecture") or "")
    file_type_id = kv.get("general.file_type")
    if isinstance(file_type_id, int):
        file_type_name = GGUF_FILE_TYPES.get(file_type_id, f"type_{file_type_id}")
    else:
        file_type_name = detect_quant_tag(path.name)

    summary: dict[str, Any] = {
        "gguf_version": version,
        "tensors": tensor_count,
        "kv_pairs": kv_count,
        "architecture": arch or "-",
        "name": kv.get("general.name") or path.stem,
        "file_type": file_type_name,
    }
    if "general.size_label" in kv:
        summary["size_label"] = kv["general.size_label"]

    if arch:
        for field_key, label in (
            (f"{arch}.context_length", "context_length"),
            (f"{arch}.embedding_length", "embedding_length"),
            (f"{arch}.block_count", "layers"),
            (f"{arch}.attention.head_count", "attention_heads"),
            (f"{arch}.attention.head_count_kv", "kv_heads"),
            (f"{arch}.expert_count", "experts"),
            (f"{arch}.expert_used_count", "active_experts"),
        ):
            if field_key in kv:
                summary[label] = kv[field_key]

    if "tokenizer.ggml.tokens" in array_lengths:
        summary["vocab_size"] = array_lengths["tokenizer.ggml.tokens"]
    if "tokenizer.ggml.model" in kv:
        summary["tokenizer"] = kv["tokenizer.ggml.model"]

    return ModelInspection(
        kind="gguf",
        path=path,
        size_bytes=size_bytes,
        mtime=mtime,
        summary=summary,
        metadata=kv,
    )


def _inspect_safetensors(path: Path, size_bytes: int, mtime: float) -> ModelInspection:
    with path.open("rb") as f:
        raw_len = f.read(8)
        if len(raw_len) != 8:
            raise ValueError(f"Truncated safetensors file: {path}")
        header_len = struct.unpack("<Q", raw_len)[0]
        if header_len == 0 or header_len > MAX_SAFETENSORS_HEADER_BYTES or header_len > size_bytes:
            raise ValueError(f"Invalid safetensors header length ({header_len}) in {path}")
        raw_header = f.read(header_len)
        if len(raw_header) != header_len:
            raise ValueError(f"Truncated safetensors header in {path}")

    try:
        header = json.loads(raw_header.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Invalid safetensors JSON header in {path}: {exc}") from exc

    if not isinstance(header, dict):
        raise ValueError(f"Unexpected safetensors header structure in {path}")

    raw_meta = header.get("__metadata__")
    metadata: dict[str, Any] = dict(raw_meta) if isinstance(raw_meta, dict) else {}

    tensor_count = 0
    total_params = 0
    dtype_counts: dict[str, int] = {}

    for key, val in header.items():
        if key == "__metadata__" or not isinstance(val, dict):
            continue
        tensor_count += 1
        dtype = str(val.get("dtype") or "unknown")
        dtype_counts[dtype] = dtype_counts.get(dtype, 0) + 1
        shape = val.get("shape")
        if isinstance(shape, list) and all(isinstance(d, int) and d >= 0 for d in shape):
            total_params += math.prod(shape) if shape else 1

    summary: dict[str, Any] = {
        "tensors": tensor_count,
        "parameters": total_params,
        "dtypes": ", ".join(f"{k} ({v})" for k, v in sorted(dtype_counts.items())) or "-",
        "header_bytes": header_len,
    }

    return ModelInspection(
        kind="safetensors",
        path=path,
        size_bytes=size_bytes,
        mtime=mtime,
        summary=summary,
        metadata=metadata,
    )


def _inspect_directory(path: Path, mtime: float) -> ModelInspection:
    total_bytes = 0
    weight_files: list[tuple[str, int]] = []
    total_files = 0
    gguf_count = 0
    safetensors_count = 0

    from .fs import walk_sorted

    for current, _dirnames, filenames in walk_sorted(path, prune_dir_names={".git", "__pycache__"}):
        for fname in filenames:
            fp = current / fname
            try:
                if os.path.islink(fp):
                    continue
                sz = os.lstat(fp).st_size
            except OSError:
                continue
            total_bytes += sz
            total_files += 1
            lower = fname.lower()
            if lower.endswith(".gguf"):
                gguf_count += 1
            elif lower.endswith(".safetensors"):
                safetensors_count += 1
            if any(lower.endswith(ext) for ext in WEIGHT_EXTENSIONS):
                weight_files.append((str(fp.relative_to(path)), sz))

    weight_files.sort(key=lambda pair: pair[1], reverse=True)

    summary: dict[str, Any] = {
        "total_files": total_files,
        "weight_files": len(weight_files),
        "gguf_files": gguf_count,
        "safetensors_files": safetensors_count,
    }
    metadata: dict[str, Any] = {}

    config_json = path / "config.json"
    if path_is_file(config_json):
        try:
            if config_json.stat().st_size <= MAX_CONFIG_JSON_BYTES:
                cfg = json.loads(config_json.read_text(encoding="utf-8"))
                if isinstance(cfg, dict):
                    metadata = cfg
                    for key, label in (
                        ("model_type", "model_type"),
                        ("architectures", "architectures"),
                        ("hidden_size", "hidden_size"),
                        ("num_hidden_layers", "layers"),
                        ("num_attention_heads", "attention_heads"),
                        ("num_key_value_heads", "kv_heads"),
                        ("max_position_embeddings", "context_length"),
                        ("vocab_size", "vocab_size"),
                        ("torch_dtype", "dtype"),
                    ):
                        if key in cfg:
                            val = cfg[key]
                            if isinstance(val, list):
                                val = ", ".join(str(x) for x in val)
                            summary[label] = val
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            pass

    return ModelInspection(
        kind="directory",
        path=path,
        size_bytes=total_bytes,
        mtime=mtime,
        summary=summary,
        metadata=metadata,
        files=tuple(weight_files),
    )


def inspect_path(path: Path) -> ModelInspection:
    """Inspect a GGUF file, safetensors file, generic weight file, or model directory."""
    resolved = path_resolve(path.expanduser())
    if not path_exists(resolved):
        raise FileNotFoundError(f"Path not found: {resolved}")

    st = resolved.stat()
    if path_is_dir(resolved):
        return _inspect_directory(resolved, st.st_mtime)

    lower = resolved.name.lower()
    if lower.endswith(".gguf"):
        return _inspect_gguf(resolved, st.st_size, st.st_mtime)
    if lower.endswith(".safetensors"):
        return _inspect_safetensors(resolved, st.st_size, st.st_mtime)

    return ModelInspection(
        kind="file",
        path=resolved,
        size_bytes=st.st_size,
        mtime=st.st_mtime,
        summary={
            "extension": resolved.suffix.lower() or "-",
            "quant": detect_quant_tag(resolved.name),
        },
    )
