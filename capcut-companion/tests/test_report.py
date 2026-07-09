from capcut_companion.draft import DraftResult
from capcut_companion.plan import CardMention
from capcut_companion.report import write_report


def test_report_contains_everything_reviewable(tmp_path, plan):
    plan.mentions[0].resolved_name = "Jinx"
    plan.mentions.append(
        CardMention(
            time=9.0,
            quote="maybe Ekko or Zed",
            card_name="Ekko",
            confidence="low",
            candidates=["Zed"],
            needs_human_pick=True,
        )
    )
    draft = DraftResult(
        draft_name="demo",
        draft_path=tmp_path / "demo",
        timeline_duration_s=6.0,
        overlay_count=1,
        skipped_overlays=["Ekko @ 9.0s (no image — see report)"],
    )
    out = write_report(tmp_path / "r.html", "/vid/rec.mp4", plan, draft, check_summary="all good")
    html = out.read_text(encoding="utf-8")

    assert "Intro" in html and "KEPT" in html and "cut" in html
    # recoverability: cut take source timestamps are listed
    assert "0:00.0" in html and "0:03.0" in html
    assert "needs human pick" in html
    assert "also possible: Zed" in html
    assert "Independent check" in html and "all good" in html
    assert "skipped" in html.lower() or "Skipped" in html


def test_report_escapes_html(tmp_path, plan):
    plan.sections[0].title = "<script>alert(1)</script>"
    out = write_report(tmp_path / "r.html", "/vid/rec.mp4", plan, None)
    html = out.read_text(encoding="utf-8")
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html


def test_report_without_draft_or_mentions(tmp_path, plan):
    plan.mentions.clear()
    out = write_report(tmp_path / "r.html", "/vid/rec.mp4", plan, None)
    assert "none found" in out.read_text(encoding="utf-8")
