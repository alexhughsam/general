"""End-to-end CLI test with the LLM and card network faked out."""

import json

import pytest

import capcut_companion.cli as cli
from capcut_companion.cards import Card, CardCatalog


@pytest.fixture()
def fake_environment(monkeypatch, tmp_path, media_dir, analysis_dict, fake_llm_factory):
    """process-ready world: transcript on disk, canned LLM, offline card catalog."""
    transcript_path = tmp_path / "t.json"
    transcript_path.write_text(
        json.dumps(
            {
                "segments": [
                    {"start": 0.0, "end": 3.0, "text": "hey everyone... ugh, again"},
                    {"start": 3.5, "end": 6.0, "text": "hey everyone welcome, today: Jinx"},
                    {"start": 7.0, "end": 10.0, "text": "the first card is Jinx, insane in aggro"},
                    {"start": 10.5, "end": 12.0, "text": "thanks for watching"},
                ]
            }
        ),
        encoding="utf-8",
    )

    llm = fake_llm_factory(
        analysis_dict,
        {"passes": True, "problems": [], "summary": "checker: plan holds up"},
    )
    monkeypatch.setattr(cli, "ClaudeJSON", lambda model: llm)

    jinx_png = media_dir / "jinx.png"

    class OfflineCatalog(CardCatalog):
        def image_path(self, card, session=None):
            return jinx_png

    catalog = OfflineCatalog(
        [Card(name="Jinx", image_url="https://img.example/jinx.png")], tmp_path / "cache"
    )
    monkeypatch.setattr(cli, "load_catalog", lambda *a, **k: catalog)

    drafts = tmp_path / "drafts"
    drafts.mkdir()
    return {
        "transcript": transcript_path,
        "drafts": drafts,
        "out": tmp_path / "out",
        "video": media_dir / "recording.mp4",
        "llm": llm,
    }


def test_process_end_to_end(fake_environment):
    env = fake_environment
    rc = cli.main(
        [
            "process",
            str(env["video"]),
            "--transcript", str(env["transcript"]),
            "--draft-folder", str(env["drafts"]),
            "--out-dir", str(env["out"]),
            "--name", "e2e",
            "--check",
            "--no-open",
        ]
    )
    assert rc == 0

    content = json.loads((env["drafts"] / "e2e" / "draft_content.json").read_text(encoding="utf-8"))
    named = {t.get("name"): len(t["segments"]) for t in content["tracks"]}
    assert named["companion main"] == 3
    assert named["companion cards"] == 1

    plan = json.loads((env["out"] / "recording.plan.json").read_text(encoding="utf-8"))
    assert plan["sections"][0]["best_take"] == 1

    report = (env["out"] / "recording.report.html").read_text(encoding="utf-8")
    assert "checker: plan holds up" in report

    # both LLM passes ran: analysis + adversarial check
    assert len(env["llm"].calls) == 2


def test_process_dry_run_creates_no_draft(fake_environment):
    env = fake_environment
    rc = cli.main(
        [
            "process",
            str(env["video"]),
            "--transcript", str(env["transcript"]),
            "--draft-folder", str(env["drafts"]),
            "--out-dir", str(env["out"]),
            "--dry-run",
            "--no-open",
        ]
    )
    assert rc == 0
    assert not (env["drafts"] / "recording-companion").exists()
    assert (env["out"] / "recording.report.html").exists()


def test_process_rejects_inconsistent_plan(fake_environment, monkeypatch, analysis_dict, fake_llm_factory):
    env = fake_environment
    analysis_dict["sections"][0]["best_take"] = 9  # invalid
    monkeypatch.setattr(cli, "ClaudeJSON", lambda model: fake_llm_factory(analysis_dict))
    with pytest.raises(SystemExit, match="inconsistent plan"):
        cli.main(
            [
                "process",
                str(env["video"]),
                "--transcript", str(env["transcript"]),
                "--draft-folder", str(env["drafts"]),
                "--out-dir", str(env["out"]),
                "--no-open",
            ]
        )
    assert not (env["drafts"] / "recording-companion").exists()


def test_process_rejects_empty_plan(fake_environment, monkeypatch, fake_llm_factory):
    env = fake_environment
    monkeypatch.setattr(
        cli, "ClaudeJSON", lambda model: fake_llm_factory({"sections": [], "card_mentions": []})
    )
    with pytest.raises(SystemExit, match="inconsistent plan"):
        cli.main(
            [
                "process",
                str(env["video"]),
                "--transcript", str(env["transcript"]),
                "--draft-folder", str(env["drafts"]),
                "--out-dir", str(env["out"]),
                "--no-open",
            ]
        )
    assert not (env["drafts"] / "recording-companion").exists()


def test_check_command_exit_codes(fake_environment, monkeypatch, fake_llm_factory, plan, tmp_path):
    env = fake_environment
    plan_path = tmp_path / "p.json"
    plan.save(plan_path)

    monkeypatch.setattr(
        cli, "ClaudeJSON", lambda model: fake_llm_factory({"passes": True, "problems": [], "summary": "ok"})
    )
    rc = cli.main(["check", "--transcript", str(env["transcript"]), "--plan", str(plan_path)])
    assert rc == 0

    monkeypatch.setattr(
        cli,
        "ClaudeJSON",
        lambda model: fake_llm_factory(
            {
                "passes": False,
                "problems": [
                    {"kind": "wrong_card", "detail": "d", "evidence_quote": "e", "approx_time": 1.0}
                ],
                "summary": "bad",
            }
        ),
    )
    rc = cli.main(["check", "--transcript", str(env["transcript"]), "--plan", str(plan_path)])
    assert rc == 1
