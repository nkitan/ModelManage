#!/usr/bin/env python3
"""
gguf-dedupe.py

HDD-friendly recursive GGUF duplicate finder.

Stages:
  1. Group by size (zero data I/O)
  2. Hash 3 small samples, in ascending offset order
  3. Fully BLAKE3-hash only sample-matching candidates

Modes:
  exact   - byte-for-byte duplicate GGUF files
  payload - same GGUF tensor-data payload, ignoring GGUF metadata/header
  both    - run both checks

Requires:
  pip install blake3

The persistent SQLite cache makes later runs nearly free for unchanged files.
"""

from __future__ import annotations

import argparse
import os
import sqlite3
import struct
import sys
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

try:
    from blake3 import blake3
except ImportError:
    print("error: Python package 'blake3' is required: pip install blake3", file=sys.stderr)
    raise SystemExit(2)


MIB = 1024 * 1024
DEFAULT_SAMPLE_MIB = 4
DEFAULT_CHUNK_MIB = 16
CACHE_SCHEME_VERSION = 1

# GGUF metadata value types.
GGUF_UINT8   = 0
GGUF_INT8    = 1
GGUF_UINT16  = 2
GGUF_INT16   = 3
GGUF_UINT32  = 4
GGUF_INT32   = 5
GGUF_FLOAT32 = 6
GGUF_BOOL    = 7
GGUF_STRING  = 8
GGUF_ARRAY   = 9
GGUF_UINT64  = 10
GGUF_INT64   = 11
GGUF_FLOAT64 = 12

FIXED_TYPE_SIZES = {
    GGUF_UINT8: 1, GGUF_INT8: 1, GGUF_BOOL: 1,
    GGUF_UINT16: 2, GGUF_INT16: 2,
    GGUF_UINT32: 4, GGUF_INT32: 4, GGUF_FLOAT32: 4,
    GGUF_UINT64: 8, GGUF_INT64: 8, GGUF_FLOAT64: 8,
}


@dataclass(frozen=True)
class FileInfo:
    path: Path
    size: int
    mtime_ns: int


@dataclass(frozen=True)
class Region:
    start: int
    length: int


def eprint(*args, **kwargs):
    print(*args, file=sys.stderr, **kwargs)


def xdg_cache_db() -> Path:
    root = os.environ.get("XDG_CACHE_HOME")
    if not root:
        root = str(Path.home() / ".cache")
    return Path(root) / "gguf-dedupe" / "index.sqlite3"


def connect_cache(path: Path, sample_bytes: int) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA synchronous=NORMAL")
    db.executescript("""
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
    """)

    scheme = f"{CACHE_SCHEME_VERSION}:blake3:sample={sample_bytes}:positions=first,mid,last"
    old = db.execute("SELECT value FROM meta WHERE key='scheme'").fetchone()
    if old is None or old[0] != scheme:
        eprint("Cache hash scheme changed; invalidating cached hashes.")
        db.execute("DELETE FROM files")
        db.execute(
            "INSERT INTO meta(key,value) VALUES('scheme',?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (scheme,),
        )
        db.commit()
    return db


def scan_ggufs(root: Path) -> list[FileInfo]:
    out: list[FileInfo] = []
    for dirpath, _, filenames in os.walk(root):
        for name in filenames:
            if not name.lower().endswith(".gguf"):
                continue
            path = Path(dirpath) / name
            try:
                st = path.stat()
            except OSError as exc:
                eprint(f"warning: cannot stat {path}: {exc}")
                continue
            if not path.is_file():
                continue
            out.append(FileInfo(path.resolve(), st.st_size, st.st_mtime_ns))
    return out


def cache_row(db: sqlite3.Connection, fi: FileInfo):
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


def cached_field(db: sqlite3.Connection, fi: FileInfo, field: str):
    allowed = {
        "data_offset", "payload_size",
        "exact_sample", "exact_full",
        "payload_sample", "payload_full",
    }
    if field not in allowed:
        raise ValueError(field)
    cache_row(db, fi)
    row = db.execute(f"SELECT {field} FROM files WHERE path=?", (str(fi.path),)).fetchone()
    return None if row is None else row[0]


