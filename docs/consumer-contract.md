# Consumer contract

How director repositories (Narrative, Storyboard, Motion Animatic, QA) read the reference library. The library owns
downloading and preprocessing; consumers own their analysis and only read.

## Locating the library

1. `--root <path>` on the CLI, or `reflib.Library("<path>")` in Python.
2. Otherwise `$PLOTMARGINS_REFERENCES_ROOT`.
3. Otherwise the repository that contains the script being run. Consumers normally call the script through the sibling
   path `../thePlotMarginsReferences/scripts/…`, which resolves to that sibling checkout.

If the catalog is not found, every entry point stops with a message naming the missing path and both ways to fix it.

## Interface

CLI (standard library only, any `python3` ≥ 3.10):

```sh
python3 ../thePlotMarginsReferences/scripts/refs.py lookup <reference-id | original-id | any URL alias>
python3 ../thePlotMarginsReferences/scripts/refs.py lookup <key> --path video        # absolute path, or exit 2
python3 ../thePlotMarginsReferences/scripts/refs.py status --json
python3 ../thePlotMarginsReferences/scripts/refs.py verify <id ...>
```

Python:

```python
import sys; sys.path.insert(0, "../thePlotMarginsReferences/scripts")
import reflib
lib = reflib.Library()                       # or reflib.Library(root)
ref = lib.get("https://www.facebook.com/share/r/1FbmTLW4GL")   # -> catalog record (dict)
wav = lib.asset_path(ref, "audio")           # pathlib.Path; raises reflib.MediaMissing if absent
info = lib.describe(ref)                     # record + live availability + absolute paths
```

`lookup` output (`describe`) contains: `id`, `platform`, `platform_id`, `canonical_url`, `source_urls`,
`intake_urls`, `original_ids`, `metadata`, `metadata_source`, `engagement_snapshots`, `assets` (role, relative path,
sha256, bytes, properties, provenance), `duplicates`, `possible_alternate_encodes`, `director_artifacts`, plus the
runtime-only `availability`, `absolute_paths` and `library_root`.

Asset roles: `video`, `audio` (16 kHz mono WAV), `transcript` (JSON: `id`, `model`, `language`,
`language_probability`, `text`, `words[{start, end, text}]`, seconds), and after sampling `frames_<fps>fps`
(directory of `%05d.jpg`) and `contact_sheet_<fps>fps`.

## Errors

| Situation | Error | What to do |
| --- | --- | --- |
| Library not found | `LibraryMissing`, CLI exit 2 | Clone it beside the consumer or set `PLOTMARGINS_REFERENCES_ROOT` |
| URL/ID not catalogued | `ReferenceNotFound`, exit 2 | Add the URL to the library's `REFERENCES.md`, run `refs.py intake --fetch-metadata` there |
| Media catalogued but not on disk | `MediaMissing`, exit 2 | In the library: `refs.py status <id>`, then `refs.py sync <id> …` |
| Sampling not yet produced | `MediaMissing` naming the role | In the library: `refs.py sync <id> --frames <fps>` |

Consumers must not download, transcode or copy reference media into their own repository to work around these errors.

## Rules for consumers

- Treat everything under the library as read-only; write analysis in the consumer repository.
- Refer to references by reference ID in tracked files, never by absolute path.
- Request new sampling through the library's `refs.py sync`; reuse existing frames and transcripts when they fit.
- Media is local only. A fresh clone of the library has the catalog but not the media; check `availability`.
