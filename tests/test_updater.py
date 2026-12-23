"""Self-update pipeline tests: pure logic, no real network, no real install.

Every network-touching function takes an injectable `opener`, so tests serve
canned payloads. Swap tests run against a fake app_dir in tmp_path laid out
like the shipped portable install (Assassin.exe + assets/ + user data files).
"""

import io
import json
import os
import urllib.error
import zipfile
from pathlib import Path

import pytest

from src import updater


# Incompressible filler: zeros would deflate below the download size floor.
EXE_BYTES = b"MZ" + os.urandom(updater.MIN_EXE_BYTES + 1024)


def _make_zip(path: Path, exe_bytes: bytes = EXE_BYTES, assets=None, extra=None):
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("Assassin.exe", exe_bytes)
        for name, data in (assets or {}).items():
            zf.writestr(name, data)
        for name, data in (extra or {}).items():
            zf.writestr(name, data)


def _release_json(tag="v0.4.0", with_checksums=False):
    assets = [
        {
            "name": f"Assassin-{tag}-windows.zip",
            "browser_download_url": f"https://example.invalid/{tag}-win.zip",
            "size": 55_000_000,
        },
        {
            "name": f"Assassin-{tag}-linux.tar.gz",
            "browser_download_url": f"https://example.invalid/{tag}.tgz",
            "size": 60_000_000,
        },
    ]
    if with_checksums:
        assets.append(
            {
                "name": "checksums.txt",
                "browser_download_url": "https://example.invalid/checksums.txt",
                "size": 200,
            }
        )
    return json.dumps({"tag_name": tag, "assets": assets}).encode("utf-8")


class FakeOpener:
    """Stands in for urllib.request.urlopen; serves canned payloads or raises."""

    def __init__(self, payload: bytes = b"", error: Exception = None):
        self.payload = payload
        self.error = error
        self.requests = []

    def __call__(self, req, timeout=None):
        self.requests.append((req, timeout))
        if self.error is not None:
            raise self.error
        return io.BytesIO(self.payload)


# ---- tag parsing / comparison ----


def test_parse_tag_prefixed_and_plain():
    assert updater.parse_tag("v0.3.1") == (0, 3, 1)
    assert updater.parse_tag("0.4.0") == (0, 4, 0)


@pytest.mark.parametrize(
    "tag", ["v0.3.1-beta", "v1.2", "release", "", "v", "v0.3.1.1"]
)
def test_parse_tag_rejects_malformed(tag):
    assert updater.parse_tag(tag) is None


def test_is_newer_numeric_not_lexicographic():
    assert updater.is_newer("v0.10.0", "v0.9.9") is True
    assert updater.is_newer("v0.4.0", "0.3.1") is True
    assert updater.is_newer("v0.3.1", "0.3.1") is False
    assert updater.is_newer("v0.3.0", "0.3.1") is False
    assert updater.is_newer("garbage", "0.3.1") is False
    assert updater.is_newer("v0.4.0", "garbage") is False


# ---- release check ----


def test_fetch_latest_release_selects_windows_zip():
    opener = FakeOpener(_release_json("v0.4.0"))
    result = updater.fetch_latest_release(opener=opener)
    assert result.error is None
    assert result.release.tag_name == "v0.4.0"
    assert result.release.windows_zip is not None
    assert result.release.windows_zip.name == "Assassin-v0.4.0-windows.zip"
    assert result.release.windows_zip.url.startswith("https://example.invalid/")
    # GitHub API requires a User-Agent header
    req = opener.requests[0][0]
    assert req.headers.get("User-agent")  # urllib canonicalizes the header key


def test_fetch_latest_release_collects_checksums_url():
    opener = FakeOpener(_release_json("v0.4.0", with_checksums=True))
    result = updater.fetch_latest_release(opener=opener)
    assert result.release.checksums_url == "https://example.invalid/checksums.txt"


def test_fetch_latest_release_without_checksums_asset():
    opener = FakeOpener(_release_json("v0.4.0"))
    result = updater.fetch_latest_release(opener=opener)
    assert result.release.checksums_url is None


@pytest.mark.parametrize(
    "error",
    [
        urllib.error.URLError("dns fail"),
        urllib.error.HTTPError("u", 403, "rate limited", {}, io.BytesIO(b"")),
        TimeoutError("timed out"),
        json.JSONDecodeError("bad", "doc", 0),
    ],
)
def test_fetch_latest_release_converges_errors(error):
    opener = FakeOpener(error=error)
    result = updater.fetch_latest_release(opener=opener)
    assert result.release is None
    assert result.error  # human-readable, non-empty
    assert "Traceback" not in result.error


