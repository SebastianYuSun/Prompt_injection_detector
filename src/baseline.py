"""
Baseline loading: official template + per-paper manual copy.

baselines/<conference>/ holds two kinds of subfolders (see baselines/README.md):

  official_template/     one .pdf + one .txt (+ any number of .png/.jpg
                          screenshots): blank official template, a manual
                          copy-paste of its visible text, and optionally
                          screenshots documenting a manual (non-tool) search
                          for the flagged phrase turning up nothing. Used to
                          rule out "the template always renders this way"
                          false positives.

  paper_id_<PAPER_ID>/    one .pdf + one .txt (+ any number of .png/.jpg
                          screenshots): a specific paper, a manual copy-paste
                          of what a human can select in a normal PDF viewer,
                          and optionally screenshots documenting a manual
                          (non-tool) search that independently confirms the
                          flagged phrase. Used for the manual cross-
                          validation section of the report.

All are optional and auto-discovered. Missing/ambiguous folders produce a
clear note in the returned dict rather than a silent "no anomalies".
"""
import glob
import os
import re

from .extractors import extract_all

IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".gif")


def _find_one(directory, ext):
    matches = sorted(glob.glob(os.path.join(directory, f"*{ext}")))
    if len(matches) == 1:
        return matches[0], None
    if len(matches) == 0:
        return None, f"no {ext} file found in {directory!r}"
    return None, (f"expected exactly one {ext} file in {directory!r}, "
                   f"found {len(matches)}: {[os.path.basename(m) for m in matches]} - "
                   f"remove the extras so the pipeline knows which one to use")


def _find_images(directory):
    matches = []
    for ext in IMAGE_EXTS:
        matches.extend(glob.glob(os.path.join(directory, f"*{ext}")))
    return sorted(matches)


def _load_pdf_txt_pair(directory, extract_pdf=True):
    notes = []
    manual_text = None
    pdf_extractions = None
    images = []

    if not directory or not os.path.isdir(directory):
        notes.append(f"directory not found: {directory!r} - skipping")
        return dict(available=False, manual_text=None, pdf_extractions=None, images=[], notes=notes)

    txt_path, txt_err = _find_one(directory, ".txt")
    if txt_err:
        notes.append(txt_err)
    else:
        try:
            manual_text = open(txt_path, encoding="utf-8", errors="ignore").read()
            notes.append(f"manual-copy txt: {os.path.basename(txt_path)}")
        except Exception as e:
            notes.append(f"failed to read {txt_path!r}: {e}")

    if extract_pdf:
        pdf_path, pdf_err = _find_one(directory, ".pdf")
        if pdf_err:
            notes.append(pdf_err)
        else:
            try:
                pdf_extractions = extract_all(pdf_path)
                notes.append(f"pdf: {os.path.basename(pdf_path)}")
            except Exception as e:
                notes.append(f"failed to extract {pdf_path!r}: {e}")

    images = _find_images(directory)
    if images:
        notes.append(f"manual-evidence screenshot(s): {[os.path.basename(i) for i in images]}")

    available = manual_text is not None or pdf_extractions is not None or images
    return dict(available=available, manual_text=manual_text,
                pdf_extractions=pdf_extractions, images=images, notes=notes)


def load_official_template(baseline_root):
    """Returns dict(available, manual_text, pdf_extractions, images, notes)."""
    return _load_pdf_txt_pair(os.path.join(baseline_root, "official_template"))


def load_paper_manual_copy(baseline_root, paper_id):
    """
    Returns dict(available, manual_text, pdf_extractions, images, notes) for
    baselines/<conf>/paper_id_<paper_id>/. pdf_extractions is unused here
    (main.py already extracts the CLI-supplied PDF) but loaded for the notes
    / future sanity-check use.
    """
    return _load_pdf_txt_pair(os.path.join(baseline_root, f"paper_id_{paper_id}"), extract_pdf=False)


def _norm(s):
    return re.sub(r"\s+", "", s or "").lower()


def classify_snippet(template_baseline, snippet):
    """
    Returns one of:
      "template_artifact"     - snippet also present in the blank template
      "submission_specific"   - snippet absent from every available baseline source
      "baseline_unavailable"  - no baseline sources were loaded at all
    """
    if not template_baseline["available"]:
        return "baseline_unavailable"

    target = _norm(snippet)
    if not target:
        return "baseline_unavailable"

    if template_baseline["manual_text"] and target in _norm(template_baseline["manual_text"]):
        return "template_artifact"

    if template_baseline["pdf_extractions"]:
        for data in template_baseline["pdf_extractions"].values():
            text = data.get("text")
            if text and target in _norm(text):
                return "template_artifact"

    return "submission_specific"
