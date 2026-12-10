# Corpus Provenance

> **SYNTHETIC SAMPLE — NOT FOR REAL MAINTENANCE USE**
>
> The files in this directory are invented demonstration text. They must never be
> used as real aircraft maintenance instructions.

## Source

The three Markdown samples and the upstream license were copied verbatim from the
public Aviation Maintenance Assistant repository:

- Repository: `https://github.com/FEJerome/aviation-maintenance-assistant`
- Pinned commit: `daf1229bebb9384b71a4fa7c30e6e7383bcd81ee`
- Source directory: `examples/quickstart/`
- Extraction date: 2026-11-27 (UTC)
- Extraction method: `git show <commit>:<path>`; no editor reformatting

Only the three sample documents listed in `manifest.json` and the upstream
`LICENSE` file are copied. No Java source, backend configuration, architecture
notes, prompts, or other repository content is copied or read for this corpus.

## License

The upstream repository is licensed under the MIT License:

- SPDX identifier: `MIT`
- Copyright: `Copyright (c) 2026 Ma Haoyu`
- Full license text: [LICENSE](LICENSE)
- License SHA-256: `1317b24b6faaaaf94a8c2c306eb190ea2ff88d529320ad160e213c592452bf06`

The MIT permission notice and warranty disclaimer are reproduced in full in
`LICENSE`. This license applies to the copied corpus files in this directory; it
does not declare a license for the Aviation Agentic Lab project as a whole.

## Integrity

`manifest.json` records the SHA-256 and byte length of every copied file.
`.gitattributes` marks `data/corpus/**` as `-text` so that Git does not rewrite
line endings on checkout; the hashes therefore refer to the exact bytes used by
the retrieval and evaluation tests.

Each document retains its original first-line synthetic-data warning. The
warning must remain attached to the document and to any derived experiment
material that quotes it.

## Project license relationship

The repository-root LICENSE (MIT) covers the project code and original
documentation; the copied files in this directory remain under the upstream
MIT license reproduced in `LICENSE` here. See the root `NOTICE` for the
two-way pointer.
