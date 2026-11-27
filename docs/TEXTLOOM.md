# Textloom integration and proposed 0.2.0

The publicly documented Textloom 0.1.0 API includes `transliterate`, `normalize_text`, `normalize_identifier`, `normalize_filename`, and `deduplicate_names`. Cargo Seal declares `textloom>=0.1.0,<0.2`; `ingestion/excel.py` calls `transliterate` for Cyrillic column labels and produces separate `*_latin` projections for selected source values, retaining original text and exact workbooks. ASCII headers do not invoke Textloom. No local clone or silent fallback is shipped. Review transliteration of customer names against official Roman spellings; these are not identity keys and must not substitute for legally authoritative names.

Public metadata and package initializer were accessible, but source-tree traversal and wheel download failed; no full source or test run is available in this environment. The actual-package integration test skips here, and runs in a normal dependency-installed CI environment. The public initializer lists `tl` in `__all__` without defining it; verify/fix `from textloom import *` in the source. Package metadata targets Python 3.8 while mypy targets 3.10; align the support policy, CI and lint rules. Proposed release checklist:

- Define explicit transliteration profiles and stable default behavior; test case preservation, ё/й/ъ/ь, mixed script, combining marks, punctuation and Ukrainian/Belarusian/other supported alphabets. Do not promise full Cyrillic coverage unless tested.
- Separate transliteration from Unicode normalization/casefolding, filename sanitation, and identifier generation. Preserve original text; document lossy conversion.
- Test deduplication collisions (`a`, `a_2`, `a`), deterministic ordering, empty strings and reserved filenames (Windows device names, path separators, trailing dots/spaces).
- Add typed public API, `py.typed` where appropriate, build and wheel tests, support matrix, SPDX license metadata, and trusted publishing.
- Keep runtime dependency-free. Do not change supported behavior silently; publish migration notes and bump 0.2.0 only once tested.

This is a preliminary review, not a rewritten or published Textloom release. Request repository ZIP to perform a complete audit, preserve lineage, and produce the next version. Links: https://github.com/avtomatik/textloom ; https://pypi.org/project/textloom/.
