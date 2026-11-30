"""Tests for RarDriver: listing, extraction, passwords, safety and rar CLI packing."""

import os
import shutil
import stat
import sys
import time

import pytest

pytest.importorskip("rarfile")

from atbcmder.core import archive_drivers as ad  # noqa: E402
from atbcmder.core.archive_drivers import (  # noqa: E402
    ArchivePasswordRequired,
    ArchiveWrongPassword,
    RarDriver,
    RarToolMissingError,
    get_driver,
)
from tests._paths import RAR_FIXTURES_DIR  # noqa: E402

RAR = RAR_FIXTURES_DIR
needs_bsdtar = pytest.mark.skipif(ad._bsdtar_path() is None, reason="bsdtar not installed")


@pytest.fixture(autouse=True)
def _no_external_tools(monkeypatch):
    """Use only rarfile + bsdtar so results do not depend on the machine's unrar."""
    import rarfile
    monkeypatch.setattr(ad, "_rar_tools_state", {"tool": False})
    monkeypatch.setattr(rarfile, "USE_EXTRACT_HACK", 0)
    monkeypatch.setattr(ad, "_sandboxed", lambda: False)


def _open(name: str, password: str | None = None) -> RarDriver:
    return RarDriver(str(RAR / name), "r", password=password)


def _extract_all(driver: RarDriver, dest) -> None:
    for member in driver.get_members():
        driver.extract_member(member, str(dest))


def test_get_driver_maps_rar():
    assert get_driver("/x/Archive.RAR") is RarDriver
    assert ad.is_rar_extract_supported() is True


@pytest.mark.parametrize("fixture", ["rar3-subdirs.rar", "rar5-subdirs.rar"])
def test_lists_and_extracts_nested_unicode_members(fixture, tmp_path):
    driver = _open(fixture)
    try:
        names = {m.name: m for m in driver.get_members()}
        assert "sub/üȵĩöḋè/file.txt" in names
        assert names["sub/empty/"].is_dir
        assert names["sub/dir1/file1.txt"].size == 6
        assert names["sub/dir1/file1.txt"].mtime > 0
        _extract_all(driver, tmp_path)
    finally:
        driver.close()
    assert (tmp_path / "sub" / "with space" / "long fn.txt").stat().st_size == 8
    assert (tmp_path / "sub" / "üȵĩöḋè" / "file.txt").exists()
    assert (tmp_path / "sub" / "empty").is_dir()


@needs_bsdtar
@pytest.mark.parametrize("fixture", ["rar5-crc.rar", "rar5-solid.rar"])
def test_compressed_members_extract_via_bsdtar(fixture, tmp_path):
    driver = _open(fixture)
    try:
        _extract_all(driver, tmp_path)
        assert driver.test_integrity() is True
    finally:
        driver.close()
    assert (tmp_path / "stest1.txt").stat().st_size == 2048
    assert (tmp_path / "stest2.txt").stat().st_size == 2048


@needs_bsdtar
def test_bsdtar_extracts_to_scratch_file_not_stdout(monkeypatch, tmp_path):
    import subprocess

    captured_cmds: list[list[str]] = []
    orig_run = subprocess.run

    def _spy_run(cmd, *args, **kwargs):
        captured_cmds.append(list(cmd))
        return orig_run(cmd, *args, **kwargs)

    monkeypatch.setattr(subprocess, "run", _spy_run)
    driver = _open("rar5-crc.rar")
    try:
        member = next(m for m in driver.get_members() if m.name == "stest1.txt")
        driver.extract_member(member, str(tmp_path))
    finally:
        driver.close()

    assert len(captured_cmds) == 1
    cmd = captured_cmds[0]
    assert "-O" not in cmd
    assert "-C" in cmd
    assert "-s" in cmd
    scratch_dir = cmd[cmd.index("-C") + 1]
    assert os.path.basename(scratch_dir).startswith("atbcmder_rar_")
    assert not os.path.exists(scratch_dir)
    assert (tmp_path / "stest1.txt").stat().st_size == 2048
    assert not list(tmp_path.rglob("*.atbpart"))


@needs_bsdtar
def test_rar4_solid_without_unrar_reports_missing_tool(tmp_path):
    driver = _open("rar3-solid.rar")
    try:
        members = {m.name: m for m in driver.get_members()}
        with pytest.raises(RarToolMissingError):
            driver.extract_member(members["stest2.txt"], str(tmp_path))
    finally:
        driver.close()
    assert not list(tmp_path.rglob("*.atbpart"))


def test_renamed_member_extracts_under_new_name(tmp_path):
    driver = _open("rar5-subdirs.rar")
    try:
        member = next(m for m in driver.get_members() if m.name == "sub/dir1/file1.txt")
        member.name = "sub/dir1/file1_1.txt"
        driver.extract_member(member, str(tmp_path))
    finally:
        driver.close()
    assert (tmp_path / "sub" / "dir1" / "file1_1.txt").exists()
    assert not (tmp_path / "sub" / "dir1" / "file1.txt").exists()


