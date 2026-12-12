"""HDD-friendly recursive GGUF duplicate finder with persistent SQLite cache."""

from __future__ import annotations

import hashlib
import os
import sqlite3
import struct
import sys
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from .config import xdg_cache_dir

try:
    from blake3 import blake3 as _blake3_hasher

    HASH_ALGO = "blake3"
except ImportError:
    _blake3_hasher = None
    HASH_ALGO = "blake2b"


MIB = 1024 * 1024
DEFAULT_SAMPLE_MIB = 4
DEFAULT_CHUNK_MIB = 16
CACHE_SCHEME_VERSION = 1

# GGUF metadata value types.
GGUF_UINT8 = 0
GGUF_INT8 = 1
GGUF_UINT16 = 2
GGUF_INT16 = 3
GGUF_UINT32 = 4
GGUF_INT32 = 5
GGUF_FLOAT32 = 6
GGUF_BOOL = 7
GGUF_STRING = 8
GGUF_ARRAY = 9
GGUF_UINT64 = 10
GGUF_INT64 = 11
GGUF_FLOAT64 = 12

FIXED_TYPE_SIZES = {
    GGUF_UINT8: 1,
    GGUF_INT8: 1,
    GGUF_BOOL: 1,
    GGUF_UINT16: 2,
    GGUF_INT16: 2,
    GGUF_UINT32: 4,
    GGUF_INT32: 4,
    GGUF_FLOAT32: 4,
    GGUF_UINT64: 8,
    GGUF_INT64: 8,
    GGUF_FLOAT64: 8,
}


def _new_hasher():
    if _blake3_hasher is not None:
        return _blake3_hasher()
    return hashlib.blake2b(digest_size=32)


@dataclass(frozen=True)
class FileInfo:
    path: Path
    size: int
    mtime_ns: int


@dataclass(frozen=True)
class Region:
    start: int
    length: int


def default_cache_db() -> Path:
    return xdg_cache_dir() / "dedupe.sqlite3"


def eprint(*args, **kwargs):
    print(*args, file=sys.stderr, **kwargs)


