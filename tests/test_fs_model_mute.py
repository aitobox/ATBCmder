from atbcmder.core.fs_model import FileSystemModel


def test_filesystem_model_path_muting(qtbot):
    model = FileSystemModel()
    model.mute_path("/Volumes/smb_share/testdir")
    assert model.is_path_muted("/Volumes/smb_share/testdir") is True

    model.unmute_path("/Volumes/smb_share/testdir")
    assert model.is_path_muted("/Volumes/smb_share/testdir") is False


def test_on_dir_changed_when_muted(qtbot):
    model = FileSystemModel()
    test_path = "/Volumes/smb_share/testdir"
    model._path = test_path
    model.mute_path(test_path)

    # _refresh_timer should not start if muted
    model._on_dir_changed(test_path)
    assert not model._refresh_timer.isActive()

    model.unmute_path(test_path)
    # When unmuted, _on_dir_changed should start the timer (assuming auto_refresh enabled)
    model._on_dir_changed(test_path)
    assert model._refresh_timer.isActive()