def test_existing_symlink_at_target_is_replaced_not_followed(tmp_path):
    outside = tmp_path / "outside.txt"
    outside.write_text("keep")
    dest = tmp_path / "dest"
    (dest / "sub" / "dir1").mkdir(parents=True)
    os.symlink(outside, dest / "sub" / "dir1" / "file1.txt")
    driver = _open("rar5-subdirs.rar")
    try:
        member = next(m for m in driver.get_members() if m.name == "sub/dir1/file1.txt")
        with pytest.raises(PermissionError):
            driver.extract_member(member, str(dest))
    finally:
        driver.close()
    assert outside.read_text() == "keep"


def test_missing_password_is_reported(tmp_path):
    driver = _open("rar5-psw.rar")
    try:
        member = driver.get_members()[0]
        with pytest.raises(ArchivePasswordRequired):
            driver.extract_member(member, str(tmp_path))
        with pytest.raises(ArchivePasswordRequired):
            driver.test_integrity()
    finally:
        driver.close()


def test_password_without_decryptor_reports_missing_tool(tmp_path):
    driver = _open("rar5-psw.rar", password="password")
    try:
        with pytest.raises(RarToolMissingError):
            driver.extract_member(driver.get_members()[0], str(tmp_path))
    finally:
        driver.close()


def test_encrypted_headers_need_the_right_password():
    with pytest.raises(ArchivePasswordRequired):
        _open("rar5-hpsw.rar")
    with pytest.raises(ArchiveWrongPassword):
        _open("rar5-hpsw.rar", password="wrong")
    driver = _open("rar5-hpsw.rar", password="password")
    try:
        assert [m.name for m in driver.get_members()] == ["stest1.txt", "stest2.txt"]
    finally:
        driver.close()


def test_later_volume_is_rejected():
    with pytest.raises(RuntimeError, match="first part"):
        _open("rar5-vols.part2.rar")


def test_multivolume_extracts_across_parts(tmp_path):
    driver = _open("rar5-vols.part1.rar")
    try:
        _extract_all(driver, tmp_path)
    finally:
        driver.close()
    assert (tmp_path / "vols" / "bigfile.txt").stat().st_size == 205000


def test_missing_volume_is_reported(tmp_path):
    shutil.copy(RAR / "rar5-vols.part1.rar", tmp_path / "set.part1.rar")
    driver = RarDriver(str(tmp_path / "set.part1.rar"), "r")
    out = tmp_path / "out"
    try:
        member = driver.get_members()[0]
        with pytest.raises(RuntimeError, match="missing"):
            driver.extract_member(member, str(out))
        assert driver.test_integrity() is False
    finally:
        driver.close()
    assert not list(out.rglob("*.atbpart"))


def test_not_a_rar_file(tmp_path):
    bogus = tmp_path / "bogus.rar"
    bogus.write_bytes(b"hello world" * 10)
    with pytest.raises(RuntimeError, match="not a RAR"):
        RarDriver(str(bogus), "r")


def test_truncated_archive_fails_integrity(tmp_path):
    data = (RAR / "rar5-subdirs.rar").read_bytes()
    broken = tmp_path / "broken.rar"
    broken.write_bytes(data[:300])
    try:
        driver = RarDriver(str(broken), "r")
    except RuntimeError:
        return  # damaged headers are reported when opening
    try:
        assert driver.test_integrity() is False
    finally:
        driver.close()


def test_corrupted_member_data_fails_integrity(tmp_path):
    original = RarDriver(str(RAR / "rar5-subdirs.rar"), "r")
    try:
        member = next(m for m in original.get_members() if m.name == "sub/dir1/file1.txt")
        content = original.read_member(member)
    finally:
        original.close()
    data = bytearray((RAR / "rar5-subdirs.rar").read_bytes())
    pos = data.find(content)
    assert pos > 0
    data[pos] ^= 0xFF
    damaged = tmp_path / "damaged.rar"
    damaged.write_bytes(bytes(data))
    driver = RarDriver(str(damaged), "r")
    try:
        assert driver.test_integrity() is False
    finally:
        driver.close()


@pytest.mark.skipif(sys.platform == "win32", reason="symlinks")
def test_symlink_escape_is_blocked(tmp_path):
    dest = tmp_path / "dest"
    driver = _open("rar5-evil-symlink-traversal.rar")
    try:
        members = driver.get_members()
        link = next(m for m in members if m.name == "up")
        driver.extract_member(link, str(dest))  # "up" -> ".." is skipped
        assert not os.path.lexists(dest / "up")
        nested = next(m for m in members if m.name == "up/pwned.txt")
        with pytest.raises(PermissionError):
            driver.extract_member(nested, str(dest))
    finally:
        driver.close()
    assert not (tmp_path / "pwned.txt").exists()


