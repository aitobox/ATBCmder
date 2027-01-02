"""Subtitle files as a table of timed lines."""
from __future__ import annotations

import pytest

from atbcmder.ui.universal_viewer.panel_factory import panel_class_for_file
from atbcmder.ui.universal_viewer.subtitle_panel import SubtitlePanel
from atbcmder.ui.universal_viewer.subtitle_reader import format_time, parse_time, read_subtitles
from tests.viewer._loading import wait_loaded

SRT = """1
00:00:01,000 --> 00:00:02,500
<i>Hello</i> {\\an8}there,
2 < 3 & x

2
01:02:03,4 --> 01:02:05,000 X1:10

3
01:02:06,000 --> 01:02:07,000
1984
"""
VTT = """WEBVTT - title

STYLE
::cue { color: red }

NOTE a comment

intro
00:01.000 --> 00:02.000 align:start
<v.loud Jo Doe>Hi <c.yellow>all</c> &amp; <00:00:01.500>you</v>

NOTE
not spoken

01:00:00.000 --> 01:00:01.000
- two
- lines
"""
ASS = """[Script Info]
Title: x
[V4+ Styles]
Format: Name, Fontname
Style: Default,Arial
[Events]
Format: Layer, Start, End, Style, Name, MarginL, Text
Comment: 0,0:00:00.00,0:00:01.00,Default,,0,hidden
Dialogue: 0,0:00:05.50,0:00:06.00,Default,,0,later
Dialogue: 0,0:00:01.00,0:00:02.25,Default,Jo,0,{\\b1}Hi{\\b0}, you\\Nthere
Dialogue: 0,0:00:03.00,0:00:04.00,Sign,,0,{\\p1}m 0 0 l 10 10{\\p0}
Dialogue: 0,bad,0:00:04.00,Sign,,0,x
"""


def test_times():
    assert parse_time("01:02:03,450") == 3723.45 and parse_time("1:2.5") == 62.5
    assert format_time(3723.45) == "01:02:03.450" and format_time(59.9996) == "00:01:00.000"


@pytest.mark.parametrize("newline", ["\n", "\r\n", "\r"])
def test_subrip(newline):
    cues = read_subtitles("\ufeff" + SRT.replace("\n", newline))
    assert [cue.plain for cue in cues] == ["Hello there,\n2 < 3 & x", "", "1984"]
    assert cues[0].text.startswith("<i>Hello</i>") and (cues[0].start, cues[0].end) == (1.0, 2.5)
    assert cues[1].start == 3723.4


def test_webvtt():
    first, second = read_subtitles(VTT)
    assert (first.speaker, first.plain, first.start) == ("Jo Doe", "Hi all & you", 1.0)
    assert second.plain == "- two\n- lines" and second.start == 3600


def test_substation_alpha():
    cues = read_subtitles(ASS)
    assert [(cue.start, cue.speaker, cue.plain) for cue in cues] == [
        (1.0, "Jo", "Hi, you\nthere"), (3.0, "Sign", ""), (5.5, "Default", "later")]


def test_other_content_gives_no_lines():
    for text in ("", "WEBVTT", "[Events]\nDialogue: 1,2", "no subtitles\n\n-->\n"):
        assert read_subtitles(text) == []


def test_panel_toggles_the_formatting(qapp, tmp_path):
    path = tmp_path / "film.srt"
    path.write_text(SRT, encoding="utf-8")
    assert panel_class_for_file(str(path)) is SubtitlePanel
    panel = SubtitlePanel()
    panel.show()
    panel.load(str(path))
    wait_loaded(panel)
    model = panel.table.model
    assert [model.cell_text(0, column) for column in range(6)] == [
        "1", "00:00:01.000", "00:00:02.500", "1.500 s", "", "Hello there, ⏎ 2 < 3 & x"]
    panel.table.select_source_row(2)
    panel.chk_formatting.setChecked(True)
    assert model.cell_text(0, 5).startswith("<i>Hello</i>")
    assert panel.table.view.currentIndex().row() == 2  # the selection stays
    assert "1984" in "".join(panel.text_parts())
    panel.retranslate_ui()
    panel.cleanup()
