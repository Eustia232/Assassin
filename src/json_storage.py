"""Durable JSON file writes with a last-known-good backup.

The reader keeps its progress and library next to the executable. A write
that only renames a temp file can still leave a zero-filled or truncated
file after a power loss on Windows unless the data itself reached the
disk first. Every save therefore fsyncs the temp file, replaces the target,
and refreshes a ``.bak`` copy so a damaged primary can be recovered on the
next load.
"""

import json
import os
from pathlib import Path
from typing import Any, Dict, Optional


def _fsync_directory(path: Path) -> None:
    """Best-effort durability for the directory entry; unsupported on Windows."""
    try:
        fd = os.open(path, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def _write_json_atomic(path: Path, data: Dict[str, Any]) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    _fsync_directory(path.parent)


def _backup_path(path: Path) -> Path:
    return path.with_suffix(path.suffix + ".bak")


def save_dict_with_backup(path: Path, data: Dict[str, Any]) -> None:
    """Write ``data`` durably, then refresh the ``.bak`` copy."""
    _write_json_atomic(path, data)
    _write_json_atomic(_backup_path(path), data)


def _read_dict(path: Path) -> Optional[Dict[str, Any]]:
    try:
        with path.open("r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return None
    return data if isinstance(data, dict) else None


def load_dict_with_backup(path: Path) -> Dict[str, Any]:
    """Load the primary JSON, falling back to ``.bak`` if it is unreadable."""
    primary = _read_dict(path)
    if primary is not None:
        return primary
    backup = _read_dict(_backup_path(path))
    if backup is not None:
        return backup
    return {}
