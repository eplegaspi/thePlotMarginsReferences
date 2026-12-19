---
name: complete-analysis
description: Run the requested INBOX.md batch of URLs and local videos through the root analysis.py workflow to generate a single aggregate PDF with cut, color, speech and script measurements.
---

Read AGENTS.md. Run only when the user explicitly requests processing. Setup, examples, questions and tests do not authorize a live batch. Use synthetic fixtures for development.

Run `.venv/bin/python analysis.py` from the repository root for the requested inbox batch. Include `--allow-download` only for authorized downloads. If the user named a subset, do not process unrelated queued entries. Never process LIBRARY.md as a queue.

Use `--require-formula` for script-formula requests. Keep the first pass local. Only use `--codex-fallback` if the requested interpretation needs unresolved semantic evidence and external processing is authorized. Do not send video, perform a parallel model review, or substitute unsupported claims for missing evidence. See docs/workflows.md.

The script handles queue changes. Link the single collection PDF, disclose coverage gaps and report pending items. Never produce individual reports or timing files. Keep verbatim narration and individual beats out of PDFs.

Use `--line N` for a specific 1-based line number in INBOX.md. Repeat the option to select several lines. Omit it only for a requested full batch.

For a requested classified collection comparison, run `.venv/bin/python analysis.py --collection NAME --grouped` after assigning topic and format. Report the category counts, motion fit coverage and speech exclusions. This mode stays local.
