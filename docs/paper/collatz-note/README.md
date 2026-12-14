# Collatz note

`note.tex` is the six-page write-up of PX-COL-002 and PX-COL-004. It replaces the
21-page preprint draft of November 2026, which was never submitted.

Build: `latexmk -pdf note.tex` (TeX Live 2025, standard `amsart`, no BibTeX).

Reproduce its numbers (all but the archived PX-COL-001 selection counts) from the repository root:

    python scripts/reproduce_collatz_note.py

Python 3.13 and NumPy only (tested with 3.13.13 and 2.4.6); about three minutes.