def test_check_for_update_flags_newer_release():
    opener = FakeOpener(_release_json("v0.4.0"))
    result = updater.check_for_update(current_version="0.3.1", opener=opener)
    assert result.is_update is True
    assert result.error is None


def test_check_for_update_same_version_is_no_update():
    opener = FakeOpener(_release_json("v0.3.1"))
    result = updater.check_for_update(current_version="0.3.1", opener=opener)
    assert result.is_update is False


def test_check_for_update_error_is_not_update():
    opener = FakeOpener(error=urllib.error.URLError("offline"))
    result = updater.check_for_update(current_version="0.3.1", opener=opener)
    assert result.is_update is False
    assert result.error


# ---- download ----


def _win_zip_bytes(tag="v0.4.0"):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("Assassin.exe", EXE_BYTES)
        zf.writestr("assets/regex/默认.txt", "rule")
    return buf.getvalue()


def test_download_zip_writes_and_validates(tmp_path):
    opener = FakeOpener(_win_zip_bytes())
    dest = updater.download_zip(
        "https://example.invalid/x.zip", tmp_path, opener=opener
    )
    assert dest is not None and dest.exists()
    assert dest.name == "Assassin-update.zip"
    with zipfile.ZipFile(dest) as zf:
        assert "Assassin.exe" in zf.namelist()


def test_download_zip_rejects_truncated_payload(tmp_path):
    opener = FakeOpener(b"PK\x03\x04 garbage")
    dest = updater.download_zip(
        "https://example.invalid/x.zip", tmp_path, opener=opener
    )
    assert dest is None
    leftovers = [p.name for p in tmp_path.iterdir()]
    assert leftovers == [], "failed downloads must not leave partial files"


def test_download_zip_rejects_zip_without_exe(tmp_path):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("readme.txt", "no exe here")
        zf.writestr("filler.bin", os.urandom(updater.MIN_EXE_BYTES + 1024))
    opener = FakeOpener(buf.getvalue())
    assert (
        updater.download_zip("https://e/x.zip", tmp_path, opener=opener) is None
    )


def test_download_zip_network_error_returns_none(tmp_path):
    opener = FakeOpener(error=urllib.error.URLError("offline"))
    assert (
        updater.download_zip("https://e/x.zip", tmp_path, opener=opener) is None
    )


# ---- checksums ----


def test_verify_zip_sha256_accepts_matching_line(tmp_path):
    _make_zip(tmp_path / "a.zip", exe_bytes=b"tiny")
    digest = updater.sha256_file(tmp_path / "a.zip")
    text = f"{digest}  Assassin-v0.4.0-windows.zip\nbeef  other.zip\n"
    assert updater.verify_zip_sha256(tmp_path / "a.zip", text, "Assassin-v0.4.0-windows.zip") is True


def test_verify_zip_sha256_rejects_mismatch(tmp_path):
    _make_zip(tmp_path / "a.zip", exe_bytes=b"tiny")
    text = "deadbeef  Assassin-v0.4.0-windows.zip\n"
    assert updater.verify_zip_sha256(tmp_path / "a.zip", text, "Assassin-v0.4.0-windows.zip") is False


def test_verify_zip_sha256_missing_entry_is_reject(tmp_path):
    _make_zip(tmp_path / "a.zip", exe_bytes=b"tiny")
    assert updater.verify_zip_sha256(tmp_path / "a.zip", "", "Assassin-v0.4.0-windows.zip") is False


# ---- swap ----


def _fake_install(app_dir: Path):
    app_dir.mkdir(parents=True, exist_ok=True)
    (app_dir / "Assassin.exe").write_bytes(EXE_BYTES)
    assets = app_dir / "assets" / "regex"
    assets.mkdir(parents=True)
    (assets / "默认.txt").write_text("default rule", encoding="utf-8")
    (assets / "人类衰退之后（全集）.txt").write_text(
        "user custom rule", encoding="utf-8"
    )
    # user data files that must never be touched
    (app_dir / "settings.json").write_text("{}", encoding="utf-8")
    (app_dir / "progress.json").write_text("{}", encoding="utf-8")
    (app_dir / "TXT").mkdir()
    (app_dir / "TXT" / "novel.txt").write_text("上班看的小说", encoding="utf-8")


def _snapshot(app_dir: Path) -> dict:
    snap = {}
    for p in app_dir.rglob("*"):
        if p.is_file():
            snap[str(p.relative_to(app_dir))] = p.read_bytes()
    return snap


