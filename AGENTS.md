# Agent instructions

## Purpose

Central reference library for thePlotMargins directors (Narrative, Storyboard, Motion Animatic, QA). This repository
acquires and preprocesses reference videos once; director repositories consume them read-only and keep their own
analysis. Do not put director analysis here, and do not modify director repositories from here.

## Intake

- `REFERENCES.md` is the only manual intake file: one URL per line under **Intake**, optional note after ` — `.
- Never rewrite or remove a submitted URL. Aliases (share links, cross-posts) resolve to one reference ID in
  `catalog/references.json`; keep every alias in `source_urls`.
- Unknown information stays `unknown`. Never guess or fabricate metadata, metrics, transcripts or technical
  properties. Engagement numbers are dated snapshots; add a new snapshot, do not overwrite an older one.

## Acquisition and preprocessing

- Only authorized, publicly accessible content. No circumvention of access controls, logins, DRM or rate limits.
- Free, local tools by default (yt-dlp, FFmpeg, whisper.cpp, librosa). No paid API calls without explicit approval.
- Download only with `refs.py sync --allow-download`, and only when the user has asked for downloads.
- Reuse existing artifacts. Extra sampling (frames at a new rate, new contact sheets) goes through `refs.py sync`
  and is catalogued with provenance.
- Preserve imported transcripts byte for byte, with their timestamps and model version.

## Integrity

- Every asset has sha256, size and provenance in the catalog. Run `python3 scripts/refs.py verify` after changes.
- Writes go through temp files and atomic renames under `.locks/`. Do not edit `media/` by hand.
- Exact duplicates (same hash) are flagged in `duplicates`; possible alternate encodes are flagged, never silently
  merged or discarded.

## Migration and cleanup

- `catalog/migrations/*.json` is the reversible record. Never delete an original in a director repository until its
  central copy is verified and every reader of that path has moved to the library and passed prompt 002
  (`prompts/references/002-adopt-central-reference-library.md` in thePlotMarginsLab). Then delete only the exact verified files, one by one; no
  wildcard or recursive deletion. Never rewrite Git history.
- Rollback: `python3 scripts/refs.py rollback --manifest <manifest> --apply` copies a verified central file back to
  its exact original path.

## What to commit

Commit: `REFERENCES.md`, `catalog/`, `scripts/`, `tests/`, `docs/`, `README.md`, `AGENTS.md`, `CLAUDE.md`,
`.gitignore`.

Never commit: `.secrets/`, `media/`, video/audio/frame files, full source transcripts, `.venv/`, `.locks/`, caches.
Never print secrets. No commit, push, tag or release without the user's approval.

## Token efficiency and development discipline

Applies to all current and future work.

- The North Star is engaging, visually compelling videos, not perpetual system development. This library exists to
  serve that; it is not a product of its own.
- Reuse existing inventories, extracted knowledge, documentation and verified evidence (`catalog/`,
  `catalog/migrations/`, `docs/`). Avoid re-exploring the same files.
- Use deterministic scripts for mechanical validation, calculations, schema checks and manifest verification
  (`refs.py verify`, `refs.py rollback` without `--apply`, `tests/`).
- Delegate routine extraction, documentation and technical investigation to cheaper models where available. Reserve
  Opus for substantial creative reasoning, storytelling, art direction, complex problem-solving and meaningful quality
  judgments.
- Do not spawn several expensive subagents that research overlapping ground. Give each subagent only the files and
  information its task needs.
- Finish evaluations already running; do not start new experimental evaluation rounds automatically.
- Separate material defects from minor improvements and subjective preferences. Experimental baseline models need to
  be usable and reliable, not perfect.
- Keep existing production quality gates and safeguards (integrity checks, rollback mapping, no unapproved downloads,
  commits or deletions). Token efficiency is never an excuse for poor-quality output.
- Avoid unnecessary infrastructure changes, overengineering and speculative improvements.