def set_cached(db: sqlite3.Connection, fi: FileInfo, **fields):
    allowed = {
        "data_offset", "payload_size",
        "exact_sample", "exact_full",
        "payload_sample", "payload_full",
    }
    if not fields or not set(fields).issubset(allowed):
        raise ValueError("invalid cache field")
    cache_row(db, fi)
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
        GGUF_UINT8: "<B", GGUF_INT8: "<b",
        GGUF_UINT16: "<H", GGUF_INT16: "<h",
        GGUF_UINT32: "<I", GGUF_INT32: "<i",
        GGUF_FLOAT32: "<f", GGUF_BOOL: "<?",
        GGUF_UINT64: "<Q", GGUF_INT64: "<q",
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
    cached_off = cached_field(db, fi, "data_offset")
    cached_size = cached_field(db, fi, "payload_size")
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

        # gguf_tensor_info_t
        for _ in range(tensor_count):
            _gguf_string(f, return_value=False)  # tensor name
            n_dims = _u32(f)
            if n_dims > 64:
                raise ValueError(f"unreasonable tensor dimensions: {n_dims}")
            f.seek(8 * n_dims, os.SEEK_CUR)  # dimensions[]
            f.seek(4, os.SEEK_CUR)           # ggml_type
            f.seek(8, os.SEEK_CUR)           # offset within tensor data

        pos = f.tell()
        data_offset = ((pos + alignment - 1) // alignment) * alignment

    if data_offset > fi.size:
        raise ValueError("GGUF tensor data offset lies past EOF")
    payload_size = fi.size - data_offset
    set_cached(db, fi, data_offset=data_offset, payload_size=payload_size)
    return Region(data_offset, payload_size)


def advise_sequential(fd: int):
    if hasattr(os, "posix_fadvise") and hasattr(os, "POSIX_FADV_SEQUENTIAL"):
        try:
            os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_SEQUENTIAL)
        except OSError:
            pass


def advise_dontneed(fd: int, offset: int, length: int):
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

    # Deduplicate overlapping sample locations and read in ascending order
    # to minimize head movement on rotating disks.
    unique = sorted(set(starts))
    return [(off, min(n, region.start + region.length - off)) for off in unique]


def hash_sample(path: Path, region: Region, sample_bytes: int) -> str:
    h = blake3()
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
    h = blake3()
    fd = os.open(path, os.O_RDONLY)
    try:
        advise_sequential(fd)
        os.lseek(fd, region.start, os.SEEK_SET)
        remaining = region.length
        while remaining:
            block = os.read(fd, min(chunk_bytes, remaining))
            if not block:
                raise EOFError(f"short read in {path}")
            h.update(block)
            remaining -= len(block)
        advise_dontneed(fd, region.start, region.length)
    finally:
        os.close(fd)
    return h.hexdigest()


def group_by(items: Iterable[FileInfo], keyfn):
    groups = defaultdict(list)
    for item in items:
        groups[keyfn(item)].append(item)
    return [g for g in groups.values() if len(g) > 1]


def exact_region(fi: FileInfo) -> Region:
    return Region(0, fi.size)


def find_duplicates(
    files: list[FileInfo],
    db: sqlite3.Connection,
    *,
    kind: str,
    sample_bytes: int,
    chunk_bytes: int,
    quick_only: bool,
) -> list[list[FileInfo]]:
    if kind == "exact":
        region_fn = lambda fi: exact_region(fi)
        sample_field = "exact_sample"
        full_field = "exact_full"

        # Exact duplicates must have the same whole-file size.
        stage1 = group_by(files, lambda fi: fi.size)

    elif kind == "payload":
        sample_field = "payload_sample"
        full_field = "payload_full"

        valid: list[tuple[FileInfo, Region]] = []
        for fi in files:
            try:
                valid.append((fi, gguf_data_region(fi, db)))
            except Exception as exc:
                eprint(f"warning: cannot parse GGUF layout for {fi.path}: {exc}")

        region_map = {fi.path: region for fi, region in valid}
        valid_files = [fi for fi, _ in valid]
        region_fn = lambda fi: region_map[fi.path]

        # Same payload requires the same tensor-data byte length.
        stage1 = group_by(valid_files, lambda fi: region_fn(fi).length)

    else:
        raise ValueError(kind)

    if not stage1:
        return []

    sample_groups = []
    for group in stage1:
        buckets = defaultdict(list)
        for fi in group:
            digest = cached_field(db, fi, sample_field)
            if digest is None:
                region = region_fn(fi)
                eprint(
                    f"[{kind}] sampling {fi.path} "
                    f"({region.length / (1024**3):.2f} GiB region)"
                )
                digest = hash_sample(fi.path, region, sample_bytes)
                set_cached(db, fi, **{sample_field: digest})
            buckets[(region_fn(fi).length, digest)].append(fi)
        sample_groups.extend(g for g in buckets.values() if len(g) > 1)

    if quick_only:
        return sample_groups

    confirmed = []
    for group in sample_groups:
        buckets = defaultdict(list)
        for fi in group:
            digest = cached_field(db, fi, full_field)
            if digest is None:
                region = region_fn(fi)
                eprint(
                    f"[{kind}] full hash {fi.path} "
                    f"({region.length / (1024**3):.2f} GiB)"
                )
                digest = hash_region_full(fi.path, region, chunk_bytes)
                set_cached(db, fi, **{full_field: digest})
            buckets[digest].append(fi)
        confirmed.extend(g for g in buckets.values() if len(g) > 1)

    return confirmed


