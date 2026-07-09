"""Configuration and platform defaults."""

from __future__ import annotations

import os
import platform
from dataclasses import dataclass, field
from pathlib import Path

CACHE_DIR = Path(os.environ.get("CAPCUT_COMPANION_CACHE", "~/.cache/capcut-companion")).expanduser()

DEFAULT_MODEL = "claude-opus-4-8"

# Known CapCut desktop draft folder locations, checked in order.
_DRAFT_FOLDER_CANDIDATES = {
    "Windows": [
        Path(os.environ.get("LOCALAPPDATA", "~/AppData/Local")).expanduser()
        / "CapCut/User Data/Projects/com.lveditor.draft",
    ],
    "Darwin": [
        Path("~/Movies/CapCut/User Data/Projects/com.lveditor.draft").expanduser(),
    ],
}


def detect_draft_folder() -> Path | None:
    """Locate the CapCut desktop draft folder for this OS, or None if not found."""
    for candidate in _DRAFT_FOLDER_CANDIDATES.get(platform.system(), []):
        if candidate.is_dir():
            return candidate
    return None


@dataclass
class OverlayStyle:
    """How card images appear on screen.

    Defaults: card slides into the upper-right corner, holds ~4s, fades out.
    All values are tunable; the user can also restyle freely inside CapCut.
    """

    duration_s: float = 4.0
    scale: float = 0.35
    # CapCut transform coordinates: (0,0) is canvas center, ±1 spans half the canvas.
    transform_x: float = 0.58
    transform_y: float = -0.42
    fade: bool = True


@dataclass
class Config:
    model: str = DEFAULT_MODEL
    draft_folder: Path | None = None
    overlay: OverlayStyle = field(default_factory=OverlayStyle)
    cache_dir: Path = CACHE_DIR

    def resolve_draft_folder(self) -> Path:
        folder = self.draft_folder or detect_draft_folder()
        if folder is None:
            raise SystemExit(
                "Could not find the CapCut draft folder automatically.\n"
                "Pass it explicitly with --draft-folder. Typical locations:\n"
                "  Windows: %LOCALAPPDATA%\\CapCut\\User Data\\Projects\\com.lveditor.draft\n"
                "  macOS:   ~/Movies/CapCut/User Data/Projects/com.lveditor.draft"
            )
        if not Path(folder).is_dir():
            raise SystemExit(f"Draft folder does not exist: {folder}")
        return Path(folder)
