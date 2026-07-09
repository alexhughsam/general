import json
import subprocess
from pathlib import Path

import pytest

from capcut_companion.plan import plan_from_json
from capcut_companion.transcript import Segment, Transcript


@pytest.fixture(scope="session")
def media_dir(tmp_path_factory) -> Path:
    """A 12s synthetic video and a card-shaped PNG for draft-building tests."""
    d = tmp_path_factory.mktemp("media")
    import imageio_ffmpeg

    ff = imageio_ffmpeg.get_ffmpeg_exe()
    subprocess.run(
        [
            ff, "-y",
            "-f", "lavfi", "-i", "testsrc=duration=12:size=640x360:rate=30",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=12",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
            str(d / "recording.mp4"),
        ],
        check=True,
        capture_output=True,
    )
    from PIL import Image

    Image.new("RGBA", (300, 420), (180, 40, 60, 255)).save(d / "jinx.png")
    Image.new("RGBA", (300, 420), (40, 60, 180, 255)).save(d / "teemo.png")
    return d


@pytest.fixture()
def transcript() -> Transcript:
    """A recording with an intro filmed twice and one card mention per section."""
    return Transcript(
        segments=[
            Segment(0.0, 2.0, "hey everyone welcome back to the channel today we look at"),
            Segment(2.0, 3.0, "ugh no let me start over"),
            Segment(3.5, 6.0, "hey everyone welcome back to the channel today we look at Jinx"),
            Segment(7.0, 10.0, "so the first card is Jinx and she is insane in aggro decks"),
            Segment(10.5, 12.0, "and that's it for today thanks for watching"),
        ]
    )


@pytest.fixture()
def analysis_dict() -> dict:
    """What the model would return for the transcript fixture."""
    return {
        "sections": [
            {
                "title": "Intro",
                "takes": [
                    {"start": 0.0, "end": 3.0, "note": "aborted, restarts"},
                    {"start": 3.5, "end": 6.0, "note": "clean"},
                ],
                "best_take": 1,
                "confidence": "high",
                "reasoning": "second attempt is complete",
            },
            {
                "title": "Jinx discussion",
                "takes": [{"start": 7.0, "end": 10.0, "note": ""}],
                "best_take": 0,
                "confidence": "high",
                "reasoning": "single take",
            },
            {
                "title": "Outro",
                "takes": [{"start": 10.5, "end": 12.0, "note": ""}],
                "best_take": 0,
                "confidence": "high",
                "reasoning": "single take",
            },
        ],
        "card_mentions": [
            {
                "time": 8.0,
                "quote": "the first card is Jinx",
                "card_name": "Jinx",
                "confidence": "high",
                "candidates": [],
            }
        ],
    }


@pytest.fixture()
def plan(analysis_dict):
    return plan_from_json(analysis_dict)


class FakeLLM:
    """Stands in for ClaudeJSON: returns queued canned responses, records prompts."""

    def __init__(self, *responses: dict):
        self.responses = list(responses)
        self.calls: list[tuple[str, str, dict]] = []

    def complete_json(self, system: str, user: str, schema: dict) -> dict:
        self.calls.append((system, user, schema))
        return self.responses.pop(0)


@pytest.fixture()
def fake_llm_factory():
    return FakeLLM


class FakeResponse:
    def __init__(self, payload, content: bytes = b"", status: int = 200):
        self._payload = payload
        self.content = content
        self.status_code = status
        self.text = payload if isinstance(payload, str) else json.dumps(payload)

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class FakeSession:
    """URL-keyed stub for requests.Session."""

    def __init__(self, routes: dict):
        self.routes = routes
        self.requested: list[str] = []

    def get(self, url, timeout=None):
        self.requested.append(url)
        for prefix, response in self.routes.items():
            if url.startswith(prefix):
                return response
        return FakeResponse("", status=404)


@pytest.fixture()
def fake_session_factory():
    def make(routes):
        return FakeSession({k: (v if isinstance(v, FakeResponse) else FakeResponse(v)) for k, v in routes.items()})

    return make


@pytest.fixture()
def fake_response_factory():
    return FakeResponse
