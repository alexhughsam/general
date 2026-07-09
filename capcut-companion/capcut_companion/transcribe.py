"""Speech-to-text via faster-whisper (optional dependency)."""

from __future__ import annotations

from pathlib import Path

from .transcript import Segment, Transcript


def transcribe(video_path: Path | str, model_size: str = "large-v3", device: str = "auto") -> Transcript:
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        raise SystemExit(
            "Transcription requires faster-whisper. Install it with:\n"
            "  pip install 'capcut-companion[transcribe]'\n"
            "or supply an existing transcript with --transcript."
        )

    model = WhisperModel(model_size, device=device)
    raw_segments, info = model.transcribe(str(video_path), vad_filter=True)
    segments = [Segment(start=s.start, end=s.end, text=s.text) for s in raw_segments]
    return Transcript(segments=segments, language=info.language, source_path=str(video_path))
