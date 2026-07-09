"""HTML report: everything the tool decided, and everything it wants a human to look at."""

from __future__ import annotations

import html
from pathlib import Path

from .draft import DraftResult
from .plan import EditPlan


def _fmt(t: float) -> str:
    m, s = divmod(max(t, 0), 60)
    return f"{int(m)}:{s:04.1f}"


def _badge(confidence: str) -> str:
    color = {"high": "#2e7d32", "medium": "#e65100", "low": "#c62828"}.get(confidence, "#555")
    return f'<span class="badge" style="background:{color}">{html.escape(confidence)}</span>'


def write_report(
    path: Path | str,
    video_path: str,
    plan: EditPlan,
    draft: DraftResult | None,
    check_summary: str | None = None,
) -> Path:
    rows = []
    for i, sec in enumerate(plan.sections):
        take_items = []
        for j, take in enumerate(sec.takes):
            kept = j == sec.best_take
            mark = "KEPT" if kept else "cut"
            cls = "kept" if kept else "cut"
            note = f" — {html.escape(take.note)}" if take.note else ""
            take_items.append(
                f'<li class="{cls}"><b>{mark}</b> {_fmt(take.start)} → {_fmt(take.end)}{note}</li>'
            )
        rows.append(
            f"<tr><td>{i + 1}</td><td>{html.escape(sec.title)}</td>"
            f"<td><ul>{''.join(take_items)}</ul></td>"
            f"<td>{_badge(sec.confidence)}<div class='reason'>{html.escape(sec.reasoning)}</div></td></tr>"
        )

    mention_rows = []
    for m in plan.mentions:
        if m.needs_human_pick and m.candidate_images:
            # Show every candidate so the human can pick by looking at the cards.
            img = "".join(
                f'<figure><img src="{html.escape(Path(p).as_uri())}" alt="">'
                f"<figcaption>{html.escape(n)}</figcaption></figure>"
                for n, p in m.candidate_images.items()
            )
        elif m.image_path:
            img = f'<img src="{html.escape(Path(m.image_path).as_uri())}" alt="">'
        else:
            img = "<i>no image</i>"
        flag = ' <span class="pick">needs human pick — not placed</span>' if m.needs_human_pick else ""
        cands = (
            f"<div class='reason'>also possible: {html.escape(', '.join(m.candidates))}</div>"
            if m.candidates
            else ""
        )
        mention_rows.append(
            f"<tr><td>{_fmt(m.time)}</td><td>“{html.escape(m.quote)}”</td>"
            f"<td>{html.escape(m.resolved_name or m.card_name)}{flag}{cands}</td>"
            f"<td>{_badge(m.confidence)}</td><td>{img}</td></tr>"
        )

    draft_info = ""
    if draft:
        skipped = (
            "<ul>" + "".join(f"<li>{html.escape(s)}</li>" for s in draft.skipped_overlays) + "</ul>"
            if draft.skipped_overlays
            else "none"
        )
        draft_info = (
            f"<p>Draft <b>{html.escape(draft.draft_name)}</b> created at "
            f"<code>{html.escape(str(draft.draft_path))}</code> — timeline "
            f"{_fmt(draft.timeline_duration_s)}, {draft.overlay_count} card overlays placed. "
            f"Skipped overlays: {skipped}</p>"
        )

    check_info = (
        f"<h2>Independent check</h2><p>{html.escape(check_summary)}</p>" if check_summary else ""
    )

    doc = f"""<!doctype html><html><head><meta charset="utf-8">
<title>capcut-companion report</title>
<style>
 body {{ font: 15px/1.5 system-ui, sans-serif; margin: 2rem auto; max-width: 70rem; padding: 0 1rem; color: #222; }}
 table {{ border-collapse: collapse; width: 100%; margin: 1rem 0; }}
 td, th {{ border: 1px solid #ddd; padding: .5rem .7rem; vertical-align: top; text-align: left; }}
 img {{ max-height: 140px; border-radius: 6px; }}
 figure {{ display: inline-block; margin: 0 .5rem 0 0; text-align: center; font-size: .8em; }}
 ul {{ margin: 0; padding-left: 1.1rem; }}
 .kept {{ color: #2e7d32; }} .cut {{ color: #888; }}
 .badge {{ color: #fff; border-radius: 4px; padding: 1px 7px; font-size: .8em; }}
 .pick {{ color: #c62828; font-weight: 600; }}
 .reason {{ color: #666; font-size: .85em; }}
</style></head><body>
<h1>capcut-companion report</h1>
<p>Source: <code>{html.escape(video_path)}</code></p>
{draft_info}
<p><b>Nothing is lost:</b> cut takes remain in the original file at the source timestamps
listed below; re-add any of them in CapCut by dropping the source clip on the timeline
and trimming to that range.</p>
<h2>Sections &amp; takes</h2>
<table><tr><th>#</th><th>Section</th><th>Takes (source time)</th><th>Confidence</th></tr>
{''.join(rows)}</table>
<h2>Card mentions</h2>
<table><tr><th>Time</th><th>Quote</th><th>Card</th><th>Confidence</th><th>Image</th></tr>
{''.join(mention_rows) or '<tr><td colspan="5">none found</td></tr>'}</table>
{check_info}
</body></html>"""
    out = Path(path)
    out.write_text(doc, encoding="utf-8")
    return out
