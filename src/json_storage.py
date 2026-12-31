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
from typing import Any, Dict, Optional, Tuple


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


def save_dict_respecting_load(
    path: Path, data: Dict[str, Any], load_status: str
) -> str:
    """Write safely based on how the original file was loaded.

    Returns the new load status. A transient I/O failure never overwrites a
    file we could not read; its session data goes to a ``.recovery`` sidecar
    instead. A corrupt primary is kept as ``.corrupt`` before being replaced.
    """
    recovery = path.with_suffix(path.suffix + ".recovery")
    if load_status in ("io_error", "recovered_io"):
        save_dict_with_backup(recovery, data)
        return load_status
    if load_status in ("corrupt", "recovered"):
        if not quarantine_unreadable(path):
            save_dict_with_backup(recovery, data)
            return "io_error"
    save_dict_with_backup(path, data)
    return "ok"


def _read_dict(path: Path) -> Tuple[Optional[Dict[str, Any]], str]:
    try:
        with path.open("r", encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return None, "missing"
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None, "invalid"
    except OSError:
        return None, "io_error"
    if not isinstance(data, dict):
        return None, "invalid"
    return data, "ok"


def load_dict_with_backup_status(path: Path) -> Tuple[Dict[str, Any], str]:
    """Load JSON and report whether writing it back is safe.

    Status values:

    - ``ok``: primary loaded.
    - ``missing``: both files absent (a genuinely new data file).
    - ``recovered``: primary was invalid/missing; ``.bak`` supplied the data.
    - ``corrupt``: primary invalid and no usable backup.
    - ``io_error`` / ``recovered_io``: primary could not be read because of
      an I/O error (possibly transient, e.g. another process holding the
      file). Callers must not overwrite the primary in this state.
    """
    primary, status = _read_dict(path)
    if primary is not None:
        return primary, "ok"
    backup, _backup_status = _read_dict(_backup_path(path))
    if backup is not None:
        return backup, "recovered_io" if status == "io_error" else "recovered"
    if status == "io_error":
        return {}, "io_error"
    if status == "missing":
        return {}, "missing"
    return {}, "corrupt"


def load_dict_with_backup(path: Path) -> Dict[str, Any]:
    """Load the primary JSON, falling back to ``.bak`` if it is unreadable."""
    return load_dict_with_backup_status(path)[0]


def quarantine_unreadable(path: Path) -> bool:
    """Move a corrupt primary aside so the next write cannot destroy it."""
    if not path.exists():
        return True
    target = path.with_suffix(path.suffix + ".corrupt")
    counter = 1
    while target.exists():
        target = path.with_suffix(f"{path.suffix}.corrupt{counter}")
        counter += 1
    try:
        os.replace(path, target)
    except OSError:
        return False
    return True
