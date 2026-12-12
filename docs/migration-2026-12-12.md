# Migration 2026-12-12: director media → central library

Machine-readable record: `catalog/migrations/2026-12-12-director-import.json` (every old path, new ID/path, source
and destination sha256 and size, readability, cleanup status, inventory). The migration
is closed (manifest `status: "closed"`); `scripts/migrate_directors.py` now refuses to re-run, since the originals were
removed and a re-import would rewrite them as missing.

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

## Cleanup and consumer integration (reconciled 2026-12-12)

All three consumers completed prompt 002 (adopt the central library); recorded in the manifest's `consumers` block.

| Consumer | Commit | Integration | Reference media in the repository |
| --- | --- | --- | --- |
| thePlotMarginsNarrative | `68e386e` | complete: readers moved to the library (`process_media.py` → `audio_features.py`, `text_metrics.py`, evidence `audit.py`); `REFERENCES.md` is a pointer plus its selection | 147 originals removed after verification |
| thePlotMarginsStoryboard | `ec112bf` | complete: pointer `REFERENCES.md` plus Storyboard selection | none (none at import) |
| thePlotMarginsMotionAnimatic | `c75d6eb` | complete: built against the library from its first commit; pointer `REFERENCES.md`, selection in `docs/reference-library.md` | none (never held any) |

Narrative removed exactly the 147 originals listed here (922,142,472 bytes), each re-hashed against this manifest and
the central copy before removal. Its record: `docs/reference-library-migration-removed.json` at `68e386e` (sha256
`0975c69e…afaa6`), which matches the manifest entry for entry. Every manifest entry's `original` now reads "removed";
`totals.originals_pending_cleanup` is 0 and `totals.originals_removed` is 147. Central copies are unchanged.

Verified at reconciliation: `refs.py verify` 147/147; catalog assets equal manifest entries 147/147; `tests/test_refs.py`
10/10; rollback applied into a scratch siblings root restored 147 files (922,142,472 bytes) with matching hashes, and
against the real repositories reports 147 restorable without restoring them.

## Rollback

```sh
python3 scripts/refs.py rollback --manifest catalog/migrations/2026-12-12-director-import.json          # plan
python3 scripts/refs.py rollback --manifest catalog/migrations/2026-12-12-director-import.json --apply  # restore
```

For each entry whose original path is missing, rollback copies the central file back to the exact old path and checks
its sha256 against the recorded source hash. Originals that exist are left alone.