def print_groups(title: str, groups: list[list[FileInfo]], payload: bool = False):
    print(f"\n=== {title} ===")
    if not groups:
        print("None found.")
        return

    for i, group in enumerate(groups, 1):
        if payload:
            print(f"\nGroup {i}: {len(group)} files with identical GGUF tensor payload")
        else:
            print(f"\nGroup {i}: {len(group)} byte-identical files")
        for fi in sorted(group, key=lambda x: str(x.path)):
            print(f"  {fi.path}")


def main() -> int:
    p = argparse.ArgumentParser(
        description="HDD-friendly recursive duplicate finder for GGUF model files."
    )
    p.add_argument("root", type=Path, help="root directory to scan recursively")
    p.add_argument(
        "--mode", choices=("exact", "payload", "both"), default="both",
        help="exact bytes, GGUF tensor payload, or both (default: both)",
    )
    p.add_argument(
        "--sample-mib", type=int, default=DEFAULT_SAMPLE_MIB,
        help="MiB per first/middle/last sample (default: 4)",
    )
    p.add_argument(
        "--chunk-mib", type=int, default=DEFAULT_CHUNK_MIB,
        help="sequential full-hash read chunk in MiB (default: 16)",
    )
    p.add_argument(
        "--cache", type=Path, default=xdg_cache_db(),
        help="SQLite cache path (default: XDG cache directory)",
    )
    p.add_argument(
        "--quick-only", action="store_true",
        help="stop after sampled fingerprints; reports candidates, not proven duplicates",
    )
    args = p.parse_args()

    root = args.root.expanduser().resolve()
    if not root.is_dir():
        p.error(f"not a directory: {root}")
    if args.sample_mib <= 0 or args.chunk_mib <= 0:
        p.error("--sample-mib and --chunk-mib must be > 0")

    sample_bytes = args.sample_mib * MIB
    chunk_bytes = args.chunk_mib * MIB

    files = scan_ggufs(root)
    eprint(f"Found {len(files)} GGUF files under {root}")
    if len(files) < 2:
        print("Not enough GGUF files to compare.")
        return 0

    db = connect_cache(args.cache.expanduser(), sample_bytes)
    try:
        exact = []
        payload = []

        if args.mode in ("exact", "both"):
            exact = find_duplicates(
                files, db,
                kind="exact",
                sample_bytes=sample_bytes,
                chunk_bytes=chunk_bytes,
                quick_only=args.quick_only,
            )
            print_groups(
                "Probable exact duplicates (sample match)"
                if args.quick_only else "Confirmed exact duplicates",
                exact,
            )

        if args.mode in ("payload", "both"):
            payload = find_duplicates(
                files, db,
                kind="payload",
                sample_bytes=sample_bytes,
                chunk_bytes=chunk_bytes,
                quick_only=args.quick_only,
            )

            # Remove groups that are only exact duplicates from the payload report
            # when running both, so the second section highlights metadata-different cases.
            if args.mode == "both" and not args.quick_only and exact:
                exact_sets = {frozenset(str(x.path) for x in g) for g in exact}
                payload = [
                    g for g in payload
                    if frozenset(str(x.path) for x in g) not in exact_sets
                ]

            print_groups(
                "Probable identical tensor payloads (sample match)"
                if args.quick_only else
                "Identical tensor payloads (may differ in GGUF metadata/header)",
                payload,
                payload=True,
            )

    finally:
        db.close()

    if args.quick_only:
        print(
            "\nNOTE: --quick-only uses sampled fingerprints and is not proof of "
            "full-file equality. Re-run without it to confirm."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
