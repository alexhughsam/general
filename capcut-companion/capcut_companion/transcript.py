"""Transcript data model and loaders.

Normalized shape (also what `capcut-companion transcribe` writes):

    {
      "language": "en",
      "segments": [
        {"start": 0.0, "end": 4.2, "text": "hey everyone welcome back"}
      ]
    }

Loaders also accept whisperX output ({"segments": [{"start","end","text","words":[...]}]})
and faster-whisper style dumps — anything with a top-level "segments" list whose items
carry start/end/text.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Segment:
    start: float
    end: float
    text: str


@dataclass
class Transcript:
    segments: list[Segment]
    language: str = "en"
    source_path: str | None = None

    @property
    def duration(self) -> float:
        return self.segments[-1].end if self.segments else 0.0

    def to_prompt_text(self) -> str:
        """Render as timestamped lines for the model to reason over."""
        return "\n".join(f"[{s.start:.1f}-{s.end:.1f}] {s.text.strip()}" for s in self.segments)

    def to_json(self) -> dict:
        return {
            "language": self.language,
            "segments": [{"start": s.start, "end": s.end, "text": s.text} for s in self.segments],
        }

    def save(self, path: Path | str) -> None:
        Path(path).write_text(json.dumps(self.to_json(), indent=2), encoding="utf-8")


def load_transcript(path: Path | str) -> Transcript:
    path = Path(path)
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or "segments" not in data:
        raise ValueError(
            f"{path}: expected a JSON object with a 'segments' list "
            "(whisperX / faster-whisper / capcut-companion transcript format)"
        )
    segments = []
    for i, seg in enumerate(data["segments"]):
        try:
            segments.append(Segment(start=float(seg["start"]), end=float(seg["end"]), text=str(seg["text"])))
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"{path}: segment {i} is missing start/end/text: {exc}") from exc
    segments.sort(key=lambda s: s.start)
    return Transcript(segments=segments, language=data.get("language", "en"), source_path=str(path))
