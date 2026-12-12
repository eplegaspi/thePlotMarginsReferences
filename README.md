# thePlotMarginsReferences

One shared library of reference videos for thePlotMargins director repositories (Narrative, Storyboard, Motion
Animatic, and QA later). Download once, preprocess once, consume independently.

- **This repository owns** intake, downloading, preprocessing (audio, transcripts, frames, contact sheets), the
  catalog and integrity checks.
- **Director repositories own** their specialized analysis. They read from here and never download or copy
  reference media themselves. See `docs/consumer-contract.md`.

## Layout

| Path | In Git | Purpose |
| --- | --- | --- |
| `REFERENCES.md` | yes | The single intake list: one URL per line under **Intake** |
| `catalog/references.json` | yes | One record per reference: IDs, URL aliases, metadata, dated engagement snapshots, assets with sha256/size/technical properties and provenance |
| `catalog/migrations/` | yes | Migration manifests (old path → new ID/path, hashes, cleanup status) |
| `media/<reference-id>/` | **no** | `video.*`, `audio.wav`, `transcript.json`, `frames-<fps>/`, `contact-sheet-<fps>.jpg` |
| `scripts/reflib.py` | yes | Read-only lookup module for consumers (standard library only) |
| `scripts/refs.py` | yes | Operations CLI |
| `scripts/migrate_directors.py` | yes | One-time import from director repositories (re-runnable) |
| `tests/` | yes | `python3 -m unittest discover -s tests -v` |
| `docs/` | yes | Consumer contract, migration record |
| `.secrets/` | **no** | Local credentials; never read by these tools |

### What is in Git and what is local

Git holds the catalog, scripts and docs. Media (video, audio, frames, contact sheets) and full source transcripts stay
in `media/`, which is git-ignored. A fresh clone therefore has the full catalog but no media: `refs.py status` shows
what is missing and `refs.py sync` recreates it. Paths in the catalog are relative POSIX paths, so they work on
Windows and WSL; nothing tracked contains a machine-specific absolute path.

## Reference IDs

`<platform>-<platform video id>`, for example `facebook-1132947506003279`. These are the IDs Narrative already used,
so `original_ids` maps them one to one. Every submitted URL is kept in `source_urls`; the URLs currently listed in
`REFERENCES.md` are in `intake_urls`. Unknown values are the string `unknown`; nothing is guessed.

## Commands

The library tools need Python 3.10+ and FFmpeg/ffprobe. Downloading needs yt-dlp and transcription needs pywhispercpp
and librosa, in `.venv/` (not created yet):

```sh
python3 -m venv .venv && .venv/bin/pip install yt-dlp pywhispercpp librosa
```

| Task | Command |
| --- | --- |
| Intake: which `REFERENCES.md` URLs are new | `python3 scripts/refs.py intake` |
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
safe. Without `--allow-download` it never touches the network. Transcription and frame settings match Narrative's
`scripts/process_media.py` (whisper.cpp `large-v3-turbo-q5_0`, word timestamps; 16 kHz mono audio).

## Platform coverage

Tested: Facebook Reels and videos via `facebook.com/share/r/…`, `/share/v/…`, `/reel/<id>` and `watch/?v=<id>` URLs
(all 49 current references). URL parsing exists for YouTube (watch, Shorts, youtu.be), TikTok and Instagram Reels, and
downloading goes through yt-dlp, but those platforms have not been tested here yet.

See `AGENTS.md` for working rules.
