# Prompt_injection_detector

Structural prompt-injection scanner for PDFs, built for reviewing academic
paper submissions (e.g. NeurIPS 2026). Detects hidden/anomalous text - near-
white glyphs, microscopic fonts, off-page text, character overprint/
interleave, zero-width and bidi Unicode tricks, glyph/CMap spoofing, and
non-body surfaces (metadata, annotations, form fields, embedded JS/files) -
then cross-validates any finding across four independent extraction tools, a
blank official conference template, and (if you supply screenshots) manual
human evidence.

## Setup & usage

```bash
bash scripts/setup_env.sh
.venv/bin/python -m src.main /path/to/paper.pdf --conference neurips2026
```

Requires `pdftotext` (poppler) on PATH for one of the four cross-check
extractors (`brew install poppler` on macOS); the rest of the pipeline works
without it. The PDF path can point anywhere on disk - it is read, never
copied into this repo by this script.

Two versions of the report are written to
`output/<conference>/<paper-stem>/`, which is gitignored so reports and
paper fragments never get committed or pushed:

- `report.html` - styled, self-contained (open directly in a browser); read this one.
- `report.md` - same content in plain markdown, for grepping/diffing.

Any text pulled from the PDF is HTML-escaped before being placed in
`report.html` - a malicious paper can't inject live markup into its own scan
report.

## Report structure

Every report has three sections:

1. **Paper info & result** - verdict and, if anything was found, a
   page/type/content table - the direct answer, no method detail.
2. **Automated tool comparison** - every extractor used (poppler `pdftotext`,
   PyMuPDF, pdfplumber, this repo's pdfminer.six-based structural scanner) is
   a deterministic rule-based parser, explicitly **not** an LLM/AI reading
   the document - so this detection layer can't itself be hijacked by a
   prompt-injection payload. Full finding list + phrase-agreement table.
3. **Manual (non-tool) cross-validation** - anything a human produced by
   hand (drag-select copy-paste, on-screen search screenshots), as an
   independent check on Section 2.

## Where to add your files

`baselines/<conference>/` holds two kinds of folders - see
`baselines/README.md` for the exact layout (everything auto-discovered by
folder name and file extension, no config edits needed per paper):

```
baselines/neurips2026/
  official_template/     one .pdf + one .txt (+ optional screenshots)
                          the blank official template - rules out
                          template-caused false positives

  paper_id_<id>/         one .pdf + one .txt (+ optional screenshots)
                          <id> must match the filename stem you pass on
                          the CLI - powers Section 3
```

`config/config.yaml` holds one block per conference: reference-only ethics/
CFP URLs, the `baselines/<conference>/` root, and the output directory. Add
a new top-level key to support another venue and pass `--conference <key>`.

## Scope

Covers the structural layer (is content hidden, or does the rendered page
disagree with the extracted text?) and cross-source agreement - not a
semantic judgment of whether *visible* text is manipulative, and not OCR of
text rendered purely as an image (provide manual screenshots instead, see
Section 3). Any HIGH finding, or any extraction/render mismatch, should be
reported to the program committee before letting an AI summarize or score
the PDF.
