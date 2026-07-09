"""The Claude boundary: transcript analysis and the independent verification pass.

Take detection and card-mention detection are fuzzy language problems, so both are
described in prompts and reasoned over by the model — no keyword or regex heuristics
live in this codebase. Deterministic work (time mapping, file formats, image lookup)
happens elsewhere.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from .config import DEFAULT_MODEL
from .plan import EditPlan, plan_from_json
from .transcript import Transcript

ANALYZE_SYSTEM = """\
You are the analysis engine of a video-editing companion tool for a content creator.

The creator films a video in one continuous recording. Within it they move through
SECTIONS (distinct parts of the video: intro, individual topics, outro...), and they
retry each section several times — multiple TAKES back to back. A take is a full or
partial re-attempt of the same content: you will see similar or identical sentences
repeated, often preceded by a stumble, a pause, self-correction, or a comment like
starting over. Usually (but not always) the LAST take of a section is the one they
would keep — judge by completeness and fluency of the transcript text, not by
position alone.

You receive the transcript as timestamped lines: `[start-end] text`.

Your job:
1. Identify every section and every take within it (source timestamps, in seconds).
   Takes within a section must not overlap. Cover the whole recording: any real
   content must belong to some section's take. Long silences or dead air between
   takes belong to no take (they get cut). Do not invent takes that are not
   actually repeats.
2. Pick the take to keep for each section. If you are genuinely unsure which take
   the creator would prefer, or unsure where a boundary lies, still choose, but set
   confidence to "medium" or "low" and explain in reasoning — never silently guess
   with "high".
3. Find every place a Riftbound card is mentioned. The full card list is provided.
   Mentions are conversational: partial names, just a champion's first name,
   possessives, plurals, or a slightly mis-transcribed name all count. Report the
   source time the mention is spoken, the quoted transcript text, and the card
   name from the list you believe is meant. If several cards could be meant and
   context does not settle it, pick the most likely as card_name, list the others
   in candidates, and lower confidence. Do NOT report generic game words that are
   not card references.

Time values must be in seconds within the timestamped ranges you were given.
"""

ANALYZE_SCHEMA = {
    "type": "object",
    "properties": {
        "sections": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "takes": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "start": {"type": "number"},
                                "end": {"type": "number"},
                                "note": {"type": "string"},
                            },
                            "required": ["start", "end", "note"],
                            "additionalProperties": False,
                        },
                    },
                    "best_take": {"type": "integer"},
                    "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
                    "reasoning": {"type": "string"},
                },
                "required": ["title", "takes", "best_take", "confidence", "reasoning"],
                "additionalProperties": False,
            },
        },
        "card_mentions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "time": {"type": "number"},
                    "quote": {"type": "string"},
                    "card_name": {"type": "string"},
                    "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
                    "candidates": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["time", "quote", "card_name", "confidence", "candidates"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["sections", "card_mentions"],
    "additionalProperties": False,
}

CHECK_SYSTEM = """\
You are an independent, adversarial checker for a video rough-cut. Another system
produced an edit plan from this transcript; your ONLY job is to find its mistakes.
You did not produce this plan and you must not defend it.

The recording contains sections, each filmed in multiple takes (repeated attempts
at the same content). The plan keeps one take per section and cuts the rest, and
places a Riftbound card image at every card mention.

Read the full transcript yourself, then try to prove any of the following:
- a repeated take SURVIVED into the kept footage (the kept ranges contain two
  attempts at the same content),
- the KEPT take is clearly worse or less complete than a take that was cut,
- real content is missing entirely from the kept footage (a section the plan
  never noticed),
- a Riftbound card mention inside the KEPT footage has no planned overlay, or is
  attributed to the wrong card.

Report only problems you can support by quoting the transcript. If you find
nothing after honestly trying, say the plan passes.
"""

CHECK_SCHEMA = {
    "type": "object",
    "properties": {
        "passes": {"type": "boolean"},
        "problems": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "kind": {
                        "type": "string",
                        "enum": [
                            "surviving_repeat",
                            "wrong_take_kept",
                            "missing_content",
                            "missed_card_mention",
                            "wrong_card",
                        ],
                    },
                    "detail": {"type": "string"},
                    "evidence_quote": {"type": "string"},
                    "approx_time": {"type": "number"},
                },
                "required": ["kind", "detail", "evidence_quote", "approx_time"],
                "additionalProperties": False,
            },
        },
        "summary": {"type": "string"},
    },
    "required": ["passes", "problems", "summary"],
    "additionalProperties": False,
}


@dataclass
class CheckResult:
    passes: bool
    problems: list[dict]
    summary: str


class ClaudeJSON:
    """Thin wrapper producing schema-validated JSON from Claude. Swappable in tests."""

    def __init__(self, model: str = DEFAULT_MODEL, client=None):
        self.model = model
        if client is None:
            import anthropic

            client = anthropic.Anthropic()
        self.client = client

    def complete_json(self, system: str, user: str, schema: dict) -> dict:
        with self.client.messages.stream(
            model=self.model,
            max_tokens=64000,
            thinking={"type": "adaptive"},
            system=system,
            messages=[{"role": "user", "content": user}],
            output_config={"format": {"type": "json_schema", "schema": schema}},
        ) as stream:
            message = stream.get_final_message()
        if message.stop_reason == "refusal":
            raise RuntimeError("The model declined this request (stop_reason=refusal).")
        if message.stop_reason == "max_tokens":
            raise RuntimeError("Model output was truncated (max_tokens). Try a shorter recording.")
        text = next((b.text for b in message.content if b.type == "text"), None)
        if text is None:
            raise RuntimeError(f"Model returned no text block (stop_reason={message.stop_reason}).")
        return json.loads(text)


def analyze_transcript(transcript: Transcript, card_names: list[str], llm: ClaudeJSON) -> EditPlan:
    user = (
        "RIFTBOUND CARD LIST (one name per line):\n"
        + "\n".join(card_names)
        + "\n\nTRANSCRIPT (timestamped, seconds):\n"
        + transcript.to_prompt_text()
    )
    data = llm.complete_json(ANALYZE_SYSTEM, user, ANALYZE_SCHEMA)
    return plan_from_json(data)


def check_plan(transcript: Transcript, plan: EditPlan, llm: ClaudeJSON) -> CheckResult:
    """Independent verification pass over a finished plan (fresh context, adversarial)."""
    kept = "\n".join(f"- keep {s:.1f}s to {e:.1f}s" for s, e in plan.kept_ranges)
    overlays = "\n".join(
        f"- at {m.time:.1f}s: {m.resolved_name or m.card_name}" for m in plan.mentions
    ) or "(none)"
    user = (
        "THE PLAN UNDER REVIEW\nKept source ranges:\n"
        + kept
        + "\n\nPlanned card overlays (source time -> card):\n"
        + overlays
        + "\n\nFULL TRANSCRIPT (timestamped, seconds):\n"
        + transcript.to_prompt_text()
    )
    data = llm.complete_json(CHECK_SYSTEM, user, CHECK_SCHEMA)
    return CheckResult(
        passes=bool(data["passes"]),
        problems=list(data["problems"]),
        summary=str(data["summary"]),
    )
