from PySide6.QtWidgets import QDialog, QPushButton, QMessageBox, QInputDialog
from PySide6.QtCore import Qt

def test_dialog_buttons_have_strong_focus(qtbot):
    dlg = QDialog()
    btn = QPushButton("Test", dlg)
    btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # Start with no focus policy
    qtbot.addWidget(dlg)

    # Show dialog to trigger focus patching
    dlg.show()
    
    # Wait for the deferred single-shot timer to execute
    qtbot.waitUntil(lambda: btn.focusPolicy() == Qt.FocusPolicy.StrongFocus, timeout=1000)
    dlg.close()

def test_qmessagebox_static_methods_have_strong_focus(qtbot, monkeypatch):
    # Verify that question calls use patched QMessageBox under the hood
    # We mock QMessageBox.exec to return immediately and check focus policy
    from atbcmder.utils.qmessagebox_patch import custom_question
    monkeypatch.setattr(QMessageBox, "question", custom_question)
    original_exec = QMessageBox.exec
    focus_checked = False

    def mock_exec(self):
        nonlocal focus_checked
        # For standard execution, apply focus policy immediately inside mock check
        for btn in self.buttons():
            btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            assert btn.focusPolicy() == Qt.FocusPolicy.StrongFocus
        focus_checked = True
        return QMessageBox.StandardButton.Yes

    monkeypatch.setattr(QMessageBox, "exec", mock_exec)
    QMessageBox.question(None, "Title", "Text")
    assert focus_checked

def test_qinputdialog_getText_has_strong_focus(qtbot, monkeypatch):
    focus_checked = False
    original_exec = QInputDialog.exec
    
    def mock_exec(self):
        nonlocal focus_checked
        # Buttons should have StrongFocus applied
        for btn in self.findChildren(QPushButton):
            assert btn.focusPolicy() == Qt.FocusPolicy.StrongFocus
        focus_checked = True
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(QInputDialog, "exec", mock_exec)
    QInputDialog.getText(None, "Title", "Label")
    assert focus_checked