@pytest.mark.skipif(sys.platform == "win32", reason="symlinks")
def test_inside_symlink_is_created_outside_one_skipped(tmp_path):
    driver = _open("rar3-symlink-unix.rar")
    try:
        _extract_all(driver, tmp_path)
    finally:
        driver.close()
    assert os.readlink(tmp_path / "data_link") == "data.txt"
    assert not os.path.lexists(tmp_path / "random_link")


@pytest.mark.parametrize("name", ["../evil.txt", "/abs/evil.txt"])
def test_traversal_names_are_rejected(name, tmp_path):
    driver = _open("rar5-subdirs.rar")
    try:
        member = next(m for m in driver.get_members() if m.name == "sub/dir1/file1.txt")
        member.name = name
        with pytest.raises(PermissionError):
            driver.extract_member(member, str(tmp_path / "dest"))
    finally:
        driver.close()


# -- packing through the rar CLI ---------------------------------------------

def _fake_rar(tmp_path, body: str) -> str:
    script = tmp_path / "bin" / "rar"
    script.parent.mkdir(exist_ok=True)
    script.write_text("#!/bin/sh\n" + body)
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return str(script)


def test_find_rar_executable_prefers_configured_path(tmp_path):
    fake = _fake_rar(tmp_path, "exit 0\n")
    assert ad.find_rar_executable(fake) == fake
    assert ad.is_rar_pack_supported(fake) is True


def test_pack_unavailable_in_sandbox(monkeypatch, tmp_path):
    monkeypatch.setattr(ad, "_sandboxed", lambda: True)
    assert ad.is_rar_pack_supported(_fake_rar(tmp_path, "exit 0\n")) is False
    with pytest.raises(RarToolMissingError):
        RarDriver(str(tmp_path / "a.rar"), "w")


def test_pack_without_rar_reports_missing_tool(monkeypatch, tmp_path):
    monkeypatch.setattr(ad, "find_rar_executable", lambda configured_path=None: None)
    with pytest.raises(RarToolMissingError, match="rar"):
        RarDriver(str(tmp_path / "a.rar"), "w")


def test_pack_builds_safe_rar_commands(monkeypatch, tmp_path):
    log = tmp_path / "args.log"
    fake = _fake_rar(tmp_path, f'for a in "$@"; do echo "$a" >> "{log}"; done\necho --- >> "{log}"\n')
    monkeypatch.setattr(ad, "find_rar_executable", lambda configured_path=None: fake)
    src = tmp_path / "data" / "-rf file.txt"
    src.parent.mkdir()
    src.write_text("hello")
    archive = tmp_path / "out.rar"
    archive.write_text("old")  # "w" replaces an existing archive
    driver = RarDriver(str(archive), "w", compression_level=9, password="s3cret")
    assert not archive.exists()
    got: list[int] = []
    driver.add_file(str(src), "data/-rf file.txt", progress_callback=got.append)
    driver.close()
    args = log.read_text().split("\n")
    assert args[:2] == ["a", "-idq"]
    assert "-m5" in args and "-apdata" in args and "-ps3cret" in args
    dash = args.index("--")
    assert args[dash + 1:dash + 3] == [str(archive), str(src)]
    assert got == [5]


def test_pack_level_switches():
    assert ad._rar_level_switch(0) == "-m0"
    assert ad._rar_level_switch(1) == "-m1"
    assert ad._rar_level_switch(-1) == "-m3"
    assert ad._rar_level_switch(9) == "-m5"


def test_pack_failure_surfaces_rar_error(monkeypatch, tmp_path):
    fake = _fake_rar(tmp_path, 'echo "disk full" >&2\nexit 5\n')
    monkeypatch.setattr(ad, "find_rar_executable", lambda configured_path=None: fake)
    src = tmp_path / "f.txt"
    src.write_text("x")
    driver = RarDriver(str(tmp_path / "out.rar"), "w")
    with pytest.raises(RuntimeError, match="disk full"):
        driver.add_file(str(src), "f.txt")


def test_pack_cancellation_terminates_rar(monkeypatch, tmp_path):
    fake = _fake_rar(tmp_path, "exec sleep 30\n")
    monkeypatch.setattr(ad, "find_rar_executable", lambda configured_path=None: fake)
    src = tmp_path / "f.txt"
    src.write_text("x")
    driver = RarDriver(str(tmp_path / "out.rar"), "w")
    started = time.monotonic()
    driver.cancel_check = lambda: time.monotonic() - started > 0.3
    with pytest.raises(InterruptedError):
        driver.add_file(str(src), "f.txt")
    assert time.monotonic() - started < 5


def test_pack_rejects_renamed_entries(monkeypatch, tmp_path):
    fake = _fake_rar(tmp_path, "exit 0\n")
    monkeypatch.setattr(ad, "find_rar_executable", lambda configured_path=None: fake)
    driver = RarDriver(str(tmp_path / "out.rar"), "w")
    with pytest.raises(ValueError):
        driver.build_add_command(str(tmp_path / "a.txt"), "b.txt")
