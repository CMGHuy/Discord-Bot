"""Append-only boot markers in the existing scan telemetry JSONL stream.

Markers are operational telemetry, not bot state: failures are swallowed so
an unwritable telemetry volume can never prevent either process from starting.
"""
from __future__ import annotations

import json
import logging
import os
import subprocess
from datetime import datetime, timezone

from swingbot import config
from swingbot.core.infra.telemetry_archive import archive_signature, cached_telemetry_rows

log = logging.getLogger(__name__)


def _path() -> str:
    return os.path.join(config.DATA_DIR, "scan_telemetry.jsonl")


def _versions() -> dict[str, str | None]:
    try:
        with open(os.path.join(config._PROJECT_ROOT, "VERSION.json"), encoding="utf-8") as handle:
            data = json.load(handle)
        return {"ui": str(data.get("ui")) if data.get("ui") else None,
                "bot": str(data.get("bot")) if data.get("bot") else None}
    except Exception:
        return {"ui": None, "bot": None}


def _sha() -> str | None:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"], cwd=config._PROJECT_ROOT,
            stderr=subprocess.DEVNULL, text=True,
        ).strip() or None
    except Exception:
        return os.environ.get("SWINGBOT_SHA") or None


def _append(marker: dict) -> None:
    with open(_path(), "a", encoding="utf-8") as handle:
        handle.write(json.dumps(marker, separators=(",", ":")) + "\n")


def record_boot(component: str) -> None:
    """Record one boot and degrade silently if telemetry cannot be written."""
    try:
        if component not in {"bot", "admin"}:
            raise ValueError(f"unknown component {component!r}")
        _append({
            "type": "deploy", "component": component, **_versions(), "sha": _sha(),
            "at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        })
    except Exception:
        log.debug("could not record deploy marker", exc_info=True)


#: read_markers() result per (data_dir, archive_signature): /versions asks on
#: every request. A changed live file (every scan appends) rebuilds it from
#: cached_telemetry_rows, which keeps the parsed archives and re-reads only
#: the live file and a rotation leftover.
_MARKER_CACHE: dict = {"key": None, "markers": []}


def read_markers() -> list[dict]:
    """Deploy rows across the monthly archives and the live file, oldest first.

    Malformed and unrelated rows are skipped; any read failure gives []."""
    try:
        data_dir = os.path.dirname(_path())
        key = (data_dir, archive_signature(data_dir))
        if _MARKER_CACHE["key"] != key:
            rows = cached_telemetry_rows(data_dir)
            _MARKER_CACHE.update(key=key, markers=[row for row in rows if row.get("type") == "deploy"])
        return list(_MARKER_CACHE["markers"])
    except Exception:
        return []
