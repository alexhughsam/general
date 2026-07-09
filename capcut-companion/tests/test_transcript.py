import json

import pytest

from capcut_companion.transcript import load_transcript


def _write(tmp_path, data):
    p = tmp_path / "t.json"
    p.write_text(json.dumps(data), encoding="utf-8")
    return p


def test_loads_own_format(tmp_path):
    p = _write(tmp_path, {"language": "en", "segments": [{"start": 0, "end": 2.5, "text": "hi"}]})
    t = load_transcript(p)
    assert t.segments[0].end == 2.5
    assert t.duration == 2.5


def test_loads_whisperx_shape_with_extra_fields(tmp_path):
    p = _write(
        tmp_path,
        {
            "segments": [
                {"start": 0.0, "end": 1.0, "text": " hello", "words": [{"word": "hello", "start": 0, "end": 1}]},
                {"start": 1.2, "end": 2.0, "text": " there", "avg_logprob": -0.2},
            ],
            "language": "en",
        },
    )
    t = load_transcript(p)
    assert len(t.segments) == 2


def test_sorts_segments(tmp_path):
    p = _write(
        tmp_path,
        {"segments": [{"start": 5, "end": 6, "text": "b"}, {"start": 0, "end": 1, "text": "a"}]},
    )
    t = load_transcript(p)
    assert [s.text for s in t.segments] == ["a", "b"]


def test_rejects_wrong_shape(tmp_path):
    p = _write(tmp_path, ["not", "a", "transcript"])
    with pytest.raises(ValueError, match="segments"):
        load_transcript(p)


def test_rejects_bad_segment(tmp_path):
    p = _write(tmp_path, {"segments": [{"start": 0, "text": "missing end"}]})
    with pytest.raises(ValueError, match="segment 0"):
        load_transcript(p)


def test_prompt_text_format(transcript):
    lines = transcript.to_prompt_text().splitlines()
    assert lines[0].startswith("[0.0-2.0] ")
    assert "Jinx" in lines[3]
