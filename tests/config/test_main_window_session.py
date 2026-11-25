from unittest.mock import patch, MagicMock
from PySide6.QtGui import QCloseEvent
from atbcmder.ui.main_window import MainWindow
from atbcmder.core.session_manager import SessionManager, SessionState, PanelState, TabState


def test_collect_session_state(qtbot) -> None:
    win = MainWindow()
    qtbot.addWidget(win)
    qtbot.wait(50)

    state = win._collect_session_state()
    assert isinstance(state, SessionState)
    assert isinstance(state.left, PanelState)
    assert isinstance(state.right, PanelState)
    assert isinstance(state.splitter_ratio, float)
    assert state.window_width > 0
    assert state.window_height > 0
    win.close()


def test_cmd_config_save_pos_saves_session(qtbot) -> None:
    win = MainWindow()
    qtbot.addWidget(win)
    qtbot.wait(50)

    with patch.object(SessionManager, "save") as mock_save, \
         patch.object(win, "_show_panel_message") as mock_msg:
        win.cmd_ConfigSavePos()
        mock_save.assert_called_once()
        saved_state = mock_save.call_args[0][0]
        assert isinstance(saved_state, SessionState)
        mock_msg.assert_called_once()
    win.close()


def test_close_event_saves_session(qtbot) -> None:
    win = MainWindow()
    qtbot.addWidget(win)
    qtbot.wait(50)

    with patch.object(SessionManager, "save") as mock_save:
        event = QCloseEvent()
        win.closeEvent(event)
        mock_save.assert_called_once()
        saved_state = mock_save.call_args[0][0]
        assert isinstance(saved_state, SessionState)
    win.close()


def test_main_window_restore_session_on_startup(qtbot) -> None:
    mock_session = SessionState(
        window_x=120,
        window_y=130,
        window_width=900,
        window_height=700,
        maximized=False,
        splitter_ratio=0.4,
        left=PanelState(
            tabs=[
                TabState(path="/tmp", view_mode="brief", sort_col=1, sort_order="desc", flat_view=True),
                TabState(path="/var", view_mode="normal", sort_col=0, sort_order="asc", flat_view=False),
            ],
            active_tab=1,
        ),
        right=PanelState(
            tabs=[
                TabState(path="/usr", view_mode="normal", sort_col=2, sort_order="asc", flat_view=True),
            ],
            active_tab=0,
        ),
    )

    with patch.object(SessionManager, "load", return_value=mock_session):
        win = MainWindow()
        qtbot.addWidget(win)
        qtbot.wait(50)

        assert len(win.left_panel.tabs) == 2
        assert win.left_panel.tab_widget.currentIndex() == 1
        assert win.left_panel.tabs[0].model.flat_view is True
        assert len(win.right_panel.tabs) == 1
        assert win.right_panel.tabs[0].model.flat_view is True
        assert win.width() == 900
        assert win.height() == 700
        win.close()


def test_main_window_restore_session_error_handling(qtbot) -> None:
    with patch.object(SessionManager, "load", side_effect=RuntimeError("Corrupt session XML")):
        win = MainWindow()
        qtbot.addWidget(win)
        qtbot.wait(50)
        assert win is not None
        win.close()
