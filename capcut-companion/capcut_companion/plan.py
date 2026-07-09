"""Edit plan model: what the analysis decided, and source→timeline time mapping."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Take:
    start: float
    end: float
    note: str = ""


@dataclass
class Section:
    title: str
    takes: list[Take]
    best_take: int
    confidence: str = "high"  # high | medium | low
    reasoning: str = ""

    @property
    def kept(self) -> Take:
        return self.takes[self.best_take]

    @property
    def cut_takes(self) -> list[Take]:
        return [t for i, t in enumerate(self.takes) if i != self.best_take]


@dataclass
class CardMention:
    time: float
    quote: str
    card_name: str
    confidence: str = "high"
    candidates: list[str] = field(default_factory=list)
    # Filled during card resolution:
    resolved_name: str | None = None
    image_path: str | None = None
    needs_human_pick: bool = False
    candidate_images: dict[str, str] = field(default_factory=dict)  # name -> local path


@dataclass
class EditPlan:
    sections: list[Section]
    mentions: list[CardMention]

    @property
    def kept_ranges(self) -> list[tuple[float, float]]:
        """Kept (start, end) source ranges in chronological order.

        Sections with an invalid best_take are skipped here; validate() reports them.
        """
        ranges = [
            (s.kept.start, s.kept.end)
            for s in self.sections
            if s.takes and 0 <= s.best_take < len(s.takes)
        ]
        return sorted(ranges)

    def validate(self, duration: float) -> list[str]:
        """Sanity-check the plan against the recording. Returns problem strings."""
        problems = []
        if not self.sections:
            problems.append(
                "the analysis found no sections at all — building a draft from this "
                "would silently discard the whole recording"
            )
        for i, sec in enumerate(self.sections):
            if not sec.takes:
                problems.append(f"section {i} ({sec.title!r}) has no takes")
                continue
            if not 0 <= sec.best_take < len(sec.takes):
                problems.append(
                    f"section {i} ({sec.title!r}): best_take {sec.best_take} out of range "
                    f"(has {len(sec.takes)} takes)"
                )
            for j, t in enumerate(sec.takes):
                if t.end <= t.start:
                    problems.append(f"section {i} take {j}: end {t.end} <= start {t.start}")
                if duration and t.end > duration + 2.0:
                    problems.append(
                        f"section {i} take {j}: end {t.end}s is past the recording ({duration:.1f}s)"
                    )
        kept = self.kept_ranges
        if self.sections and not kept:
            problems.append("no section has a usable kept take — the plan keeps no footage")
        for (s1, e1), (s2, e2) in zip(kept, kept[1:]):
            if s2 < e1:
                problems.append(f"kept takes overlap: ({s1},{e1}) and ({s2},{e2})")
        return problems

    def to_json(self) -> dict:
        return {
            "sections": [
                {
                    "title": s.title,
                    "takes": [{"start": t.start, "end": t.end, "note": t.note} for t in s.takes],
                    "best_take": s.best_take,
                    "confidence": s.confidence,
                    "reasoning": s.reasoning,
                }
                for s in self.sections
            ],
            "card_mentions": [
                {
                    "time": m.time,
                    "quote": m.quote,
                    "card_name": m.card_name,
                    "confidence": m.confidence,
                    "candidates": m.candidates,
                    "resolved_name": m.resolved_name,
                    "needs_human_pick": m.needs_human_pick,
                    "candidate_images": m.candidate_images,
                }
                for m in self.mentions
            ],
        }

    def save(self, path: Path | str) -> None:
        Path(path).write_text(json.dumps(self.to_json(), indent=2), encoding="utf-8")


def plan_from_json(data: dict) -> EditPlan:
    sections = [
        Section(
            title=s.get("title", f"Section {i + 1}"),
            takes=[Take(float(t["start"]), float(t["end"]), t.get("note", "")) for t in s["takes"]],
            best_take=int(s["best_take"]),
            confidence=s.get("confidence", "high"),
            reasoning=s.get("reasoning", ""),
        )
        for i, s in enumerate(data.get("sections", []))
    ]
    mentions = [
        CardMention(
            time=float(m["time"]),
            quote=m.get("quote", ""),
            card_name=m.get("card_name", ""),
            confidence=m.get("confidence", "high"),
            candidates=list(m.get("candidates", [])),
        )
        for m in data.get("card_mentions", [])
    ]
    return EditPlan(sections=sections, mentions=mentions)


def load_plan(path: Path | str) -> EditPlan:
    return plan_from_json(json.loads(Path(path).read_text(encoding="utf-8")))


def map_source_to_timeline(t: float, kept_ranges: list[tuple[float, float]]) -> float | None:
    """Map a source-time to timeline-time after cuts.

    A time inside a cut region snaps to the start of the next kept segment,
    since a card mentioned during a trimmed pause should still appear when
    the surrounding kept speech plays. Returns None when the time falls
    after all kept footage.
    """
    elapsed = 0.0
    for start, end in kept_ranges:
        if t < start:
            return elapsed
        if t <= end:
            return elapsed + (t - start)
        elapsed += end - start
    return None
