from atbcmder.core.fs_model import FileSystemModel, FileEntry
from atbcmder.core.quick_search import QuickSearchOptions
from PySide6.QtCore import Qt

def test_fs_model_filtering(tmp_path):
    d = tmp_path / "testdir"
    d.mkdir()
    (d / "apple.txt").write_text("")
    (d / "banana.txt").write_text("")
    (d / "cherry.jpg").write_text("")
    
    model = FileSystemModel()
    model._path = str(d)
    
    entries = []
    for p in d.iterdir():
        from atbcmder.core.fs_model import FileEntry
        fe = FileEntry(filepath=str(p))
        entries.append(fe)
        
    model.beginResetModel()
    model._entries = entries
    model._all_entries = entries # Add this in case fs_model implementation needs it
    model.endResetModel()
    
    model.set_filter("txt", QuickSearchOptions(match_beginning=False))
    entries = model.entries
    names = [e.name for e in entries]
    assert "apple.txt" in names
    assert "banana.txt" in names
    assert "cherry.jpg" not in names
