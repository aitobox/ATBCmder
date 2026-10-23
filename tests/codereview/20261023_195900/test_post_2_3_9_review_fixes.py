"""Regression tests for fixes made while reviewing changes since 2.3.9."""
import numpy as np
import pytest
from PIL import Image

from atbcmder.utils import cv_tools
from atbcmder.core.archive_drivers import SevenZipDriver, ArchiveMember


def test_no_quartz_import():
    assert not hasattr(cv_tools, "_HAS_CORE_IMAGE")


def test_upscale_keeps_alpha():
    a = np.zeros((8, 8, 4), np.uint8)
    a[2:6, 2:6] = (200, 10, 10, 255)
    out = cv_tools.hd_upscale_lanczos(a)
    assert out.shape == (16, 16, 4)


def test_inpaint_ignores_masked_pixels():
    img = np.full((40, 40, 3), 100, np.uint8)
    img[15:25, 15:25] = 255
    mask = np.zeros((40, 40), np.uint8)
    mask[15:25, 15:25] = 255
    out = cv_tools.inpaint_mask(img, mask, radius=3)
    assert abs(int(out[20, 20, 0]) - 100) <= 3


def test_7z_renamed_member_and_reuse(tmp_path):
    py7zr = pytest.importorskip("py7zr")
    src = tmp_path / "a.txt"
    src.write_text("new")
    arc = tmp_path / "t.7z"
    d = SevenZipDriver(str(arc), "w")
    d.add_file(str(src), "a.txt")
    d.close()
    dest = tmp_path / "out"
    dest.mkdir()
    (dest / "a.txt").write_text("old")
    d = SevenZipDriver(str(arc), "r")
    assert d.test_integrity()
    m = d.get_members()[0]
    d.extract_member(ArchiveMember(name="a_1.txt", size=3, is_dir=False,
                                   original_obj=m.original_obj), str(dest))
    d.close()
    assert (dest / "a.txt").read_text() == "old"
    assert (dest / "a_1.txt").read_text() == "new"


def test_cd_only_quotes_and_compound():
    from atbcmder.platform.terminal import _looks_like_cd_only
    assert _looks_like_cd_only('cd "/tmp/a b"') == (True, "/tmp/a b")
    assert _looks_like_cd_only("cd '/tmp/x'") == (True, "/tmp/x")
    assert _looks_like_cd_only("cd") == (True, "")
    assert _looks_like_cd_only("cd /tmp && ls")[0] is False
    assert _looks_like_cd_only("ls")[0] is False


def test_cancelled_checksum_worker_emits_nothing(tmp_path):
    from atbcmder.ui.checksum_dlg import ChecksumVerifyWorker
    f = tmp_path / "a.txt"
    f.write_text("x")
    w = ChecksumVerifyWorker(str(tmp_path), "md5", [("d41d8cd98f00b204e9800998ecf8427e", "a.txt")])
    got = []
    w.finished_verify.connect(lambda *a: got.append(a))
    w.cancel()
    w.run()
    assert got == []
