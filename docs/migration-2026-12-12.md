# Migration 2026-12-12: director media → central library

Machine-readable record: `catalog/migrations/2026-12-12-director-import.json` (every old path, new ID/path, source
and destination sha256 and size, readability, cleanup status, inventory). Re-run with
`python3 scripts/migrate_directors.py`; it copies nothing that is already verified.

## Source inventory

| Repository | Commit | Reference media found | Migrated |
| --- | --- | --- | --- |
| thePlotMarginsNarrative | `40bd410` | 49 × `media/<id>/video.mp4`, 49 × `media/<id>/audio.wav` (ignored), 49 × `references/transcripts/<id>.json` (ignored) | all 147 files |
| thePlotMarginsStoryboard | `94f9daf` | none | — |
| thePlotMarginsMotionAnimatic | no commits yet | none | — |

Not migrated, because they are Narrative-owned analysis: `analyses/`, `patterns/`, `evaluations/`, `skills/`,
`references/audio-features/`, `analyses/text-metrics.json`. The catalog points to them per reference in
`director_artifacts`. Narrative's committed metadata (`references/metadata/*.json`) was imported into the catalog and
left in place. No reference media was tracked in Git in any director repository. No frames or contact sheets existed.

## Result

- 49 unique references, all `facebook-<video id>`; IDs unchanged from Narrative (old ID = new ID).
- 67 submitted URL aliases (49 in `REFERENCES.md` plus 18 earlier duplicate share links from Narrative's
  metadata); every `REFERENCES.md` URL resolves.
- 147 files, 922,142,472 bytes copied; source and destination sha256 and size match for all; every video and audio
  file has a readable stream (ffprobe), every transcript parses with its `words` list.
- Exact duplicate videos by hash: none. Possible alternate encodes (same creator, duration within 0.1 s): none.
- Missing at source: none. No downloads were made.

## Cleanup pending

All 147 originals are kept. Narrative still reads them at their old paths:

- `scripts/process_media.py` (`media/`, `references/transcripts/`)
- `scripts/text_metrics.py` (`references/transcripts/`)
- `evaluations/2026-12-12-evidence-audit/audit.py` (`media/`, `references/transcripts/`)

An original can be deleted only after Narrative has moved to the library and passed prompt 002
(`prompts/references/002-adopt-central-reference-library.md`). Then delete only the exact files listed in the
manifest, after `refs.py verify` passes; no wildcard or recursive deletion.

## Rollback

```sh
python3 scripts/refs.py rollback --manifest catalog/migrations/2026-12-12-director-import.json          # plan
python3 scripts/refs.py rollback --manifest catalog/migrations/2026-12-12-director-import.json --apply  # restore
```

For each entry whose original path is missing, rollback copies the central file back to the exact old path and checks
its sha256 against the recorded source hash. Originals that exist are left alone.
