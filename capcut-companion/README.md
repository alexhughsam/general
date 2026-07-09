# capcut-companion

Prepares your CapCut project from raw footage so editing becomes reviewing, not hunting:

1. **Transcribes** your continuous recording (faster-whisper, local).
2. **Finds sections and takes** — Claude reads the transcript, groups repeated attempts,
   and picks the take you'd keep (usually the last one, but judged on completeness and
   fluency, not position). Anything it's unsure about is flagged, never silently guessed.
3. **Finds Riftbound card mentions** — conversational references included ("so Jinx is
   insane here"), matched against Riot's official card gallery, images downloaded.
4. **Builds a brand-new CapCut draft**: kept takes back-to-back on the main track, card
   images already placed on an overlay track at the right moments (corner position,
   ~4 s hold, fade in/out — restyle freely in CapCut).
5. **Writes an HTML report** with every decision: kept/cut takes with source timestamps,
   every mention with its image, confidence flags, and "needs human pick" items.

**Safety guarantees:** the tool only ever *creates new* drafts — it never opens, edits, or
deletes an existing CapCut project, and your original footage is referenced in place,
untouched. Cut takes are never lost: they stay in the source file, and the report lists
their exact timestamps so any of them is one trim away from coming back.

## Install

```bash
pip install ./capcut-companion              # from this repo
pip install './capcut-companion[transcribe]'  # + faster-whisper for local transcription
```

Requirements: Python 3.10+, CapCut desktop (Windows or macOS). The take/card analysis
runs on the Claude API, so you need an Anthropic API key once:

```bash
# https://platform.claude.com -> API keys, then:
export ANTHROPIC_API_KEY=sk-ant-...        # or setx on Windows / add to your shell profile
```

## Use

```bash
# The whole pipeline: transcribe -> analyze -> new draft + report
capcut-companion process recording.mp4

# Re-run instantly from a saved transcript (skips transcription)
capcut-companion process recording.mp4 --transcript recording.transcript.json

# Add the independent verification pass (a second, adversarial model call that
# tries to find surviving repeats / missed cards in the finished plan)
capcut-companion process recording.mp4 --check

# See the analysis without touching CapCut at all
capcut-companion process recording.mp4 --dry-run
```

Then open CapCut — a draft named `recording-companion` is waiting with the rough cut done.

Useful knobs: `--draft-folder` (if autodetection can't find CapCut's drafts directory),
`--name`, `--overlay-seconds`, `--overlay-scale`, `--cards-json` (offline card list),
`--out-dir`. `capcut-companion check --transcript t.json --plan p.plan.json` re-runs the
verifier on a saved plan; `capcut-companion cards refresh` refreshes the card catalog.

## Verifying it on your machine (the done-bar)

This was built against `FABLE_PROMPT.md` in the repo root. Two of its three checks ran
during development (plan consistency + the adversarial checker); the third needs your
real setup, since CapCut can't run where this was built:

1. Run `capcut-companion process <your real recording> --check` on your machine.
2. Open the draft in your CapCut version: confirm it opens cleanly, cuts land where the
   report says, and export works.
3. Hand-label one recording (section boundaries + which take you'd keep) and compare —
   the target is agreement on ≥ 9 of 10 sections, with disagreements flagged as
   low-confidence rather than silent.

## How it decides (and why there are no keyword lists)

Take boundaries and card mentions are fuzzy language problems, so both are described in
prompts (`capcut_companion/llm.py`) and reasoned over by `claude-opus-4-8` with structured
output. The code only does deterministic work: timeline math, draft JSON, image lookup of
the model's chosen card name against the catalog. To change *behavior* (e.g. "treat outros
filmed twice as one section"), edit the prompt text, not code.

## Development

```bash
pip install -e './capcut-companion[dev]'
python -m pytest capcut-companion/tests -q
```

Tests fake the model boundary and the network; draft-building tests generate real media
and assert on the actual `draft_content.json` CapCut reads.
