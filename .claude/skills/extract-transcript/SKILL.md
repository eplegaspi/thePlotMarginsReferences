---
name: extract-transcript
description: Run extract-narration.py for a requested INBOX.md batch of URLs, local files and directories. Extract captions or spoken narration without analysis or model API calls.
---

Read AGENTS.md. Only process when explicitly requested. Setup, examples and tests do not authorize processing live inputs. Use synthetic fixtures for development.

Run `.venv/bin/python extract-narration.py` from the repository root for the requested inbox batch. Use `--allow-download` only for authorized missing media. Do not include unrelated entries in a subset request or scan LIBRARY.md.

The script reuses verified assets, prefers existing text and subtitle tracks, and uses local Whisper when necessary. Never pass media or transcripts to a hosted model for extraction. Link narration.txt outputs and report pending entries. Speech recognition may include multiple speakers. Do not present recognized speech as verbatim published captions.

The script handles queue changes. See docs/workflows.md for processing and recovery.

Use `--line N` for a specific 1-based line number in INBOX.md. Repeat the option to select several lines. Omit it only for a requested full batch.
