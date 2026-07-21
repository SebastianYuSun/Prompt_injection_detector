# Baseline files (you provide these)

`baselines/<conference>/` holds two *kinds* of subfolders. Everything in them is
auto-discovered by filename pattern / extension - you never edit config to point
at a specific file.

```
baselines/neurips2026/
  official_template/
    template.pdf                one .pdf - the blank official template
    template_manual_copy.txt    one .txt - manual copy-paste of its visible text
    no_injection.png            any number of .png/.jpg - manual search screenshots (negative control)

  paper_id_29067/
    29067.pdf                   one .pdf - the paper under review
    29067.txt                   one .txt - manual copy-paste of its visible text
    injection_1.png             any number of .png/.jpg - manual search/copy-paste screenshots
    injection_2.png

  paper_id_30412/                <- another paper, same pattern
    ...
```

## 1. `official_template/`

Rules out "the template always renders this way" false positives, and (via
the screenshots) gives a negative control showing a manual search for the
flagged phrase turns up nothing in a clean document.

- **the `.pdf`** — the official conference LaTeX template, compiled with no
  content added beyond its own boilerplate. The pipeline runs its own
  `pdftotext` / PyMuPDF / pdfplumber extraction on this file at scan time.
- **the `.txt`** — open that compiled PDF in a normal viewer, select-all /
  drag-select the visible text by eye, copy, paste as plain text here.
- **screenshots (optional, any count)** — e.g. a find-in-file search for the
  flagged phrase against the `.txt` above showing "No results". These get
  embedded in the report's Section 3 (manual cross-validation) as-is.

## 2. `paper_id_<PAPER_ID>/`

One folder per paper you're reviewing. **`<PAPER_ID>` must equal the filename
stem of the PDF you pass on the CLI** — running
`python -m src.main /anywhere/29067.pdf` looks for `paper_id_29067/`.

- **the `.pdf`** — a copy of the paper (kept here for your own reference; the
  scan itself always reads from whatever path you pass on the CLI).
- **the `.txt`** — your manual copy-paste of the paper's visible text. This
  powers the "manual copy vs. automated extraction" word-level diff in the
  report's Section 3, generated automatically - no screenshots needed for
  that specific check.
- **screenshots (optional, any count)** — visual proof that a human,
  independent of this pipeline's four automated extractors, found (or didn't
  find) the flagged phrase - e.g. a find-in-file search on the `.txt` above,
  or a screenshot of the PDF viewer with the phrase selected. These get
  embedded directly in the report's Section 3.

Any folder can be missing any piece; the pipeline logs a clear skip note and
the rest of the report still builds. If a folder has *more than one* `.pdf`
or `.txt`, the pipeline refuses to guess which one you meant and reports an
error instead - keep exactly one of each (screenshots have no such limit,
add as many as you want).

## Confidentiality

Everything under `paper_id_*/` — PDF, manual-copy txt, and screenshots — is
the actual submission under double-blind review and **must never be
committed or pushed**. `.gitignore` at the repo root blocks all
`*.pdf`/`*.txt`/`*.png`/`*.jpg`/`*.jpeg`/`*.gif` except the ones directly
inside an `official_template/` folder — run `git status` after adding
material here and confirm nothing under `paper_id_*/` shows up as trackable
before you ever `git add`.
