"""
Multi-tool text extraction + cross-tool diff.

Runs several independent extraction paths over the same PDF:
  - pdftotext (poppler), default layout
  - pdftotext -raw (content-stream order, no layout reconstruction)
  - PyMuPDF (fitz)
  - pdfplumber

A phrase that shows up identically across all of these (as it did for
29067.pdf) means the anomaly is a genuine property of the PDF's text layer,
not a quirk of one particular parser. A phrase that appears in only SOME
extractors is its own signal (parser-specific rendering trick) and is
reported as such.
"""
import shutil
import subprocess


def _run_pdftotext(pdf_path, extra_args):
    exe = shutil.which("pdftotext")
    if not exe:
        return None, "pdftotext not found on PATH (install poppler-utils / brew install poppler)"
    try:
        out = subprocess.run([exe, *extra_args, pdf_path, "-"],
                              capture_output=True, timeout=120)
        if out.returncode != 0:
            return None, f"pdftotext exited {out.returncode}: {out.stderr.decode('utf-8', 'ignore')[:300]}"
        return out.stdout.decode("utf-8", "ignore"), None
    except Exception as e:
        return None, str(e)


def _run_pymupdf(pdf_path):
    try:
        import fitz
        doc = fitz.open(pdf_path)
        return "\n".join(page.get_text() for page in doc), None
    except Exception as e:
        return None, str(e)


def _run_pdfplumber(pdf_path):
    try:
        import pdfplumber
        with pdfplumber.open(pdf_path) as pdf:
            return "\n".join(p.extract_text() or "" for p in pdf.pages), None
    except Exception as e:
        return None, str(e)


def extract_all(pdf_path):
    """
    Returns dict: {tool_name: {"text": str|None, "error": str|None}}
    """
    layout_text, layout_err = _run_pdftotext(pdf_path, ["-layout"])
    raw_text, raw_err = _run_pdftotext(pdf_path, ["-raw"])
    fitz_text, fitz_err = _run_pymupdf(pdf_path)
    plumber_text, plumber_err = _run_pdfplumber(pdf_path)
    return {
        "pdftotext_layout": {"text": layout_text, "error": layout_err},
        "pdftotext_raw": {"text": raw_text, "error": raw_err},
        "pymupdf": {"text": fitz_text, "error": fitz_err},
        "pdfplumber": {"text": plumber_text, "error": plumber_err},
    }


def phrase_presence(extractions, phrase):
    """
    For a given phrase, report which extractors saw it (as a normalized,
    whitespace-insensitive substring match -- extractors disagree on spacing
    around glyph-level color/font splits).
    Returns dict: {tool_name: bool_or_None}  (None = extractor itself failed)
    """
    import re
    norm_phrase = re.sub(r"\s+", "", phrase).lower()
    result = {}
    for tool, data in extractions.items():
        text = data.get("text")
        if text is None:
            result[tool] = None
            continue
        norm_text = re.sub(r"\s+", "", text).lower()
        result[tool] = norm_phrase in norm_text
    return result