def connect_cache(path: Path, sample_bytes: int) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA synchronous=NORMAL")
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS files (
            path TEXT PRIMARY KEY,
            size INTEGER NOT NULL,
            mtime_ns INTEGER NOT NULL,
            data_offset INTEGER,
            payload_size INTEGER,
            exact_sample TEXT,
            exact_full TEXT,
            payload_sample TEXT,
            payload_full TEXT
        );
        """
    )

    scheme = f"{CACHE_SCHEME_VERSION}:{HASH_ALGO}:sample={sample_bytes}:positions=first,mid,last"
    old = db.execute("SELECT value FROM meta WHERE key='scheme'").fetchone()
    if old is None or old[0] != scheme:
        if old is not None:
            eprint("Cache hash scheme changed; invalidating cached hashes.")
        db.execute("DELETE FROM files")
        db.execute(
            "INSERT INTO meta(key,value) VALUES('scheme',?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (scheme,),
        )
        db.commit()
    return db


def scan_ggufs(root: Path, *, exclude_dirs: set[str] | None = None) -> list[FileInfo]:
    excludes = {".git", "all"}
    if exclude_dirs:
        excludes.update(exclude_dirs)
    out: list[FileInfo] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in excludes)
        for name in sorted(filenames):
            if not name.lower().endswith(".gguf"):
                continue
            path = Path(dirpath) / name
            if path.is_symlink():
                continue
            try:
                st = path.stat()
            except OSError as exc:
                eprint(f"warning: cannot stat {path}: {exc}")
                continue
            if not path.is_file():
                continue
            out.append(FileInfo(path.resolve(), st.st_size, st.st_mtime_ns))
    return out


def _cache_row(db: sqlite3.Connection, fi: FileInfo):
    row = db.execute(
        "SELECT size,mtime_ns,data_offset,payload_size,"
        "exact_sample,exact_full,payload_sample,payload_full "
        "FROM files WHERE path=?",
        (str(fi.path),),
    ).fetchone()
    if row is None:
        db.execute(
            "INSERT INTO files(path,size,mtime_ns) VALUES(?,?,?)",
            (str(fi.path), fi.size, fi.mtime_ns),
        )
        return None

    old_size, old_mtime = row[0], row[1]
    if old_size != fi.size or old_mtime != fi.mtime_ns:
        db.execute(
            "UPDATE files SET size=?,mtime_ns=?,data_offset=NULL,payload_size=NULL,"
            "exact_sample=NULL,exact_full=NULL,payload_sample=NULL,payload_full=NULL "
            "WHERE path=?",
            (fi.size, fi.mtime_ns, str(fi.path)),
        )
        return None
    return row


def _cached_field(db: sqlite3.Connection, fi: FileInfo, field: str):
    allowed = {
        "data_offset",
        "payload_size",
        "exact_sample",
        "exact_full",
        "payload_sample",
        "payload_full",
    }
    if field not in allowed:
        raise ValueError(field)
    _cache_row(db, fi)
    row = db.execute(
        f"SELECT {field} FROM files WHERE path=?", (str(fi.path),)
    ).fetchone()
    return None if row is None else row[0]


def _set_cached(db: sqlite3.Connection, fi: FileInfo, **fields):
    allowed = {
        "data_offset",
        "payload_size",
        "exact_sample",
        "exact_full",
        "payload_sample",
        "payload_full",
    }
    if not fields or not set(fields).issubset(allowed):
        raise ValueError("invalid cache field")
    _cache_row(db, fi)
    assignments = ",".join(f"{k}=?" for k in fields)
    values = list(fields.values()) + [str(fi.path)]
    db.execute(f"UPDATE files SET {assignments} WHERE path=?", values)
    db.commit()


def _read_exact(f, n: int) -> bytes:
    b = f.read(n)
    if len(b) != n:
        raise EOFError("unexpected end of file")
    return b


def _u32(f) -> int:
    return struct.unpack("<I", _read_exact(f, 4))[0]


def _u64(f) -> int:
    return struct.unpack("<Q", _read_exact(f, 8))[0]


def _gguf_string(f, return_value: bool = False):
    n = _u64(f)
    if n > (1 << 40):
        raise ValueError(f"unreasonable GGUF string length: {n}")
    if return_value:
        return _read_exact(f, n).decode("utf-8", "replace")
    f.seek(n, os.SEEK_CUR)
    return None


def _read_scalar(f, typ: int):
    fmts = {
        GGUF_UINT8: "<B",
        GGUF_INT8: "<b",
        GGUF_UINT16: "<H",
        GGUF_INT16: "<h",
        GGUF_UINT32: "<I",
        GGUF_INT32: "<i",
        GGUF_FLOAT32: "<f",
        GGUF_BOOL: "<?",
        GGUF_UINT64: "<Q",
        GGUF_INT64: "<q",
        GGUF_FLOAT64: "<d",
    }
    fmt = fmts.get(typ)
    if fmt is None:
        raise ValueError(f"not a scalar GGUF type: {typ}")
    return struct.unpack(fmt, _read_exact(f, struct.calcsize(fmt)))[0]


def _skip_value(f, typ: int):
    if typ in FIXED_TYPE_SIZES:
        f.seek(FIXED_TYPE_SIZES[typ], os.SEEK_CUR)
        return
    if typ == GGUF_STRING:
        _gguf_string(f, return_value=False)
        return
    if typ == GGUF_ARRAY:
        elem_type = _u32(f)
        count = _u64(f)
        if count > (1 << 34):
            raise ValueError(f"unreasonable GGUF array length: {count}")
        if elem_type in FIXED_TYPE_SIZES:
            f.seek(FIXED_TYPE_SIZES[elem_type] * count, os.SEEK_CUR)
        else:
            for _ in range(count):
                _skip_value(f, elem_type)
        return
    raise ValueError(f"unsupported GGUF metadata type: {typ}")


def gguf_data_region(fi: FileInfo, db: sqlite3.Connection) -> Region:
    cached_off = _cached_field(db, fi, "data_offset")
    cached_size = _cached_field(db, fi, "payload_size")
    if cached_off is not None and cached_size is not None:
        return Region(int(cached_off), int(cached_size))

    with fi.path.open("rb") as f:
        magic = _read_exact(f, 4)
        if magic != b"GGUF":
            raise ValueError("not a GGUF file")

        version = _u32(f)
        if version not in (2, 3):
            raise ValueError(f"unsupported GGUF version {version}")

        tensor_count = _u64(f)
        kv_count = _u64(f)
        if tensor_count > 10_000_000 or kv_count > 10_000_000:
            raise ValueError("unreasonable GGUF header counts")

        alignment = 32
        for _ in range(kv_count):
            key = _gguf_string(f, return_value=True)
            typ = _u32(f)
            if key == "general.alignment" and typ in FIXED_TYPE_SIZES:
                value = _read_scalar(f, typ)
                if isinstance(value, int) and 1 <= value <= (1 << 20):
                    alignment = value
            else:
                _skip_value(f, typ)

        for _ in range(tensor_count):
            _gguf_string(f, return_value=False)
            n_dims = _u32(f)
            if n_dims > 64:
                raise ValueError(f"unreasonable tensor dimensions: {n_dims}")
            f.seek(8 * n_dims, os.SEEK_CUR)
            f.seek(4, os.SEEK_CUR)
            f.seek(8, os.SEEK_CUR)

        pos = f.tell()
        data_offset = ((pos + alignment - 1) // alignment) * alignment

    if data_offset > fi.size:
        raise ValueError("GGUF tensor data offset lies past EOF")
    payload_size = fi.size - data_offset
    _set_cached(db, fi, data_offset=data_offset, payload_size=payload_size)
    return Region(data_offset, payload_size)


def _advise_sequential(fd: int):
    if hasattr(os, "posix_fadvise") and hasattr(os, "POSIX_FADV_SEQUENTIAL"):
        try:
            os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_SEQUENTIAL)
        except OSError:
            pass


def _advise_dontneed(fd: int, offset: int, length: int):
    if hasattr(os, "posix_fadvise") and hasattr(os, "POSIX_FADV_DONTNEED"):
        try:
            os.posix_fadvise(fd, offset, length, os.POSIX_FADV_DONTNEED)
        except OSError:
            pass


def sample_positions(region: Region, sample_bytes: int) -> list[tuple[int, int]]:
    if region.length <= 0:
        return [(region.start, 0)]
    n = min(sample_bytes, region.length)
    starts = [
        region.start,
        region.start + max(0, (region.length - n) // 2),
        region.start + max(0, region.length - n),
    ]
    unique = sorted(set(starts))
    return [(off, min(n, region.start + region.length - off)) for off in unique]


def hash_sample(path: Path, region: Region, sample_bytes: int) -> str:
    h = _new_hasher()
    fd = os.open(path, os.O_RDONLY)
    try:
        for off, length in sample_positions(region, sample_bytes):
            h.update(struct.pack("<QQ", off - region.start, length))
            remaining = length
            pos = off
            while remaining:
                block = os.pread(fd, min(4 * MIB, remaining), pos)
                if not block:
                    raise EOFError(f"short read in {path}")
                h.update(block)
                pos += len(block)
                remaining -= len(block)
    finally:
        os.close(fd)
    return h.hexdigest()


def hash_region_full(path: Path, region: Region, chunk_bytes: int) -> str:
    h = _new_hasher()
    fd = os.open(path, os.O_RDONLY)
    try:
        _advise_sequential(fd)
        os.lseek(fd, region.start, os.SEEK_SET)
        remaining = region.length
        while remaining:
            block = os.read(fd, min(chunk_bytes, remaining))
            if not block:
                raise EOFError(f"short read in {path}")
            h.update(block)
            remaining -= len(block)
        _advise_dontneed(fd, region.start, region.length)
    finally:
        os.close(fd)
    return h.hexdigest()


def _group_by(items: Iterable[FileInfo], keyfn):
    groups = defaultdict(list)
    for item in items:
        groups[keyfn(item)].append(item)
    return [g for g in groups.values() if len(g) > 1]


def find_duplicates(
    files: list[FileInfo],
    db: sqlite3.Connection,
    *,
    kind: str,
    sample_bytes: int,
    chunk_bytes: int,
    quick_only: bool,
    quiet: bool = False,
) -> list[list[FileInfo]]:
    if kind == "exact":
        region_fn = lambda fi: Region(0, fi.size)
        sample_field = "exact_sample"
        full_field = "exact_full"
        stage1 = _group_by(files, lambda fi: fi.size)
    elif kind == "payload":
        sample_field = "payload_sample"
        full_field = "payload_full"
        valid: list[tuple[FileInfo, Region]] = []
        for fi in files:
            try:
                valid.append((fi, gguf_data_region(fi, db)))
            except Exception as exc:
                if not quiet:
                    eprint(f"warning: cannot parse GGUF layout for {fi.path}: {exc}")
        region_map = {fi.path: region for fi, region in valid}
        valid_files = [fi for fi, _ in valid]
        region_fn = lambda fi: region_map[fi.path]
        stage1 = _group_by(valid_files, lambda fi: region_fn(fi).length)
    else:
        raise ValueError(kind)

    if not stage1:
        return []

    sample_groups = []
    for group in stage1:
        buckets = defaultdict(list)
        for fi in group:
            digest = _cached_field(db, fi, sample_field)
            if digest is None:
                region = region_fn(fi)
                if not quiet:
                    eprint(
                        f"[{kind}] sampling {fi.path} "
                        f"({region.length / (1024**3):.2f} GiB region)"
                    )
                digest = hash_sample(fi.path, region, sample_bytes)
                _set_cached(db, fi, **{sample_field: digest})
            buckets[(region_fn(fi).length, digest)].append(fi)
        sample_groups.extend(g for g in buckets.values() if len(g) > 1)

    if quick_only:
        return sample_groups

    confirmed = []
    for group in sample_groups:
        buckets = defaultdict(list)
        for fi in group:
            digest = _cached_field(db, fi, full_field)
            if digest is None:
                region = region_fn(fi)
                if not quiet:
                    eprint(
                        f"[{kind}] full hash {fi.path} "
                        f"({region.length / (1024**3):.2f} GiB)"
                    )
                digest = hash_region_full(fi.path, region, chunk_bytes)
                _set_cached(db, fi, **{full_field: digest})
            buckets[digest].append(fi)
        confirmed.extend(g for g in buckets.values() if len(g) > 1)

    return confirmed


def deduplicate_exact_groups(
    groups: list[list[FileInfo]],
    *,
    action: str,
    apply: bool = False,
) -> list[tuple[str, Path, Path, int]]:
    """Apply `symlink` or `delete` remediation on confirmed exact duplicate groups.

    Always preserves the canonical (lexicographically first) file in each group.
    Returns a list of `(action_name, target_path, canonical_path, freed_bytes)`.
    """
    if action not in {"symlink", "delete"}:
        raise ValueError(f"Unsupported dedupe action: {action}")

    operations: list[tuple[str, Path, Path, int]] = []
    for group in groups:
        ordered = sorted(group, key=lambda x: str(x.path))
        canonical = ordered[0]
        for dup in ordered[1:]:
            operations.append((action, dup.path, canonical.path, dup.size))
            if apply:
                if action == "delete":
                    dup.path.unlink()
                elif action == "symlink":
                    dup.path.unlink()
                    dup.path.symlink_to(canonical.path)
    return operations
