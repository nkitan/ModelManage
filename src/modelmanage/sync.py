"""Publish local ModelManage inventory to a Podlab lists endpoint."""

from __future__ import annotations

import json
import os
import re
import socket
import urllib.error
import urllib.request
from pathlib import Path

from .config import WorkspaceConfig
from .inventory import scan_models

_PARAM_RE = re.compile(r"(?i)(?<![a-z0-9])(\d+(?:\.\d+)?)\s*[bB](?![a-z0-9])")
_SPECIAL_TOKENS = ("UNCENSORED", "HERETIC", "ABLITERATED", "INSTRUCT", "BASE")


def system_tag(config: WorkspaceConfig) -> str:
    raw = os.environ.get("MODELMANAGE_SYSTEM_TAG") or (config.system_tag or "")
    tag = raw.strip()
    return tag or socket.gethostname()


def sync_endpoint(config: WorkspaceConfig) -> str | None:
    raw = os.environ.get("MODELMANAGE_SYNC_ENDPOINT") or (config.sync_endpoint or "")
    return raw.strip() or None


def _special_type(name: str) -> str | None:
    upper = name.upper()
    for token in _SPECIAL_TOKENS:
        if token in upper:
            return token
    return None


def _parameter_count(name: str) -> str | None:
    match = _PARAM_RE.search(name)
    return f"{match.group(1)}B" if match else None


def _collect_models(config: WorkspaceConfig) -> list[dict[str, object]]:
    items: list[dict[str, object]] = []
    for entry in scan_models(config):
        name = Path(entry.rel_path).stem
        fmt = entry.ext.lstrip(".").upper() or None
        quant = None if entry.quant == "-" else entry.quant
        family = re.split(r"[-_.\s]", name, maxsplit=1)[0].lower() or None
        items.append(
            {
                "name": name,
                "variant": quant,
                "path": str(entry.path),
                "format": fmt,
                "quantization": quant,
                "specialType": _special_type(name),
                "sizeBytes": entry.size_bytes,
                "parameterCount": _parameter_count(name),
                "modelFamily": family,
            }
        )
    return items


def publish_models(config: WorkspaceConfig, *, quiet: bool = False) -> int:
    endpoint = sync_endpoint(config)
    if not endpoint:
        if not quiet:
            print("Error: sync_endpoint is not configured (set endpoint under [model_manage] in mm.conf or MODELMANAGE_SYNC_ENDPOINT).")
        return 1

    payload = {
        "systemTag": system_tag(config),
        "models": _collect_models(config),
    }
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        endpoint,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:300]
        if not quiet:
            print(f"Error: sync failed with HTTP {exc.code}: {detail}")
        return 1
    except (urllib.error.URLError, OSError) as exc:
        if not quiet:
            print(f"Error: sync failed: {exc}")
        return 1

    if not quiet:
        print(f"Synced {len(payload['models'])} models to {endpoint}: {raw}")
    return 0
