import json

from capcut_companion.plan import (
    load_plan,
    map_source_to_timeline,
    plan_from_json,
)

KEPT = [(3.5, 6.0), (7.0, 10.0), (10.5, 12.0)]


class TestMapSourceToTimeline:
    def test_inside_first_kept_range(self):
        assert map_source_to_timeline(4.5, KEPT) == 1.0

    def test_inside_later_kept_range(self):
        # 8.0 is 1.0s into the second range; first range contributed 2.5s
        assert map_source_to_timeline(8.0, KEPT) == 3.5

    def test_before_all_kept_snaps_to_zero(self):
        assert map_source_to_timeline(1.0, KEPT) == 0.0

    def test_in_gap_snaps_to_next_segment_start(self):
        # 6.5 falls between ranges 1 and 2 -> start of range 2 on the timeline (2.5)
        assert map_source_to_timeline(6.5, KEPT) == 2.5

    def test_after_all_kept_returns_none(self):
        assert map_source_to_timeline(13.0, KEPT) is None

    def test_range_boundaries(self):
        assert map_source_to_timeline(3.5, KEPT) == 0.0
        assert map_source_to_timeline(6.0, KEPT) == 2.5  # end maps to cumulative length

    def test_empty_ranges(self):
        assert map_source_to_timeline(1.0, []) is None


class TestValidate:
    def test_valid_plan(self, plan):
        assert plan.validate(duration=12.0) == []

    def test_best_take_out_of_range(self, analysis_dict):
        analysis_dict["sections"][0]["best_take"] = 5
        problems = plan_from_json(analysis_dict).validate(12.0)
        assert any("out of range" in p for p in problems)

    def test_take_past_recording_end(self, analysis_dict):
        analysis_dict["sections"][2]["takes"][0]["end"] = 99.0
        problems = plan_from_json(analysis_dict).validate(12.0)
        assert any("past the recording" in p for p in problems)

    def test_inverted_take(self, analysis_dict):
        analysis_dict["sections"][0]["takes"][0]["end"] = -1.0
        problems = plan_from_json(analysis_dict).validate(12.0)
        assert any("<= start" in p for p in problems)

    def test_overlapping_kept_takes(self, analysis_dict):
        analysis_dict["sections"][1]["takes"][0]["start"] = 5.0  # overlaps kept intro (3.5-6.0)
        problems = plan_from_json(analysis_dict).validate(12.0)
        assert any("overlap" in p for p in problems)

    def test_section_with_no_takes(self, analysis_dict):
        analysis_dict["sections"][0]["takes"] = []
        problems = plan_from_json(analysis_dict).validate(12.0)
        assert any("no takes" in p for p in problems)

    def test_empty_plan_is_rejected(self):
        problems = plan_from_json({"sections": [], "card_mentions": []}).validate(12.0)
        assert any("discard the whole recording" in p for p in problems)

    def test_plan_keeping_no_footage_is_rejected(self, analysis_dict):
        for s in analysis_dict["sections"]:
            s["best_take"] = 99
        problems = plan_from_json(analysis_dict).validate(12.0)
        assert any("keeps no footage" in p for p in problems)


class TestRoundTrip:
    def test_save_and_load(self, plan, tmp_path):
        p = tmp_path / "plan.json"
        plan.save(p)
        loaded = load_plan(p)
        assert loaded.kept_ranges == plan.kept_ranges
        assert [m.card_name for m in loaded.mentions] == ["Jinx"]
        assert loaded.sections[0].cut_takes[0].start == 0.0

    def test_kept_ranges_sorted(self, analysis_dict):
        analysis_dict["sections"].reverse()
        plan = plan_from_json(analysis_dict)
        assert plan.kept_ranges == sorted(plan.kept_ranges)

    def test_json_is_serializable(self, plan):
        json.dumps(plan.to_json())
