import json

import pytest

from capcut_companion.llm import (
    ANALYZE_SCHEMA,
    CHECK_SCHEMA,
    ClaudeJSON,
    analyze_transcript,
    check_plan,
)


class TestAnalyzeTranscript:
    def test_returns_plan_from_model_json(self, transcript, analysis_dict, fake_llm_factory):
        llm = fake_llm_factory(analysis_dict)
        plan = analyze_transcript(transcript, ["Jinx", "Teemo"], llm)
        assert len(plan.sections) == 3
        assert plan.sections[0].kept.start == 3.5
        assert plan.mentions[0].card_name == "Jinx"

    def test_prompt_carries_card_list_and_timestamps(self, transcript, analysis_dict, fake_llm_factory):
        llm = fake_llm_factory(analysis_dict)
        analyze_transcript(transcript, ["Jinx", "Teemo"], llm)
        system, user, schema = llm.calls[0]
        assert "Teemo" in user
        assert "[3.5-6.0]" in user
        assert schema is ANALYZE_SCHEMA
        # House rule: behavior lives in the prompt, not code — the prompt must
        # actually describe takes and card mentions.
        assert "TAKES" in system and "Riftbound" in system

    def test_prompt_demands_confidence_flags(self):
        # low-confidence flagging is a hard requirement, not a nicety
        from capcut_companion.llm import ANALYZE_SYSTEM

        assert "confidence" in ANALYZE_SYSTEM
        assert "never silently guess" in ANALYZE_SYSTEM


class TestCheckPlan:
    def test_parses_result(self, transcript, plan, fake_llm_factory):
        llm = fake_llm_factory(
            {
                "passes": False,
                "problems": [
                    {
                        "kind": "surviving_repeat",
                        "detail": "intro appears twice",
                        "evidence_quote": "hey everyone",
                        "approx_time": 4.0,
                    }
                ],
                "summary": "one problem",
            }
        )
        result = check_plan(transcript, plan, llm)
        assert not result.passes
        assert result.problems[0]["kind"] == "surviving_repeat"

    def test_checker_prompt_is_adversarial_and_sees_plan(self, transcript, plan, fake_llm_factory):
        llm = fake_llm_factory({"passes": True, "problems": [], "summary": "ok"})
        check_plan(transcript, plan, llm)
        system, user, schema = llm.calls[0]
        assert "adversarial" in system
        assert "keep 3.5s to 6.0s" in user
        assert schema is CHECK_SCHEMA


class _FakeBlock:
    type = "text"

    def __init__(self, text):
        self.text = text


class _FakeMessage:
    def __init__(self, stop_reason, payload=None):
        self.stop_reason = stop_reason
        self.content = [_FakeBlock(json.dumps(payload or {}))]


class _FakeStream:
    def __init__(self, message):
        self._message = message

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def get_final_message(self):
        return self._message


class _FakeClient:
    def __init__(self, message):
        outer = self

        class _Messages:
            def stream(self, **kwargs):
                outer.kwargs = kwargs
                return _FakeStream(message)

        self.messages = _Messages()


class TestClaudeJSON:
    def test_happy_path_parses_json(self):
        client = _FakeClient(_FakeMessage("end_turn", {"ok": True}))
        wrapper = ClaudeJSON(model="claude-opus-4-8", client=client)
        assert wrapper.complete_json("s", "u", {"type": "object"}) == {"ok": True}
        assert client.kwargs["output_config"]["format"]["type"] == "json_schema"
        assert client.kwargs["thinking"] == {"type": "adaptive"}

    def test_refusal_raises(self):
        client = _FakeClient(_FakeMessage("refusal"))
        with pytest.raises(RuntimeError, match="declined"):
            ClaudeJSON(client=client).complete_json("s", "u", {})

    def test_truncation_raises(self):
        client = _FakeClient(_FakeMessage("max_tokens"))
        with pytest.raises(RuntimeError, match="truncated"):
            ClaudeJSON(client=client).complete_json("s", "u", {})
