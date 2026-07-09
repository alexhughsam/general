# CapCut workflow optimization

Goal: speed up two slow parts of a CapCut edit — (1) finding the best take among repeated takes filmed in one continuous recording, and (2) finding every Riftbound card mention and placing the right card image on the timeline.

**The recommendation: keep CapCut, build a companion tool.** Don't build into OpenCut.

**The tool is built:** [`capcut-companion/`](capcut-companion/) — install it, set an
Anthropic API key, run `capcut-companion process recording.mp4`, and open CapCut to a
draft with the bad takes already cut and card images already placed. See its
[README](capcut-companion/README.md) for setup and the verification checklist.

[`FABLE_PROMPT.md`](FABLE_PROMPT.md) is the prompt it was built from (kept for reference
and future iterations).

## Why this shape, and not OpenCut

- **CapCut is already scriptable from the outside.** CapCut desktop stores each project as a plain-JSON `draft_content.json` on disk, and an ecosystem of tools reads and writes it: [pyJianYingDraft](https://github.com/GuanYixuan/pyJianYingDraft) and its CapCut port [pyCapCut](https://github.com/GuanYixuan/pyCapCut) generate full drafts (clips, cuts, image/text overlays with timing), and [capcut-cli](https://github.com/renezander030/capcut-cli) edits existing projects and was tested against CapCut 9.x as recently as May 2026. So a tool can do the rough cut *before* you ever open CapCut, and you keep your familiar editor for the finishing pass. One caveat to verify first: the Chinese sibling app JianYing encrypts drafts from v6.0+, while international CapCut drafts remain plain JSON.
- **OpenCut isn't a viable base for this.** [OpenCut](https://github.com/opencut-app/opencut) has momentum (~48k stars) but is currently being rewritten from the ground up, isn't feature-complete versus CapCut, and building take-detection into it means also adopting a young editor as your daily driver. Wrong foundation for a weekly workflow.
- **The transcript is the cheap backbone.** [WhisperX](https://github.com/m-bain/whisperX) transcribes with word-level timestamps at ~70× realtime. There's no off-the-shelf "keep the best take" tool — silence cutters like TimeBolt/Recut exist, but repeated-take detection is a language problem, which is why the prompt tells Fable to let a model reason over the transcript rather than hard-code heuristics.
- **Riftbound card data is solved.** Official [card gallery](https://playriftbound.com/en-us/card-gallery/), the [Scrydex Riftbound API](https://scrydex.com/docs/riftbound/cards) (images in multiple resolutions, searchable), [riftbound-api.com](https://riftbound-api.com/), and community datasets/sites like [riftbound.gg](https://riftbound.gg/). Card mentions in speech map to this list via fuzzy matching.

## How the prompt applies the Fable guide

- **Goal, not steps** — it describes the finished workflow ("I open CapCut and the rough cut is done") and lists the verified facts as starting points Fable may discard.
- **House rules** — never touch the original draft, never silently delete a take, no hard-coded language heuristics, local-first, budget instead of permission-asking.
- **A hard bar, graded by a fresh agent** — the builder never grades itself; a fresh-context checker attacks the real opened CapCut project, a hand-labeled ground-truth recording (≥9/10 sections keep the right take), and the card overlays (zero wrong cards).
- **Loop until the bar holds** — build → checker attacks → close the biggest gap → repeat, with a progress doc you can watch from your phone.
- **Plan up front, then run** — it's a foundation used weekly, so Fable asks everything in one batch (OS, CapCut version, draft folder, a sample recording, overlay style) before writing code.
