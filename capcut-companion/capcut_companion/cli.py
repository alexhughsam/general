"""Command-line interface.

    capcut-companion process video.mp4          # transcript -> analysis -> draft + report
    capcut-companion transcribe video.mp4       # just produce transcript.json
    capcut-companion check --transcript t.json --plan plan.json   # independent verification
    capcut-companion cards refresh              # refresh the Riftbound catalog cache
"""

from __future__ import annotations

import argparse
import json
import sys
import webbrowser
from pathlib import Path

from .cards import load_catalog, resolve_mentions
from .config import DEFAULT_MODEL, Config, OverlayStyle
from .llm import ClaudeJSON, analyze_transcript, check_plan
from .plan import load_plan
from .report import write_report
from .transcript import Transcript, load_transcript


def _get_transcript(args) -> Transcript:
    if getattr(args, "transcript", None):
        return load_transcript(args.transcript)
    if not getattr(args, "video", None):
        raise SystemExit("Provide a video file or --transcript.")
    from .transcribe import transcribe

    print(f"Transcribing {args.video} (this can take a while on first run)...")
    return transcribe(args.video, model_size=args.whisper_model)


def cmd_process(args) -> int:
    config = Config(
        model=args.model,
        draft_folder=Path(args.draft_folder) if args.draft_folder else None,
        overlay=OverlayStyle(
            duration_s=args.overlay_seconds,
            scale=args.overlay_scale,
        ),
    )
    video = Path(args.video)
    if not video.exists():
        raise SystemExit(f"Video not found: {video}")
    draft_folder = config.resolve_draft_folder()
    out_dir = Path(args.out_dir) if args.out_dir else video.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    name = args.name or f"{video.stem}-companion"

    transcript = _get_transcript(args)
    transcript_path = out_dir / f"{video.stem}.transcript.json"
    if not getattr(args, "transcript", None):
        transcript.save(transcript_path)
        print(f"Transcript saved to {transcript_path}")

    catalog = load_catalog(config.cache_dir, cards_json=args.cards_json)
    print(f"Card catalog: {len(catalog.names)} unique cards")

    print(f"Analyzing transcript with {config.model}...")
    llm = ClaudeJSON(model=config.model)
    plan = analyze_transcript(transcript, catalog.names, llm)

    problems = plan.validate(transcript.duration)
    if problems:
        print("Plan sanity problems (fix or re-run):")
        for p in problems:
            print(f"  - {p}")
        raise SystemExit("Refusing to build a draft from an inconsistent plan.")

    resolve_mentions(plan.mentions, catalog)
    plan_path = out_dir / f"{video.stem}.plan.json"
    plan.save(plan_path)
    print(f"Plan saved to {plan_path}")

    n_takes = sum(len(s.takes) for s in plan.sections)
    print(
        f"Found {len(plan.sections)} sections / {n_takes} takes; "
        f"keeping {len(plan.sections)}, cutting {n_takes - len(plan.sections)}. "
        f"{len(plan.mentions)} card mentions."
    )

    check_summary = None
    if args.check:
        print("Running independent verification pass...")
        result = check_plan(transcript, plan, ClaudeJSON(model=config.model))
        check_summary = result.summary
        if not result.passes:
            print("Checker found problems:")
            for p in result.problems:
                print(f"  - [{p['kind']}] {p['detail']} (~{p['approx_time']:.0f}s)")

    draft = None
    if args.dry_run:
        print("--dry-run: skipping draft creation.")
    else:
        from .draft import build_draft

        draft = build_draft(
            video, plan, draft_folder, name, config.overlay, allow_replace=args.force
        )
        print(f"CapCut draft created: {draft.draft_path}")
        for s in draft.skipped_overlays:
            print(f"  skipped overlay: {s}")

    report_path = out_dir / f"{video.stem}.report.html"
    write_report(report_path, str(video), plan, draft, check_summary)
    print(f"Report: {report_path}")
    if not args.no_open:
        webbrowser.open(report_path.as_uri())
    return 0


def cmd_transcribe(args) -> int:
    transcript = _get_transcript(args)
    out = Path(args.output or Path(args.video).with_suffix(".transcript.json"))
    transcript.save(out)
    print(f"Transcript saved to {out}")
    return 0


def cmd_check(args) -> int:
    transcript = _get_transcript(args)
    plan = load_plan(args.plan)
    result = check_plan(transcript, plan, ClaudeJSON(model=args.model))
    print(result.summary)
    for p in result.problems:
        print(f"- [{p['kind']}] {p['detail']}")
        print(f"  evidence: “{p['evidence_quote']}” (~{p['approx_time']:.0f}s)")
    return 0 if result.passes else 1


def cmd_cards(args) -> int:
    config = Config()
    catalog = load_catalog(config.cache_dir, refresh=(args.action == "refresh"))
    print(f"{len(catalog.cards)} printings / {len(catalog.names)} unique card names cached.")
    return 0


def _add_transcript_args(p, video_required: bool) -> None:
    if video_required:
        p.add_argument("video", help="the raw recording (one continuous file)")
    else:
        p.add_argument("video", nargs="?", help="the raw recording")
    p.add_argument("--transcript", help="use an existing transcript JSON instead of transcribing")
    p.add_argument("--whisper-model", default="large-v3", help="faster-whisper model size")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="capcut-companion",
        description="Prepare a CapCut project from raw footage: cut repeated takes, overlay Riftbound cards.",
    )
    parser.add_argument("--model", default=DEFAULT_MODEL, help="Claude model for analysis")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("process", help="full pipeline: transcript -> analysis -> draft + report")
    _add_transcript_args(p, video_required=True)
    p.add_argument("--draft-folder", help="CapCut drafts directory (autodetected if omitted)")
    p.add_argument("--name", help="name for the new CapCut draft (default: <video>-companion)")
    p.add_argument("--out-dir", help="where to write transcript/plan/report (default: next to video)")
    p.add_argument("--cards-json", help="use a local card list instead of fetching Riot's gallery")
    p.add_argument("--overlay-seconds", type=float, default=4.0, help="card overlay hold time")
    p.add_argument("--overlay-scale", type=float, default=0.35, help="card overlay size (0-1)")
    p.add_argument("--check", action="store_true", help="run the independent verification pass too")
    p.add_argument("--dry-run", action="store_true", help="analyze and report only; create no draft")
    p.add_argument("--force", action="store_true", help="replace an existing draft with the same name")
    p.add_argument("--no-open", action="store_true", help="don't open the report in a browser")
    p.set_defaults(func=cmd_process)

    p = sub.add_parser("transcribe", help="produce a transcript JSON only")
    _add_transcript_args(p, video_required=True)
    p.add_argument("-o", "--output", help="output path (default: <video>.transcript.json)")
    p.set_defaults(func=cmd_transcribe)

    p = sub.add_parser("check", help="independently verify a saved plan against the transcript")
    _add_transcript_args(p, video_required=False)
    p.add_argument("--plan", required=True, help="plan JSON produced by 'process'")
    p.set_defaults(func=cmd_check)

    p = sub.add_parser("cards", help="manage the Riftbound card catalog cache")
    p.add_argument("action", choices=["refresh", "status"])
    p.set_defaults(func=cmd_cards)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
