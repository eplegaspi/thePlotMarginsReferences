# Running a batch

Use INBOX.md for both commands. Put one source on each line below the Intake heading.
The following examples use placeholders. Replace them with your own inputs.

```text
https://example.org/video — note to keep with the link
clips/interview.mp4
C:\Research\Clips
```

Paths resolve from the repository root. Directory searches include nested folders. The extraction command also accepts audio. Avoid pointing at a broad folder that contains unrelated media. Entries are processed by the chosen workflow once. To run a different workflow later, submit the URL or path again. LIBRARY.md records successful URL submissions and is never a queue.

| Command | Purpose |
| --- | --- |
| `.venv/bin/python analysis.py` | Generate one collection PDF |
| `.venv/bin/python extract-narration.py` | Export caption text or a local speech transcript |
| `.venv/bin/python analysis.py --require-formula` | Require evidence for opening, development and ending before accepting a report |
| `.venv/bin/python analysis.py --require-formula --codex-fallback` | Allow a bounded semantic review if local classification leaves stages unresolved |

Use `--allow-download` on either root command to authorize retrieval of missing accessible URL media. Existing verified assets are reused. Normal operation requires no Codex request. Speech recognition may need a one-time local model installation.

## Results and recovery

Local sources are read in place. Analysis publishes one file at `research/collections/<name-or-batch-key>/analysis.pdf`. Extraction saves `research/<source-key>/narration.txt` independently. The workflows can reuse local speech caches.

The batch report uses equal weight per video for duration, cut counts, cuts per minute, color shares and speech rates. Shot lengths and pause lengths pool the detected intervals. Color families use 2 frames per second, 5-bit RGB channels and HSV hue boundaries at 15, 45, 70, 165, 195, 255, 285 and 345 degrees. When every input has matching imported evidence, the report reuses verified frame changes and picture metrics. Otherwise it decodes all inputs using a common RGB method. An estimated cut must meet both the change threshold and the 2.5x local spike test. The report also shows sensitivity at 2x and 3x.

Analysis keeps the whole selected batch pending if any selected source fails. Extraction processes successful items independently.
Captions from a sibling SRT or VTT file or a supported embedded subtitle stream take priority over new speech recognition. Original JSON transcripts remain intact. Cue boundaries are never represented as word timings. Speech recognition can include dialogue and other voices.

After a successful run, the original URL line moves into LIBRARY.md once. Successful local lines leave INBOX.md. No local sources are deleted. Empty directories, missing inputs and failed items stay pending. A directory stays pending if any supported child fails. If someone edits the inbox during a run, outputs remain saved and the queue is left untouched. An empty queue does nothing.

## Script structure

The Python pass checks each transcript's first sentence, intervening sentences and final sentence. Ordered rules in scripts/script_review.py classify observable cues. The report distinguishes stage frequencies from a complete sequence found in the same recordings. One observation cannot establish a recurring formula. Absence of a marker does not prove absence of a rhetorical device.

Only request Codex fallback for semantic analysis that the local pass cannot support. It sends unresolved passages with nearby context in a single structured request through an authenticated Codex CLI. A long middle may need the entire intervening text. Results are cached by passage and stage under research/reviews. The CLI receives no video, audio, timestamps or local paths in the prompt. A request can consume quota. The extraction command never invokes Codex.

Require the formula when it is the requested deliverable. Unusable segmentation or unresolved required stages block the batch before PDF publication. Fix the source transcript or provide more context and retry. For technical analysis alone, missing speech evidence does not invalidate visual measurements.

Use `--line N` for a specific 1-based line number in INBOX.md. Repeat the option to select several lines. Omit it only for a requested full batch.

## Imported collections

The `zach-d-films` collection contains 41 local videos from Zack D. Films. The importer matched the 20 URLs from `links.txt` and 21 from `videos.txt` to their source records and matched existing output folders by video hash. The reversible file list is in `catalog/migrations/zach-d-films.json`.

Check availability, checksums and timestamp structure without producing reports.

```sh
.venv/bin/python analysis.py --collection zach-d-films --check
```

When ready to generate reports, omit `--check`. This selection bypasses the inbox, uses the existing timed narrations and writes one consolidated PDF to `research/collections/zach-d-films/analysis.pdf`. Imported narration JSON stays byte-for-byte intact. The reader adapts nested word timings in memory.

## Grouped camera and editing study

Run `.venv/bin/python analysis.py --collection zack-d-films-grouped --grouped` to regenerate the comparative PDF locally using OpenCV, FFmpeg and the catalog. Use `--check` to verify the selected sources without rendering. The complete 41-video import retains its original collection name. The grouped study uses a distinct, curated membership.

Each selected record must have a `research_group` with one `classification` (Mechanical, History, Nature or Science) and one `format` (Explanatory or Documentary). The study measures the intersection of those labels and both sets of marginal totals. A `speech_status` of `unusable` excludes unreliable narration from speech metrics. The grouped path uses local cue counts and never calls a hosted model.

This mode samples portrait video at 12 fps for matched camera and cut measurements. The grouped cut detector requires an abrupt grayscale change, twice the local mean, and no valid global motion fit. Default threshold is 12%. Its estimates differ from the general collection detector. Pan, tilt, apparent zoom and roll are independent screen-motion counts. Compare fit coverage when comparing groups. Shot lengths and sentence lengths pool intervals. Other group means weight each video equally.
