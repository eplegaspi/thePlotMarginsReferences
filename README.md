# The Plot Margins Laboratory

Give local Codex a collection, a target engine and the destination Studio checkout. The [Laboratory workflow](.agents/skills/creative-model-laboratory/SKILL.md) studies the creative choices across stories, develops a reusable formula, adapts it to production roles and tests it on a different premise.

> Study the ridiculous-story collection. Use Blender. Build an original creative-model candidate for thePlotMarginsStudio and inspect thePlotMargins3D for Blender integration. Follow the Laboratory workflow and keep output local.

For a measurement-only first pass run `.venv/bin/python scripts/laboratory.py --collection ridiculous-story`. This creates an engine-independent study. Inspect the evidence before adapting the result. [Command reference](docs/laboratory.md)

## Reference library

Use [INBOX.md](INBOX.md) for URLs, files and directories, one per line under **Intake**. Both workflows use this queue. [LIBRARY.md](LIBRARY.md) keeps successful URL lines and their notes. Successful local paths leave the queue. The original files stay in place. Failed entries remain available for retry.

## Start here

Install Python 3.10+, FFmpeg and ffprobe, then prepare the environment once.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip install yt-dlp pywhispercpp librosa
```

| Skill | Root command | Result |
| --- | --- | --- |
| [complete-analysis](.claude/skills/complete-analysis/SKILL.md) | `.venv/bin/python analysis.py` | One consolidated PDF for the selected batch |
| [extract-transcript](.claude/skills/extract-transcript/SKILL.md) | `.venv/bin/python extract-narration.py` | Plain-text captions or narration |

Add `--allow-download` to either command for authorized downloads of missing URL media.
Use `--require-formula` for a script formula and `--codex-fallback` only when unresolved passages warrant external review.
The default path runs locally. See [workflow details](docs/workflows.md) for mixed batches, optional semantic review and recovery.

## Report generation

Each run creates one illustrated PDF under `research/collections/<collection-or-batch-key>/analysis.pdf`.
The batch key is based on the selected paths. A successful rerun replaces that selection’s report atomically.
A failed analysis keeps the previous report and queue intact. No individual PDFs, shot logs or beat files are published.

The report compares average, median and quartiles for editing, color and speech. Each video has equal weight for cut frequency and palette shares. Shot duration pools all estimated shots. The cut detector combines a 12% change threshold with a local spike test. Use `--threshold` to adjust sensitivity. Movement and flashes can produce false positives, and gradual edits may be missed.

### Narration rhythm

The PDF reports aggregate pacing separately from narration extraction. Existing catalog transcripts
are verified and reused. For a standalone `clip.mp4`, provide an optional sibling `clip.json`
with a `words` array of objects containing `text`, `start` and `end` in seconds.
The root workflow can prepare missing transcripts locally. A pause of at least 0.35 seconds separates phrases
(adjust with `--pause 0.5`). The report summarizes word rate, pause lengths and proximity to cuts.
The PDF excludes transcript text and individual intervals. Untimed captions can inform language patterns but cannot supply speech timing. The report identifies missing coverage.

## Layout

| Path | In Git | Purpose |
| --- | --- | --- |
| `INBOX.md` | yes | Pending submissions, one URL or path per line under **Intake** |
| `LIBRARY.md` | yes | Processed submissions with original URLs and notes |
| `catalog/references.json` | yes | One record per reference: IDs, URL aliases, metadata, dated engagement snapshots, assets with sha256/size/technical properties and provenance |
| `catalog/migrations/` | yes | Migration manifests (old path → new ID/path, hashes, cleanup status) |
| `media/<reference-id>/` | **no** | `video.*`, `audio.wav`, `transcript.json`, `frames-<fps>/`, `contact-sheet-<fps>.jpg` |
| `scripts/reflib.py` | yes | Read-only lookup module for consumers (standard library only) |
| `scripts/refs.py` | yes | Operations CLI |
| `scripts/migrate_directors.py` | yes | Legacy import utility |
| `tests/` | yes | `python3 -m unittest discover -s tests -v` |
| `docs/` | yes | Consumer contract, migration record |
| `.secrets/` | **no** | Local credentials; never read by these tools |

### What is in Git and what is local

Git holds the catalog, scripts and docs. Media (video, audio, frames, contact sheets) and full source transcripts stay
in `media/`, which is git-ignored. A fresh clone therefore has the full catalog but no media: `refs.py status` shows
what is missing and `refs.py sync` recreates it. Paths in the catalog are relative POSIX paths, so they work on
Windows and WSL; nothing tracked contains a machine-specific absolute path.

## Reference IDs

`<platform>-<platform video id>`, for example `facebook-1132947506003279`. Legacy identifiers are kept in `original_ids`. Every submitted URL is kept in `source_urls`; the URLs currently listed in
`INBOX.md` and `LIBRARY.md` are in `intake_urls`. Unknown values are the string `unknown`; nothing is guessed.

## Commands

The library tools need Python 3.10+ and FFmpeg/ffprobe. Downloading needs yt-dlp and transcription needs pywhispercpp
and librosa, in `.venv/`:

```sh
.venv/bin/python -m pip install yt-dlp pywhispercpp librosa
```

| Task | Command |
| --- | --- |
| Legacy manual archive for verified video, audio and transcript sets | `python3 scripts/refs.py archive` |
| Intake: which `INBOX.md` URLs are new | `python3 scripts/refs.py intake` |
| Resolve new URLs (metadata only, no media) | `.venv/bin/python scripts/refs.py intake --fetch-metadata` |
| Lookup by ID or any URL alias | `python3 scripts/refs.py lookup <id-or-url>` |
| One asset path | `python3 scripts/refs.py lookup <id-or-url> --path video` (or `audio`, `transcript`, `frames_1fps`, `contact_sheet_1fps`) |
| Local availability | `python3 scripts/refs.py status [id ...]` |
| Integrity (size + sha256) | `python3 scripts/refs.py verify [id ...] [--strict]` |
| Frames + contact sheet | `python3 scripts/refs.py sync [id ...] --frames 1` |
| Audio / transcript if missing | `.venv/bin/python scripts/refs.py sync [id ...] --audio --transcribe` |
| Download missing videos | `.venv/bin/python scripts/refs.py sync [id ...] --allow-download` |
| Rollback plan / apply | `python3 scripts/refs.py rollback --manifest catalog/migrations/2026-12-12-director-import.json [--apply]` |

`sync` is incremental: it skips any asset that exists and matches its catalogued hash, writes through temp files
and atomic renames, and takes a per-reference lock plus a catalog lock (`.locks/`, ignored), so concurrent runs are
safe. Video downloads require explicit user authorization and `--allow-download`. Transcription uses local tools (whisper.cpp `large-v3-turbo-q5_0`, word timestamps; 16 kHz mono audio).

## Platform coverage

Tested: Facebook Reels and videos via `facebook.com/share/r/…`, `/share/v/…`, `/reel/<id>` and `watch/?v=<id>` URLs
in the original import. URL parsing exists for YouTube (watch, Shorts, youtu.be), TikTok and Instagram Reels, and
downloading goes through yt-dlp, but those platforms have not been tested here yet.

See `AGENTS.md` for working rules.