def test_stage_and_swap_replaces_exe_and_merges_assets(tmp_path):
    app_dir = tmp_path / "app"
    _fake_install(app_dir)
    data_before = _snapshot(app_dir)
    new_zip = tmp_path / "update.zip"
    _make_zip(
        new_zip,
        exe_bytes=b"NEWEXE" + b"\x00" * (updater.MIN_EXE_BYTES + 2048),
        assets={"assets/regex/新增规则.txt": "new rule"},
    )

    result = updater.stage_and_swap(app_dir, new_zip)

    assert result.ok, result.error
    assert (app_dir / "Assassin.exe").read_bytes().startswith(b"NEWEXE")
    # assets merge is additive: upstream new files land, user files survive
    assert (app_dir / "assets" / "regex" / "新增规则.txt").read_text(
        encoding="utf-8"
    ) == "new rule"
    assert (app_dir / "assets" / "regex" / "人类衰退之后（全集）.txt").exists()
    # backup kept for rollback, staging wiped
    assert (app_dir / "Assassin.exe.bak").exists()
    assert not (app_dir / "update_staging").exists()
    # user data untouched
    after = _snapshot(app_dir)
    for key in ("settings.json", "progress.json", "TXT/novel.txt",
                "assets/regex/默认.txt"):
        assert after[key] == data_before[key]


def test_stage_and_swap_zip_without_assets_only_swaps_exe(tmp_path):
    app_dir = tmp_path / "app"
    _fake_install(app_dir)
    new_zip = tmp_path / "update.zip"
    _make_zip(new_zip, assets=None)

    result = updater.stage_and_swap(app_dir, new_zip)

    assert result.ok, result.error
    assert (app_dir / "Assassin.exe").exists()
    assert (app_dir / "assets" / "regex" / "默认.txt").exists()


def test_stage_and_swap_rejects_undersized_exe(tmp_path):
    app_dir = tmp_path / "app"
    _fake_install(app_dir)
    exe_before = (app_dir / "Assassin.exe").read_bytes()
    new_zip = tmp_path / "update.zip"
    _make_zip(new_zip, exe_bytes=b"tiny exe")

    result = updater.stage_and_swap(app_dir, new_zip)

    assert not result.ok
    assert (app_dir / "Assassin.exe").read_bytes() == exe_before
    assert not (app_dir / "Assassin.exe.bak").exists()


def test_stage_and_swap_rejects_zip_slip(tmp_path):
    app_dir = tmp_path / "app"
    _fake_install(app_dir)
    evil = tmp_path / "evil.zip"
    with zipfile.ZipFile(evil, "w") as zf:
        zf.writestr("../../../evil.txt", "boom")
        zf.writestr("Assassin.exe", EXE_BYTES)

    result = updater.stage_and_swap(app_dir, evil)

    assert not result.ok
    assert not (tmp_path / "evil.txt").exists()
    assert not (app_dir / "evil.txt").exists()


def test_stage_and_swap_rejects_backslash_traversal(tmp_path):
    """Windows-normalizes `assets/..\\..\\evil.exe` outside staging; the
    guard must reject backslash entry names outright (POSIX tests would
    otherwise never see this — there backslash is just a literal char)."""
    app_dir = tmp_path / "app"
    _fake_install(app_dir)
    evil = tmp_path / "evil_bs.zip"
    with zipfile.ZipFile(evil, "w") as zf:
        zf.writestr("assets/..\\..\\evil.exe", "boom")
        zf.writestr("Assassin.exe", EXE_BYTES)

    result = updater.stage_and_swap(app_dir, evil)

    assert not result.ok
    assert not (app_dir / "evil.exe").exists()
    assert not (tmp_path / "evil.exe").exists()


def test_fetch_latest_release_without_windows_zip_converges_to_error():
    """A release whose windows asset is missing/renamed must not surface as
    a checkable update: dead-click tray text + wrongly consumed frequency
    gate were the failure mode."""
    payload = json.dumps(
        {
            "tag_name": "v0.5.0",
            "assets": [
                {
                    "name": "Assassin-v0.5.0-linux.tar.gz",
                    "browser_download_url": "https://example.invalid/x.tgz",
                    "size": 1,
                }
            ],
        }
    ).encode("utf-8")
    opener = FakeOpener(payload)

    result = updater.fetch_latest_release(opener=opener)

    assert result.release is None
    assert result.error
    assert updater.check_for_update(current_version="0.4.0", opener=opener).is_update is False


