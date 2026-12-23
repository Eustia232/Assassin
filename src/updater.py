"""Self-update pipeline for the frozen Windows exe (backup-and-swap).

Release flow: tag push -> CI builds ``Assassin-vX.Y.Z-windows.zip``
(``Assassin.exe`` + ``assets/``) -> GitHub release. This module checks the
latest release via the GitHub API (public repo, no token needed), downloads
the zip, verifies it (zip integrity + optional ``checksums.txt`` sha256), and
swaps the running install:

1. extract ``Assassin.exe`` + ``assets/**`` into ``<app_dir>/update_staging/``
   (zip-slip guarded)
2. sanity-check the staged exe (exists, >= ``MIN_EXE_BYTES``)
3. rename the running exe to ``Assassin.exe.bak`` — Windows forbids deleting
   or overwriting a *running* exe but allows renaming it
4. move the staged exe into place; any failure renames ``.bak`` back
5. overlay ``assets/`` **additively** — upstream files are copied over the
   existing tree, nothing is deleted, so user-authored regex rules in
   ``assets/regex/`` survive every update

The ``.bak`` backup is left for later startups: ``restore_backup_if_missing``
self-heals a crash between steps 3 and 4 (exe gone, backup present);
``cleanup_stale_backup`` removes it once the new exe is in place. All
boundary functions converge failures into return values; nothing raises for
expected conditions. All network calls go through an injectable ``opener``
(default ``urllib.request.urlopen``) so tests never touch the network.
"""

import hashlib
import json
import shutil
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Callable, Dict, List, Optional, Tuple

from src.app_version import APP_VERSION

LATEST_RELEASE_URL = "https://api.github.com/repos/Eustia232/Assassin/releases/latest"
RELEASES_PAGE_URL = "https://github.com/Eustia232/Assassin/releases/latest"
CHECK_TIMEOUT_S = 5.0
DOWNLOAD_TIMEOUT_S = 60.0
MIN_EXE_BYTES = 10 * 1024 * 1024  # onefile build is tens of MB
MIN_ZIP_BYTES = 10 * 1024 * 1024  # compressed exe dominates the zip size
CHECKSUMS_ASSET = "checksums.txt"
DOWNLOAD_CHUNK_BYTES = 256 * 1024  # progress granularity for the streaming copy

EXE_NAME = "Assassin.exe"
ASSETS_DIRNAME = "assets"
BACKUP_NAME = "Assassin.exe.bak"
STAGING_DIRNAME = "update_staging"
ZIP_FILENAME = "Assassin-update.zip"

_USER_AGENT = f"Assassin-Reader-Updater/{APP_VERSION}"


class UpdaterError(Exception):
    """Raised by download helpers; boundary callers convert to state text."""


@dataclass(frozen=True)
class UpdateAsset:
    name: str
    url: str
    size: int


@dataclass(frozen=True)
class ReleaseInfo:
    tag_name: str
    windows_zip: Optional[UpdateAsset]
    checksums_url: Optional[str]


@dataclass(frozen=True)
class UpdateCheckResult:
    release: Optional[ReleaseInfo]
    is_update: bool
    error: Optional[str]


@dataclass(frozen=True)
class SwapResult:
    ok: bool
    error: Optional[str]


def parse_tag(tag: str) -> Optional[Tuple[int, int, int]]:
    """``v0.3.1`` / ``0.3.1`` -> (0, 3, 1); anything else -> None."""
    text = tag.strip().lstrip("vV")
    parts = text.split(".")
    if len(parts) != 3 or not all(p.isdigit() for p in parts):
        return None
    return (int(parts[0]), int(parts[1]), int(parts[2]))


def is_newer(latest_tag: str, current_version: str) -> bool:
    """True when latest_tag parses and is strictly newer than current."""
    latest = parse_tag(latest_tag)
    current = parse_tag(current_version)
    if latest is None or current is None:
        return False
    return latest > current


