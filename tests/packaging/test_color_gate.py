"""Hard-coded interface colour gate (issue #457)."""
import json
from collections import Counter
from pathlib import Path

from scripts.ci import color_gate
from scripts.ci.color_gate import count_colors, load_baseline, over_baseline


def test_counts_colours_in_strings_only():
    src = '''
"""Module about issue #452 and #fff in prose."""
# a comment with #FF0000
A = "#FFFFFF"
B = f"color: {x}; background: #1C222B; border: 1px solid #abc;"
C = "QWidget {{ color: #80FF0000 }}"
D = tr("Queue #1")
E = "see #section-two"
'''
    assert count_colors(src) == 4


def test_gate_fails_only_when_a_file_gains_colours():
    baseline = Counter({"a.py": 3, "b.py": 1})
    current = Counter({"a.py": 2, "b.py": 2, "c.py": 1, "doc.py": 9})
    excluded = {"doc.py": "Document content"}
    assert over_baseline(current, baseline, excluded) == {"b.py": (2, 1), "c.py": (1, 0)}


def test_update_keeps_exclusions_and_drops_their_counts(tmp_path):
    path = tmp_path / "baseline.json"
    color_gate.dump_baseline(Counter({"a.py": 2, "doc.py": 5}), {"doc.py": "Syntax colours"}, path)
    counts, excluded = load_baseline(path)
    assert counts == Counter({"a.py": 2})
    assert excluded == {"doc.py": "Syntax colours"}


def test_excluded_files_need_a_reason(tmp_path, monkeypatch, capsys):
    path = tmp_path / "baseline.json"
    path.write_text(json.dumps({"excluded": {"x.py": " "}, "files": {}}), encoding="utf-8")
    monkeypatch.setattr(color_gate, "BASELINE_PATH", path)
    assert color_gate.main([]) == 2
    assert "need a reason" in capsys.readouterr().out


def test_repository_is_within_its_baseline(capsys):
    assert color_gate.main([]) == 0, capsys.readouterr().out


def test_every_exclusion_points_at_an_existing_file():
    _counts, excluded = load_baseline()
    root = color_gate.REPO_ROOT
    assert excluded, "the baseline should record why document and syntax colours are excluded"
    for rel, reason in excluded.items():
        assert (root / rel).is_file(), rel
        assert reason.strip()


def test_ci_runs_the_gate():
    root = Path(color_gate.REPO_ROOT)
    for workflow in ("test.yml", "test-linux.yml"):
        text = (root / ".github" / "workflows" / workflow).read_text(encoding="utf-8")
        assert "python -m scripts.ci.color_gate" in text, workflow
    assert "scripts.ci.color_gate" in (root / "AGENTS.md").read_text(encoding="utf-8")