def test_stage_and_swap_rolls_back_on_move_failure(tmp_path, monkeypatch):
    app_dir = tmp_path / "app"
    _fake_install(app_dir)
    exe_before = (app_dir / "Assassin.exe").read_bytes()
    new_zip = tmp_path / "update.zip"
    _make_zip(new_zip)

    real_replace = Path.replace

    def failing_replace(self, target):
        if Path(target).name == "Assassin.exe" and "update_staging" in str(self):
            raise OSError("disk full")
        return real_replace(self, target)

    monkeypatch.setattr(Path, "replace", failing_replace)

    result = updater.stage_and_swap(app_dir, new_zip)

    assert not result.ok
    assert (app_dir / "Assassin.exe").read_bytes() == exe_before, (
        "failed move must restore the original exe from .bak"
    )
    assert not (app_dir / "Assassin.exe.bak").exists()


def test_restore_backup_if_missing(tmp_path):
    app_dir = tmp_path / "app"
    app_dir.mkdir()
    bak = app_dir / "Assassin.exe.bak"
    bak.write_bytes(EXE_BYTES)
    assert updater.restore_backup_if_missing(app_dir) is True
    assert (app_dir / "Assassin.exe").read_bytes() == EXE_BYTES
    assert not bak.exists()
    assert updater.restore_backup_if_missing(app_dir) is False


def test_cleanup_stale_backup(tmp_path):
    app_dir = tmp_path / "app"
    app_dir.mkdir()
    (app_dir / "Assassin.exe").write_bytes(EXE_BYTES)
    (app_dir / "Assassin.exe.bak").write_bytes(b"old")
    assert updater.cleanup_stale_backup(app_dir) is True
    assert not (app_dir / "Assassin.exe.bak").exists()
    # no bak present: silent no-op
    assert updater.cleanup_stale_backup(app_dir) is False


# ---- download progress (v0.4.4) ----


class _MidwayFailStream:
    """Serves the payload like BytesIO, then raises once half is consumed."""

    def __init__(self, payload: bytes):
        self._payload = payload
        self._buf = io.BytesIO(payload)

    def read(self, n=-1):
        data = self._buf.read(n)
        if self._buf.tell() > len(self._payload) // 2:
            raise OSError("boom midstream")
        return data

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_download_zip_reports_progress(tmp_path):
    payload = _win_zip_bytes()
    declared_total = len(payload) + 12345  # caller-known size (asset.size)
    calls = []
    dest = updater.download_zip(
        "https://example.invalid/x.zip",
        tmp_path,
        opener=FakeOpener(payload),
        progress=lambda done, total: calls.append((done, total)),
        total_bytes=declared_total,
    )
    assert dest is not None
    assert calls, "progress must be reported while streaming"
    dones = [done for done, _ in calls]
    assert dones == sorted(dones), "done must be monotonic non-decreasing"
    assert all(done > 0 for done in dones)
    assert {total for _, total in calls} == {declared_total}
    assert calls[-1] == (len(payload), declared_total)


def test_download_zip_no_completion_report_after_midstream_failure(tmp_path):
    payload = _win_zip_bytes()

    class FailingOpener:
        def __call__(self, req, timeout=None):
            return _MidwayFailStream(payload)

    calls = []
    dest = updater.download_zip(
        "https://example.invalid/x.zip",
        tmp_path,
        opener=FailingOpener(),
        progress=lambda done, total: calls.append((done, total)),
    )
    assert dest is None
    assert calls, "some progress must land before the failure"
    assert calls[-1][0] < len(payload), "no completion report after failure"
    leftovers = [p.name for p in tmp_path.iterdir()]
    assert leftovers == [], "failed downloads must not leave partial files"


def test_stage_and_swap_never_raises_on_extract_error(tmp_path, monkeypatch):
    """Unexpected filesystem errors converge to SwapResult instead of raising."""
    app_dir = tmp_path / "app"
    _fake_install(app_dir)
    exe_before = (app_dir / "Assassin.exe").read_bytes()
    new_zip = tmp_path / "update.zip"
    _make_zip(new_zip)

    def boom(*_a, **_kw):
        raise OSError("disk full")

    monkeypatch.setattr(updater, "_extract_members", boom)
    result = updater.stage_and_swap(app_dir, new_zip)

    assert not result.ok
    assert "disk full" in (result.error or "")
    assert (app_dir / "Assassin.exe").read_bytes() == exe_before
    assert not (app_dir / "Assassin.exe.bak").exists()
