# Mergefolio 0.1.0

A small, independently written, strict Word mail-merge library inspired by Bouke Haarsma's `docx-mailmerge`. See [NOTICE](NOTICE.md). Not a drop-in replacement or official fork; `docx-mailmerge2` is the established continuation.

```python
from pathlib import Path
from mergefolio import fields, render

template = Path('template.docx').read_bytes()
print(fields(template))
output = render(template, {'title': 'Draft'}, rows={'item': [{'item': 'A'}, {'item': 'B'}]})
Path('draft.docx').write_bytes(output)
```

Supports simple and split-run complex Word MERGEFIELDs in document, numbered headers/footers, footnotes and endnotes; repeat one plain table row, preserve first field run style; Unicode, newlines and tabs; missing fields fail closed. Extra scalar keys are allowed so callers can supply a shared context. Values must be preformatted strings. Templates with external relationships, nested complex fields, non-MERGEFORMAT switches, complex rows with drawings/bookmarks/content controls, macros or DTDs are rejected. No IF/NEXT evaluation, document concatenation, image merging, Word date/number formatting, or arbitrary OOXML compatibility promise. Use trusted templates only. No network or Word required.

## Release

Provisional name: verify availability and register the PyPI project before publication. `python -m build`, `python -m twine check dist/*`, test on Python 3.11–3.14, then publish via a configured PyPI trusted publisher (workflow provided). No publication performed. No code was copied from the upstream repository.
