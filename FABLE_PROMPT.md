# Fable prompt — CapCut companion tool

> Fill in the three `[BRACKETED]` placeholders, then paste everything below the line into Fable.

---

# Goal

Build me a companion tool for my CapCut editing workflow that eliminates the two slowest parts of my edit. I want to keep editing in CapCut — the tool prepares my project before I open it; it does not replace my editor.

**How I film today:** one continuous recording per video. Within it I move through several sections, and I retry each section several times — multiple takes back to back. Usually (but not always) the last take of a section is the best. Today I scrub the whole timeline by ear to find take boundaries and delete the bad ones. Separately, I mention Riftbound cards (Riot's League of Legends TCG) throughout the video, and for every mention I have to notice it, find the right card image, and place it on screen at that moment.

**What I want instead:** I drop my raw recording into the tool, and when I open CapCut the rough cut is already done — bad takes removed (or clearly marked for one-click removal, whichever survives real review in CapCut better) and every card mention has the correct card image already on the timeline at the right moment, styled consistently. My job becomes reviewing, not hunting.

# Verified starting points (use them or beat them)

- CapCut desktop projects are plain-JSON `draft_content.json` files that third-party tools read and write today: `pyCapCut` / `pyJianYingDraft` (GuanYixuan) and `capcut-cli` (renezander030; tested with CapCut 9.x as of May 2026). Caveat: the Chinese JianYing 6.0+ encrypts drafts — verify against MY installed CapCut version before building on this.
- WhisperX produces word-level timestamps at roughly 70× realtime, so a timed transcript of a long recording is cheap.
- Riftbound card names and images are fetchable: the official gallery at playriftbound.com, the Scrydex Riftbound API (images in several resolutions, searchable), riftbound-api.com, community datasets on GitHub, and riftbound.gg. Riot's fan-content and digital-tools policies apply.

These are facts, not instructions. If you find a better route to the goal, take it.

# House rules

1. I keep editing in CapCut. Nothing you build may require a different editor, and it must never corrupt a project irreversibly — always write to a copy of the draft and leave the original untouched.
2. Don't hard-code linguistic special cases for detecting takes or card mentions (no regexes for "okay, again", no exact-string card matching). Takes and mentions are fuzzy language problems: describe the behavior in a prompt and let a model reason over the transcript. Deterministic code is for deterministic things — timestamps, file formats, image placement.
3. Never discard content silently. Any take the tool cuts must be recoverable in one step (disabled on the timeline, parked on a scrap track, or listed with timestamps in a report), because "usually the last take is best" means sometimes it isn't.
4. Prefer boring, local, inspectable: a CLI or tiny app I run against a file. No cloud service, no accounts, no background daemons.
5. My API keys live at [WHERE YOUR KEYS LIVE, e.g. ~/.config/capcut-companion/.env]. You have a budget of [$X] for model/API calls while building and testing — spend it without asking, and come back only if you'd exceed it.

# Definition of done — the bar

You are done only when a fresh-context checker agent — never the one that built the thing — fails to break the tool on all three checks below, run against my real recording, not synthetic audio:

1. **The draft is real.** The generated project opens in my installed CapCut version with no errors, every cut lands where the tool's report says it lands, and the project exports. The checker judges the actually-opened project, not the JSON.
2. **Takes.** The checker reads the full transcript independently and tries to prove either that a repeated take survived into the kept cut, or that a kept "best take" was wrongly cut. I will hand-label one recording (section boundaries + which take I'd keep) as ground truth: the tool must find every section boundary and match my keep-choice in at least 9 of 10 sections, and anywhere it's unsure it must flag "low confidence" instead of failing silently.
3. **Cards.** The checker independently lists every card mention in the transcript — using the full Riftbound card-name list, and catching partial or casual references (I might just say "Jinx") — and tries to find one mention with a missing, wrong, or mistimed (>1s off) overlay. Zero wrong cards allowed. Misses are acceptable only where the mention is genuinely ambiguous, and those must land in the report as "needs human pick" with candidate images attached.

Loop against this bar: build, let the checker attack it, close the biggest gap it finds, go again. You don't get to decide it's finished — the checker running clean and me signing off does.

# Before you write any code

This is a foundation I'll use every week, so plan first. Ask me everything you're unsure about in one batch up front — at minimum: my OS and exact CapCut version, where my draft folder lives, a sample raw recording to develop against, how I actually say card names out loud, and what the card overlays should look like (I'll give you one screenshot of the style I want). Once the plan is settled, run without stopping. Keep a progress doc updated as you work — findings, screenshots of generated timelines, current gap — so I can glance at it from my phone and drop comments to steer you.