def select_windows_asset(
    assets: List[Dict[str, Any]]
) -> Optional[UpdateAsset]:
    """Pick the ``Assassin-v*-windows.zip`` release asset, if present."""
    for asset in assets:
        name = str(asset.get("name", ""))
        url = str(asset.get("browser_download_url", ""))
        if name.startswith("Assassin-v") and name.endswith("-windows.zip"):
            return UpdateAsset(name=name, url=url, size=int(asset.get("size", 0)))
    return None


def fetch_latest_release(
    url: str = LATEST_RELEASE_URL,
    timeout: float = CHECK_TIMEOUT_S,
    opener: Callable[..., Any] = urllib.request.urlopen,
) -> UpdateCheckResult:
    """Query the GitHub API for the latest release; errors converge."""
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": _USER_AGENT,
            "Accept": "application/vnd.github+json",
        },
    )
    try:
        with opener(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        tag_name = str(payload.get("tag_name", "") or "")
        assets = list(payload.get("assets") or [])
        windows_zip = select_windows_asset(assets)
        checksums_url = None
        for asset in assets:
            if str(asset.get("name", "")) == CHECKSUMS_ASSET:
                checksums_url = str(asset.get("browser_download_url", "")) or None
                break
        release = ReleaseInfo(
            tag_name=tag_name,
            windows_zip=windows_zip,
            checksums_url=checksums_url,
        )
        if not (tag_name and windows_zip):
            # A release without its windows zip must converge to an error:
            # surfacing it would show a dead "点击更新" tray entry and wrongly
            # consume the 6h frequency gate.
            return UpdateCheckResult(
                release=None,
                is_update=False,
                error="release payload missing tag or windows zip",
            )
        return UpdateCheckResult(release=release, is_update=False, error=None)
    except Exception as exc:  # noqa: BLE001 — converge every failure mode
        return UpdateCheckResult(release=None, is_update=False, error=_short(exc))


def check_for_update(
    current_version: str = APP_VERSION,
    url: str = LATEST_RELEASE_URL,
    timeout: float = CHECK_TIMEOUT_S,
    opener: Callable[..., Any] = urllib.request.urlopen,
) -> UpdateCheckResult:
    """fetch_latest_release + is_newer verdict against the running version."""
    result = fetch_latest_release(url=url, timeout=timeout, opener=opener)
    if result.release is not None:
        is_update = is_newer(result.release.tag_name, current_version)
        return UpdateCheckResult(
            release=result.release, is_update=is_update, error=result.error
        )
    return result


def download_file(
    url: str,
    dest: Path,
    timeout: float = DOWNLOAD_TIMEOUT_S,
    opener: Callable[..., Any] = urllib.request.urlopen,
    progress: Optional[Callable[[int, int], None]] = None,
    total_bytes: Optional[int] = None,
) -> Path:
    """Stream url -> dest via a .part file; raise UpdaterError on any failure.

    A successful download passes the size floor and opens as a real zip
    containing ``Assassin.exe``. ``progress(done, total)`` fires once per
    chunk and once after the stream ends with the actual byte count;
    ``total`` prefers the response Content-Length, falls back to
    ``total_bytes`` (the release asset's declared size), else 0 (unknown).
    """
    req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    part = dest.with_suffix(dest.suffix + ".part")
    try:
        with opener(req, timeout=timeout) as resp, open(part, "wb") as f:
            headers = getattr(resp, "headers", None)
            try:
                total = int(headers.get("Content-Length") or 0) if headers else 0
            except (TypeError, ValueError):
                total = 0
            if not total:
                total = int(total_bytes or 0)
            done = 0
            while True:
                chunk = resp.read(DOWNLOAD_CHUNK_BYTES)
                if not chunk:
                    break
                f.write(chunk)
                done += len(chunk)
                if progress is not None:
                    progress(done, total)
            if progress is not None:
                progress(done, total)  # final honest count (may differ from total)
        if part.stat().st_size < MIN_ZIP_BYTES:
            raise UpdaterError("download truncated (size below floor)")
        with zipfile.ZipFile(part) as zf:
            names = set(zf.namelist())
            if not any(n == EXE_NAME or n.endswith("/" + EXE_NAME) for n in names):
                raise UpdaterError("zip does not contain Assassin.exe")
    except UpdaterError:
        part.unlink(missing_ok=True)
        raise
    except Exception as exc:  # noqa: BLE001 — network / IO / bad zip
        part.unlink(missing_ok=True)
        raise UpdaterError(_short(exc)) from exc
    part.replace(dest)
    return dest


def download_zip(
    url: str,
    dest_dir: Path,
    timeout: float = DOWNLOAD_TIMEOUT_S,
    opener: Callable[..., Any] = urllib.request.urlopen,
    progress: Optional[Callable[[int, int], None]] = None,
    total_bytes: Optional[int] = None,
) -> Optional[Path]:
    """download_file converged: None on any failure, partial files removed."""
    try:
        return download_file(
            url,
            dest_dir / ZIP_FILENAME,
            timeout=timeout,
            opener=opener,
            progress=progress,
            total_bytes=total_bytes,
        )
    except UpdaterError:
        return None


def download_text(
    url: str,
    timeout: float = DOWNLOAD_TIMEOUT_S,
    opener: Callable[..., Any] = urllib.request.urlopen,
) -> Optional[str]:
    """Small text fetch (checksums.txt); None on any failure."""
    req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    try:
        with opener(req, timeout=timeout) as resp:
            return resp.read().decode("utf-8", errors="replace")
    except Exception:  # noqa: BLE001 — checksums are optional hardening
        return None


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_zip_sha256(zip_path: Path, checksums_text: str, asset_name: str) -> bool:
    """True when checksums_text lists a matching sha256 for asset_name.

    A missing entry or any parse ambiguity counts as a mismatch: checksums
    are hardening, a half-written file must not wave the download through.
    """
    expected = None
    for line in checksums_text.splitlines():
        parts = line.strip().split()
        if len(parts) == 2 and parts[1] == asset_name:
            expected = parts[0].lower()
            break
    if not expected or len(expected) != 64:
        return False
    return sha256_file(zip_path) == expected


def _normalized_members(zf: zipfile.ZipFile) -> Dict[str, str]:
    """Map sanitized member names -> original names.

    Tolerates one shared top-level directory inside the zip (our CI layout
    has none: entries are ``Assassin.exe`` and ``assets/...``).
    """
    names = [n for n in zf.namelist() if not n.endswith("/")]
    tops = {n.split("/")[0] for n in names}
    prefix = ""
    if len(tops) == 1:
        top = next(iter(tops))
        if top not in (EXE_NAME, ASSETS_DIRNAME):
            prefix = top + "/"
    members: Dict[str, str] = {}
    for name in names:
        key = name[len(prefix):] if prefix and name.startswith(prefix) else name
        members[key] = name
    return members


def _extract_members(zf: zipfile.ZipFile, members: Dict[str, str], staging: Path) -> Optional[str]:
    """Extract wanted members into staging; None = ok, str = error reason."""
    for key, original in members.items():
        # Backslash entries normalize into traversal targets on Windows
        # ("assets/..\\..\\x.exe" escapes staging via the Win32 path layer);
        # legitimate archives use forward slashes exclusively. Reject.
        if "\\" in key:
            return f"unsafe zip entry: {original}"
        pure = PurePosixPath(key)
        if pure.is_absolute() or ".." in pure.parts:
            return f"unsafe zip entry: {original}"
        wanted = key == EXE_NAME or key.startswith(ASSETS_DIRNAME + "/")
        if not wanted:
            continue
        target = staging / key
        target.parent.mkdir(parents=True, exist_ok=True)
        with zf.open(original) as src, open(target, "wb") as dst:
            shutil.copyfileobj(src, dst)
    return None


def _merge_assets(staged_assets: Path, app_assets: Path) -> None:
    """Copy staged assets over the live tree additively; failures tolerated.

    Never deletes: user-authored rules under assets/regex/ must survive
    every update (they are not tracked by releases).
    """
    for src in staged_assets.rglob("*"):
        if not src.is_file():
            continue
        dst = app_assets / src.relative_to(staged_assets)
        try:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
        except OSError:
            continue  # a locked/lost asset file must not fail the swap


def stage_and_swap(app_dir: Path, zip_path: Path) -> SwapResult:
    """Extract + validate the update zip, then backup-and-swap the exe.

    See the module docstring for the swap protocol. On any failure the
    original install is left byte-identical (rollback via the backup).
    Never raises: unexpected filesystem errors converge to a SwapResult so
    the update worker can surface a failure text instead of dying.
    """
    staging = app_dir / STAGING_DIRNAME
    try:
        shutil.rmtree(staging, ignore_errors=True)
        staging.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(zip_path) as zf:
            members = _normalized_members(zf)
            if EXE_NAME not in members:
                return SwapResult(False, "zip does not contain Assassin.exe")
            error = _extract_members(zf, members, staging)
            if error:
                return SwapResult(False, error)
    except zipfile.BadZipFile:
        return SwapResult(False, "update zip is not a valid zip")
    except Exception as exc:  # noqa: BLE001 — filesystem errors must converge
        return SwapResult(False, f"could not extract update: {_short(exc)}")

    staged_exe = staging / EXE_NAME
    try:
        if not staged_exe.is_file() or staged_exe.stat().st_size < MIN_EXE_BYTES:
            return SwapResult(False, "staged exe missing or implausibly small")
    except OSError as exc:
        return SwapResult(False, _short(exc))

    exe = app_dir / EXE_NAME
    backup = app_dir / BACKUP_NAME
    if not exe.exists() and backup.exists():
        try:
            backup.rename(exe)  # self-heal a previous crashed swap before swapping
        except OSError as exc:
            return SwapResult(False, f"could not restore backup: {_short(exc)}")
    if not exe.exists():
        return SwapResult(False, "no existing install to update")

    try:
        backup.unlink(missing_ok=True)  # stale backup from an earlier swap
    except OSError as exc:
        return SwapResult(False, f"could not remove stale backup: {_short(exc)}")
    try:
        exe.rename(backup)
    except OSError as exc:
        return SwapResult(False, f"could not back up current exe: {_short(exc)}")
    try:
        staged_exe.replace(exe)
    except OSError as exc:
        try:
            backup.rename(exe)  # roll back: leave the install untouched
        except OSError:
            pass
        return SwapResult(False, f"move failed, install restored: {_short(exc)}")

    staged_assets = staging / ASSETS_DIRNAME
    if staged_assets.is_dir():
        _merge_assets(staged_assets, app_dir / ASSETS_DIRNAME)

    shutil.rmtree(staging, ignore_errors=True)
    return SwapResult(True, None)


def restore_backup_if_missing(app_dir: Path) -> bool:
    """Startup self-heal: exe vanished mid-swap -> restore the backup."""
    exe = app_dir / EXE_NAME
    backup = app_dir / BACKUP_NAME
    if not exe.exists() and backup.exists():
        try:
            backup.rename(exe)
            return True
        except OSError:
            return False
    return False


def cleanup_stale_backup(app_dir: Path) -> bool:
    """Remove Assassin.exe.bak once a healthy exe sits next to it."""
    if (app_dir / EXE_NAME).exists():
        backup = app_dir / BACKUP_NAME
        if backup.exists():
            try:
                backup.unlink()
                return True
            except OSError:
                return False
    return False


def _short(exc: Exception) -> str:
    """Compact, user-presentable reason for tray/settings surfaces."""
    text = str(exc) or exc.__class__.__name__
    return text if len(text) <= 120 else text[:117] + "..."
