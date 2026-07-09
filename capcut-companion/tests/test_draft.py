import json

import pytest

from capcut_companion.config import OverlayStyle
from capcut_companion.draft import MAIN_TRACK, OVERLAY_TRACK, build_draft
from capcut_companion.plan import CardMention


@pytest.fixture()
def draft_folder(tmp_path):
    d = tmp_path / "drafts"
    d.mkdir()
    return d


def _load_content(draft_folder, name):
    return json.loads((draft_folder / name / "draft_content.json").read_text(encoding="utf-8"))


def _track(data, name):
    return next(t for t in data["tracks"] if t.get("name") == name)


US = 1_000_000


class TestBuildDraft:
    def test_kept_takes_become_contiguous_timeline(self, media_dir, draft_folder, plan):
        result = build_draft(
            media_dir / "recording.mp4", plan, draft_folder, "t1", OverlayStyle(fade=False)
        )
        data = _load_content(draft_folder, "t1")
        main = _track(data, MAIN_TRACK)
        assert len(main["segments"]) == 3

        # timeline is gapless and in order; sources match the kept takes
        expected = [(3.5, 6.0), (7.0, 10.0), (10.5, 12.0)]
        elapsed = 0
        for seg, (src_start, src_end) in zip(main["segments"], expected):
            length = round((src_end - src_start) * US)
            assert seg["target_timerange"]["start"] == pytest.approx(elapsed, abs=2)
            assert seg["target_timerange"]["duration"] == pytest.approx(length, abs=2)
            assert seg["source_timerange"]["start"] == pytest.approx(src_start * US, abs=2)
            elapsed += length
        assert result.timeline_duration_s == pytest.approx(7.0)

    def test_overlay_placed_at_mapped_time(self, media_dir, draft_folder, plan):
        plan.mentions[0].image_path = str(media_dir / "jinx.png")
        build_draft(media_dir / "recording.mp4", plan, draft_folder, "t2", OverlayStyle())
        data = _load_content(draft_folder, "t2")
        overlay = _track(data, OVERLAY_TRACK)
        assert len(overlay["segments"]) == 1
        # mention at source 8.0s -> timeline 3.5s; the 4s hold is clamped to the
        # 3.5s of timeline remaining so the card never floats over black
        assert overlay["segments"][0]["target_timerange"]["start"] == pytest.approx(3.5 * US, abs=2)
        assert overlay["segments"][0]["target_timerange"]["duration"] == pytest.approx(3.5 * US, abs=2)

    def test_mention_without_image_is_skipped_and_reported(self, media_dir, draft_folder, plan):
        result = build_draft(
            media_dir / "recording.mp4", plan, draft_folder, "t3", OverlayStyle()
        )
        assert result.overlay_count == 0
        assert any("no image" in s for s in result.skipped_overlays)

    def test_mention_after_all_kept_footage_is_skipped(self, media_dir, draft_folder, plan):
        plan.mentions.append(
            CardMention(time=500.0, quote="q", card_name="Teemo", image_path=str(media_dir / "teemo.png"))
        )
        result = build_draft(media_dir / "recording.mp4", plan, draft_folder, "t4", OverlayStyle())
        assert any("after all kept footage" in s for s in result.skipped_overlays)

    def test_clustered_mentions_start_on_time_and_truncate_previous(
        self, media_dir, draft_folder, plan
    ):
        # Two mentions 1.5s apart with a 4s hold: the first overlay must be cut
        # short when the second card appears — the second must NOT drift late.
        plan.mentions[0].image_path = str(media_dir / "jinx.png")  # source 8.0 -> timeline 3.5
        plan.mentions.append(
            CardMention(time=9.5, quote="q", card_name="Teemo", image_path=str(media_dir / "teemo.png"))
        )  # source 9.5 -> timeline 5.0
        build_draft(media_dir / "recording.mp4", plan, draft_folder, "t5", OverlayStyle(duration_s=4.0))
        data = _load_content(draft_folder, "t5")
        segs = _track(data, OVERLAY_TRACK)["segments"]
        assert len(segs) == 2
        assert segs[0]["target_timerange"]["start"] == pytest.approx(3.5 * US, abs=2)
        assert segs[0]["target_timerange"]["duration"] == pytest.approx(1.5 * US, abs=2)  # truncated
        assert segs[1]["target_timerange"]["start"] == pytest.approx(5.0 * US, abs=2)  # exactly on time

    def test_every_overlay_within_one_second_of_its_mention(self, media_dir, draft_folder, plan):
        # Three mentions clustered within 0.6s of source time: the done-bar allows
        # at most 1s of drift; anything that can't fit is skipped, not mistimed.
        from capcut_companion.plan import map_source_to_timeline

        plan.mentions[0].image_path = str(media_dir / "jinx.png")
        for t in (8.3, 8.6):
            plan.mentions.append(
                CardMention(time=t, quote="q", card_name="Teemo", image_path=str(media_dir / "teemo.png"))
            )
        result = build_draft(
            media_dir / "recording.mp4", plan, draft_folder, "t5b", OverlayStyle(duration_s=4.0)
        )
        data = _load_content(draft_folder, "t5b")
        segs = _track(data, OVERLAY_TRACK)["segments"]
        ideal = sorted(map_source_to_timeline(m.time, plan.kept_ranges) for m in plan.mentions)
        assert result.overlay_count + len(
            [s for s in result.skipped_overlays if "simultaneous" in s or "flash" in s]
        ) == 3
        for seg, t in zip(segs, ideal):
            assert seg["target_timerange"]["start"] - t * US <= 1 * US

    def test_needs_human_pick_mention_is_never_placed(self, media_dir, draft_folder, plan):
        plan.mentions[0].image_path = str(media_dir / "jinx.png")
        plan.mentions[0].needs_human_pick = True
        result = build_draft(media_dir / "recording.mp4", plan, draft_folder, "t5c", OverlayStyle())
        assert result.overlay_count == 0
        assert any("needs human pick" in s for s in result.skipped_overlays)

    def test_refuses_to_overwrite_existing_draft(self, media_dir, draft_folder, plan):
        build_draft(media_dir / "recording.mp4", plan, draft_folder, "t6", OverlayStyle())
        with pytest.raises(SystemExit, match="never\\s+overwrites"):
            build_draft(media_dir / "recording.mp4", plan, draft_folder, "t6", OverlayStyle())
        # --force replaces a draft carrying the companion marker
        build_draft(
            media_dir / "recording.mp4", plan, draft_folder, "t6", OverlayStyle(), allow_replace=True
        )

    def test_force_never_destroys_a_draft_the_tool_did_not_create(
        self, media_dir, draft_folder, plan
    ):
        precious = draft_folder / "my-video"
        precious.mkdir()
        (precious / "draft_content.json").write_text('{"precious": true}', encoding="utf-8")
        with pytest.raises(SystemExit, match="not created by"):
            build_draft(
                media_dir / "recording.mp4", plan, draft_folder, "my-video", OverlayStyle(),
                allow_replace=True,
            )
        assert json.loads((precious / "draft_content.json").read_text(encoding="utf-8")) == {
            "precious": True
        }

    def test_high_precision_timestamps_never_overlap(self, media_dir, draft_folder):
        # Full-precision float boundaries used to trip pycapcut's SegmentOverlap
        # via independent rounding; integer-µs accumulation must not.
        from capcut_companion.plan import plan_from_json

        sections = []
        t = 0.0
        for i in range(6):
            start = t + 0.123456789 * (i + 1) / 7
            end = start + 1.7654321987
            sections.append(
                {
                    "title": f"s{i}",
                    "takes": [{"start": start, "end": end, "note": ""}],
                    "best_take": 0,
                    "confidence": "high",
                    "reasoning": "",
                }
            )
            t = end + 0.0000001
        plan = plan_from_json({"sections": sections, "card_mentions": []})
        build_draft(media_dir / "recording.mp4", plan, draft_folder, "t9", OverlayStyle())

    def test_take_clamped_to_source_duration(self, media_dir, draft_folder, analysis_dict):
        from capcut_companion.plan import plan_from_json

        analysis_dict["sections"][2]["takes"][0]["end"] = 13.5  # video is 12s
        plan = plan_from_json(analysis_dict)
        result = build_draft(media_dir / "recording.mp4", plan, draft_folder, "t7", OverlayStyle())
        assert result.timeline_duration_s <= 12.0

    def test_draft_uses_source_resolution(self, media_dir, draft_folder, plan):
        build_draft(media_dir / "recording.mp4", plan, draft_folder, "t8", OverlayStyle())
        data = _load_content(draft_folder, "t8")
        assert data["canvas_config"]["width"] == 640
        assert data["canvas_config"]["height"] == 360
