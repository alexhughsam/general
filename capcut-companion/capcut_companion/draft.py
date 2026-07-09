"""Build the CapCut draft from an edit plan.

Safety properties:
- This module only ever CREATES a new draft. It never opens or rewrites an
  existing CapCut project, and the source footage is referenced in place.
- Every draft it creates carries a marker file; --force replacement is allowed
  ONLY for drafts carrying that marker, so a user-made project with the same
  name can never be destroyed.
- Cut takes stay recoverable: the original file has them, and the report lists
  their exact source timestamps.

All timeline arithmetic is done in integer microseconds (CapCut's native unit)
so accumulated float error can never produce overlapping segments.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import pycapcut as cc

from .config import OverlayStyle
from .plan import EditPlan, map_source_to_timeline

MAIN_TRACK = "companion main"
OVERLAY_TRACK = "companion cards"
MARKER_FILE = "capcut-companion.json"

US = 1_000_000
MIN_OVERLAY_US = 500_000  # below this an overlay is an unreadable flash — skip instead
MAX_LATENESS_US = 1 * US  # an overlay may start at most 1s after its mention

# pycapcut exposes CapCut's animation catalog with its native (partly Chinese)
# names; these two are plain fade in / fade out.
_FADE_IN = "渐显"
_FADE_OUT = "渐隐"


@dataclass
class DraftResult:
    draft_name: str
    draft_path: Path
    timeline_duration_s: float
    overlay_count: int
    skipped_overlays: list[str]


def _check_replaceable(folder: cc.DraftFolder, draft_root: Path, name: str, force: bool) -> None:
    if not folder.has_draft(name):
        return
    if not force:
        raise SystemExit(
            f"A CapCut draft named {name!r} already exists. The companion never "
            "overwrites an existing project — pick another name with --name, or pass "
            "--force to replace a draft this tool created earlier."
        )
    if not (draft_root / name / MARKER_FILE).exists():
        raise SystemExit(
            f"Refusing --force: the existing draft {name!r} was not created by "
            "capcut-companion (no marker file), so replacing it could destroy your "
            "own work. Pick a different name with --name."
        )


def _plan_overlays(
    plan: EditPlan,
    kept: list[tuple[float, float]],
    timeline_us: int,
    hold_us: int,
) -> tuple[list[tuple[int, int, object]], list[str]]:
    """Compute (start_us, duration_us, mention) placements and skip reasons.

    Each overlay starts when its card is spoken (never more than 1s late). When
    mentions sit closer together than the hold time, the earlier overlay is
    truncated when the next card appears — like subtitles — instead of drifting
    the later card away from its mention.
    """
    skipped: list[str] = []
    raw: list[tuple[int, object, str]] = []
    for mention in plan.mentions:
        label = f"{mention.resolved_name or mention.card_name} @ {mention.time:.1f}s"
        if mention.needs_human_pick:
            skipped.append(f"{label} (needs human pick — see report, nothing was guessed)")
            continue
        if not mention.image_path:
            skipped.append(f"{label} (no image — see report)")
            continue
        t = map_source_to_timeline(mention.time, kept)
        if t is None:
            skipped.append(f"{label} (mention falls after all kept footage)")
            continue
        raw.append((round(t * US), mention, label))
    raw.sort(key=lambda item: item[0])

    starts: list[tuple[int, object, str]] = []
    prev_start = None
    for t_us, mention, label in raw:
        start = t_us if prev_start is None else max(t_us, prev_start + MIN_OVERLAY_US)
        if start - t_us > MAX_LATENESS_US:
            skipped.append(f"{label} (too many simultaneous mentions — see report)")
            continue
        if start >= timeline_us:
            skipped.append(f"{label} (no room left on the timeline)")
            continue
        starts.append((start, mention, label))
        prev_start = start

    placements: list[tuple[int, int, object]] = []
    for i, (start, mention, label) in enumerate(starts):
        end_cap = timeline_us if i + 1 == len(starts) else min(timeline_us, starts[i + 1][0])
        duration = min(hold_us, end_cap - start)
        if duration < MIN_OVERLAY_US:
            skipped.append(f"{label} (would flash for under half a second — see report)")
            continue
        placements.append((start, duration, mention))
    return placements, skipped


def build_draft(
    video_path: Path | str,
    plan: EditPlan,
    draft_folder: Path | str,
    draft_name: str,
    overlay: OverlayStyle,
    allow_replace: bool = False,
) -> DraftResult:
    video_path = Path(video_path).resolve()
    draft_root = Path(str(draft_folder))
    folder = cc.DraftFolder(str(draft_folder))
    _check_replaceable(folder, draft_root, draft_name, allow_replace)

    material = cc.VideoMaterial(str(video_path))
    script = folder.create_draft(
        draft_name, material.width, material.height, fps=30, allow_replace=allow_replace
    )
    script.add_track(cc.TrackType.video, MAIN_TRACK)
    script.add_track(cc.TrackType.video, OVERLAY_TRACK, relative_index=1)

    kept = plan.kept_ranges
    source_duration_s = material.duration / US
    elapsed_us = 0
    for start, end in kept:
        end = min(end, source_duration_s)
        if end <= start:
            continue
        duration_us = round((end - start) * US)
        seg = cc.VideoSegment(
            material,
            cc.Timerange(elapsed_us, duration_us),
            source_timerange=cc.Timerange(round(start * US), duration_us),
        )
        script.add_segment(seg, MAIN_TRACK)
        elapsed_us += duration_us
    timeline_us = elapsed_us

    placements, skipped = _plan_overlays(plan, kept, timeline_us, round(overlay.duration_s * US))
    for start_us, duration_us, mention in placements:
        image = cc.VideoMaterial(mention.image_path)
        seg = cc.VideoSegment(
            image,
            cc.Timerange(start_us, duration_us),
            clip_settings=cc.ClipSettings(
                scale_x=overlay.scale,
                scale_y=overlay.scale,
                transform_x=overlay.transform_x,
                transform_y=overlay.transform_y,
            ),
        )
        if overlay.fade:
            seg.add_animation(getattr(cc.IntroType, _FADE_IN))
            seg.add_animation(getattr(cc.OutroType, _FADE_OUT))
        script.add_segment(seg, OVERLAY_TRACK)

    script.save()
    draft_path = draft_root / draft_name
    (draft_path / MARKER_FILE).write_text(
        json.dumps({"created_by": "capcut-companion", "source_video": str(video_path)}),
        encoding="utf-8",
    )
    return DraftResult(
        draft_name=draft_name,
        draft_path=draft_path,
        timeline_duration_s=timeline_us / US,
        overlay_count=len(placements),
        skipped_overlays=skipped,
    )
