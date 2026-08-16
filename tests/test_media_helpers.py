import os
import tempfile
import pytest
from atbcmder.core.media_helpers import (
    parse_timestamp_ms,
    clean_subtitle_text,
    SubtitleTrack,
    SubtitleItem,
    find_subtitles_for_video,
    find_sibling_videos,
    PlaybackHistoryManager,
)

def test_parse_timestamp_ms():
    assert parse_timestamp_ms("00:01:23,456") == 83456
    assert parse_timestamp_ms("01:00:00.000") == 3600000
    assert parse_timestamp_ms("02:15.500") == 135500
    assert parse_timestamp_ms("invalid") is None

def test_clean_subtitle_text():
    raw = "<b><i>Hello</i></b> <font color=\"#ff0000\">World</font>{\\an8}"
    assert clean_subtitle_text(raw) == "Hello World"

def test_srt_parsing_and_lookup():
    srt_content = """1
00:00:01,000 --> 00:00:04,000
First subtitle line

2
00:00:05,500 --> 00:00:08,000
Second <i>subtitle</i> line
with two rows

3
00:01:10,000 --> 00:01:15,000
Third subtitle
"""
    items = SubtitleTrack.parse_srt(srt_content)
    assert len(items) == 3
    assert items[0].start_ms == 1000
    assert items[0].end_ms == 4000
    assert items[0].text == "First subtitle line"
    assert items[1].text == "Second subtitle line\nwith two rows"

    track = SubtitleTrack(items)
    assert track.get_text_at(500) is None
    assert track.get_text_at(1000) == "First subtitle line"
    assert track.get_text_at(2500) == "First subtitle line"
    assert track.get_text_at(4000) == "First subtitle line"
    assert track.get_text_at(4500) is None
    assert track.get_text_at(6000) == "Second subtitle line\nwith two rows"
    assert track.get_text_at(71000) == "Third subtitle"

def test_vtt_parsing():
    vtt_content = """WEBVTT - Sample

00:01.000 --> 00:03.500
WebVTT cue text

00:01:00.000 --> 00:01:05.000 position:50%
Second cue
"""
    items = SubtitleTrack.parse_vtt(vtt_content)
    assert len(items) == 2
    assert items[0].start_ms == 1000
    assert items[0].end_ms == 3500
    assert items[0].text == "WebVTT cue text"
    assert items[1].start_ms == 60000
    assert items[1].end_ms == 65000
    assert items[1].text == "Second cue"

def test_find_subtitles_and_videos():
    with tempfile.TemporaryDirectory() as tmpdir:
        vid1 = os.path.join(tmpdir, "movie.mp4")
        vid2 = os.path.join(tmpdir, "trailer.mkv")
        sub1 = os.path.join(tmpdir, "movie.srt")
        sub2 = os.path.join(tmpdir, "movie.zh.vtt")
        sub3 = os.path.join(tmpdir, "other.srt")
        other_file = os.path.join(tmpdir, "notes.txt")

        for f in (vid1, vid2, sub1, sub2, sub3, other_file):
            with open(f, "w") as fp:
                fp.write("dummy")

        subs = find_subtitles_for_video(vid1)
        assert len(subs) == 3
        # movie.srt and movie.zh.vtt must come before other.srt
        assert subs[0] in (sub1, sub2)
        assert subs[1] in (sub1, sub2)
        assert subs[2] == sub3

        videos, idx = find_sibling_videos(vid1, {".mp4", ".mkv"})
        assert len(videos) == 2
        assert videos[idx] == os.path.abspath(vid1)

def test_playback_history_manager():
    with tempfile.TemporaryDirectory() as tmpdir:
        manager = PlaybackHistoryManager(config_dir=tmpdir)
        test_video = os.path.join(tmpdir, "test.mp4")
        with open(test_video, "w") as fp:
            fp.write("dummy")

        assert manager.get_position(test_video) is None

        # Too short (< 3s)
        manager.save_position(test_video, 2000, 100000)
        assert manager.get_position(test_video) is None

        # Near end (> 95%)
        manager.save_position(test_video, 96000, 100000)
        assert manager.get_position(test_video) is None

        # Valid middle position (45s of 100s)
        manager.save_position(test_video, 45000, 100000)
        assert manager.get_position(test_video) == 45000

        # Reload from disk
        manager2 = PlaybackHistoryManager(config_dir=tmpdir)
        assert manager2.get_position(test_video) == 45000

        manager2.clear()
        assert manager2.get_position(test_video) is None
