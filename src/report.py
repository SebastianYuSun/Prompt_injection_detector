"""Markdown report builder: 3 fixed sections.

Section 1 - Paper info & direct result (what was found, where, what kind - no method detail)
Section 2 - Automated tool comparison (all rule-based extractors; detailed agreement table)
Section 3 - Manual (non-tool) cross-validation (human copy-paste + screenshots)
"""
import os
from collections import Counter, defaultdict

from .scanner import SEV_ORDER
from .compare import render_diff_markdown

BASELINE_LABEL = {
    "template_artifact": "TEMPLATE ARTIFACT - also present in the blank official template, likely not author-added",
    "submission_specific": "SUBMISSION-SPECIFIC - absent from every baseline source checked",
    "baseline_unavailable": "baseline not available - could not cross-check",
}

VERDICT_LABEL = {
    "red": "HIGH RISK",
    "orange": "SUSPICIOUS",
    "yellow": "LOW",
    "green": "CLEAN",
    "warning": "SCAN INVALID",
}

# name -> (kind, one-line description). Every extractor this pipeline uses is
# a deterministic, rule-based PDF parser. None of them use an LLM/AI to
# "read" the document - they mechanically walk the PDF's internal text/glyph
# objects. That matters: this detection layer cannot itself be hijacked by a
# prompt-injection payload the way an LLM asked to summarize the PDF could be.
TOOL_INFO = {
    "pdftotext_layout": ("rule-based", "poppler CLI, reconstructs reading order from glyph positions"),
    "pdftotext_raw": ("rule-based", "poppler CLI, content-stream order, no layout reconstruction"),
    "pymupdf": ("rule-based", "PyMuPDF/fitz C-library glyph walker"),
    "pdfplumber": ("rule-based", "pure-Python, built on pdfminer.six"),
    "structural scanner (src/scanner.py)": ("rule-based", "pdfminer.six glyph-level walk: color, size, position, off-page, object-tree (annotations/JS/metadata)"),
}


def _group_findings(findings):
    """Collapse exact duplicate findings (e.g. the same annotation text
    repeated on many pages) into one entry with a page list."""
    groups = {}
    order = []
    for f in findings:
        key = (f["sev"], f["cat"], f["title"], f.get("detail", ""))
        if key not in groups:
            groups[key] = {"finding": f, "pages": [], "ids": []}
            order.append(key)
        if f.get("page"):
            groups[key]["pages"].append(f["page"])
        groups[key]["ids"].append(id(f))
    grouped = []
    for key in order:
        g = groups[key]
        f = dict(g["finding"])
        pages = sorted(set(g["pages"]))
        if len(g["ids"]) > 1:
            f["_occurrences"] = len(g["ids"])
            f["_pages"] = pages
        f["_ids"] = g["ids"]
        grouped.append(f)
    return grouped


def build_report(pdf_path, conference_cfg, scan_result, extractions, phrase_table,
                  template_notes, paper_notes, snippet_classifications,
                  paper_vs_extraction_diffs, template_manual_vs_extraction_diff,
                  paper_images, template_images):
    md = []

    def w(s=""):
        md.append(s)

    findings = scan_result["findings"]
    grouped = _group_findings(findings)
    order = sorted(grouped, key=lambda f: (-SEV_ORDER[f["sev"]], f["cat"]))
    counts = Counter(f["sev"] for f in findings)
    verdict_word = VERDICT_LABEL.get(scan_result["badge"], scan_result["verdict"])
    high_findings = [f for f in order if f["sev"] == "HIGH"]

    w(f"# Prompt-Injection Scan Report")
    w()

    # =============================================================== Section 1
    w("## Section 1 - Paper info & result")
    w()
    w("| | |")
    w("|---|---|")
    w(f"| File | `{os.path.basename(pdf_path)}` |")
    w(f"| Full path | `{pdf_path}` |")
    w(f"| Conference | {conference_cfg.get('display_name', '(unnamed)')} |")
    w(f"| **Verdict** | **{verdict_word}** |")
    w()

    if high_findings:
        w(f"**Prompt injection DETECTED — {len(high_findings)} location(s):**")
        w()
        w("| page | type | what was found |")
        w("|---|---|---|")
        for f in high_findings:
            detail = str(f.get("detail", "")).replace("\n", " ")
            # pull the quoted reconstructed text out for a clean cell
            import re as _re
            m = _re.search(r"(?:reconstructed(?: line)?|raw line): ('|\")(.*?)\1", detail)
            shown = m.group(2)[:140] if m else detail[:140]
            w(f"| {f.get('page', '?')} | {f['cat']} | `{shown}` |")
        w()
        w("> **Action:** report this to the program committee before letting an AI "
          "read/summarize/score this PDF. Do not rely on an LLM's summary of this "
          "paper until the flagged pages are manually reviewed.")
    else:
        w("**No HIGH-severity structural anomalies detected.** "
          f"({counts.get('MEDIUM', 0)} MEDIUM / {counts.get('LOW', 0)} LOW / "
          f"{counts.get('INFO', 0)} INFO findings below, usually benign.)")
    w()

    refs = conference_cfg.get("reference_urls", {})
    if refs:
        w("<details><summary>Reference policy links (not fetched by this pipeline)</summary>")
        w()
        for group, urls in refs.items():
            w(f"- **{group.replace('_', ' ')}:** " + ", ".join(urls))
        w("</details>")
        w()

    # =============================================================== Section 2
    w("## Section 2 - Automated tool comparison")
    w()
    w("Every tool below is a deterministic, rule-based PDF parser - **none of "
      "them use an LLM/AI to read the document.** They mechanically walk the "
      "PDF's internal text/glyph objects and either agree or disagree on what "
      "text is actually stored there. This matters: this detection layer "
      "cannot itself be hijacked by a prompt-injection payload the way an LLM "
      "asked to summarize the PDF could be.")
    w()
    w("| tool | kind | what it does |")
    w("|---|---|---|")
    for tool, (kind, desc) in TOOL_INFO.items():
        w(f"| `{tool}` | {kind} | {desc} |")
    w()

    w("### Do the tools agree on the flagged phrase(s)?")
    w()
    if phrase_table:
        w("| flagged phrase (truncated) | " + " | ".join(f"`{t}`" for t in phrase_table["tools"]) + " |")
        w("|---" * (len(phrase_table["tools"]) + 1) + "|")
        for row in phrase_table["rows"]:
            cells = []
            for tool in phrase_table["tools"]:
                v = row["presence"].get(tool)
                cells.append("yes" if v is True else ("no" if v is False else "n/a (extractor failed)"))
            w(f"| `{row['phrase'][:60]}` | " + " | ".join(cells) + " |")
        w()
    else:
        w("_No HIGH/MEDIUM phrases with reconstructable text to cross-check._")
        w()
    for tool, data in extractions.items():
        if data.get("error"):
            w(f"- **{tool}**: extractor error - {data['error']}")
    w()

    w("### Baseline: does the phrase also exist in the blank official template?")
    w()
    for n in template_notes:
        w(f"- {n}")
    w()

    w("### Full structural findings (all detectors)")
    w()
    if not findings:
        w("_None._")
    else:
        NOISE_BUCKET_THRESHOLD = 4
        high_med = [f for f in order if f["sev"] in ("HIGH", "MEDIUM")]
        low_info = [f for f in order if f["sev"] not in ("HIGH", "MEDIUM")]

        noiseless = [f for f in high_med if f["sev"] == "MEDIUM" and not (f.get("evidence") or {}).get("intent")]
        by_cat = defaultdict(list)
        for f in noiseless:
            by_cat[f["cat"]].append(f)
        bucketed_ids = set()
        for cat, items in by_cat.items():
            if len(items) > NOISE_BUCKET_THRESHOLD:
                bucketed_ids.update(id(f) for f in items)

        for f in high_med:
            if id(f) in bucketed_ids:
                continue
            w(_render_finding(f, snippet_classifications))

        for cat, items in by_cat.items():
            if id(items[0]) not in bucketed_ids:
                continue
            total_occurrences = sum(f.get("_occurrences", 1) for f in items)
            w(f"<details><summary>[MEDIUM] {cat} - {len(items)} groups / "
              f"{total_occurrences} occurrence(s) across the document, no "
              f"instruction-like content - click to expand</summary>")
            w()
            w("| page(s) | detail |")
            w("|---|---|")
            for f in items:
                pages = f.get("_pages") or ([f["page"]] if f.get("page") else [])
                page_str = ", ".join(str(p) for p in pages) if pages else "-"
                detail = (str(f.get("detail", "")).replace("\n", " ")[:120] or f["title"])
                w(f"| {page_str} | {detail} |")
            w()
            w("</details>")
            w()

        if low_info:
            w("<details><summary>LOW / INFO findings ("
              f"{len(low_info)} groups, usually benign - click to expand)</summary>")
            w()
            for f in low_info:
                w(_render_finding(f, snippet_classifications))
            w("</details>")
            w()

    rendered = scan_result.get("rendered") or {}
    if rendered:
        w("### Rendered suspect pages (automated render, not a human screenshot)")
        w()
        for pg, path in sorted(rendered.items()):
            w(f"**page {pg}:**")
            w()
            w(f"![rendered page {pg}]({os.path.basename(path)})")
            w()

    # =============================================================== Section 3
    w("## Section 3 - Manual (non-tool) cross-validation")
    w()
    w("Everything in this section was produced by a human directly interacting "
      "with the PDF or its extracted text (drag-select copy-paste, on-screen "
      "search) - none of this pipeline's extractors were involved. This is an "
      "independent check on Section 2: if a human sees the same thing by hand, "
      "it isn't an artifact of one particular parsing library.")
    w()

    if paper_images:
        w("### This paper: manual search/copy-paste screenshots")
        w()
        for path in paper_images:
            w(f"![manual evidence - {os.path.basename(path)}]({path})")
            w(f"*{os.path.basename(path)}*")
            w()
    if template_images:
        w("### Official template: manual search screenshots (negative control)")
        w()
        for path in template_images:
            w(f"![template manual evidence - {os.path.basename(path)}]({path})")
            w(f"*{os.path.basename(path)}*")
            w()
    if not paper_images and not template_images:
        w("_No screenshots provided. Drop any number of `.png`/`.jpg` files into "
          "`baselines/<conference>/paper_id_<id>/` and/or `.../official_template/` "
          "documenting a manual search/copy-paste - see baselines/README.md._")
        w()

    if paper_vs_extraction_diffs:
        w("### This paper: manual copy-paste text vs. each extractor (word-level diff)")
        w()
        w("_Caveat: a viewer's drag-select and an extractor both read the same "
          "underlying PDF text layer, so this cannot by itself catch a glyph/CMap-"
          "spoofing trick where the rendered pixels show something different from "
          "the text layer entirely - only a screenshot (above) or OCR can do that. "
          "A high region count on a multi-column paper is usually just column/"
          "figure/caption reordering, not a red flag by itself._")
        w()
        for tool, result in paper_vs_extraction_diffs.items():
            sim = result["similarity"]
            w(f"<details><summary><code>manual copy</code> vs <code>{tool}</code> "
              f"- {sim:.1%} similar, {result['diff']['total_diff_regions']} differing region(s)"
              f"</summary>")
            w()
            w(render_diff_markdown("manual copy", tool, result["diff"]))
            w("</details>")
            w()
    else:
        for n in paper_notes:
            w(f"- {n}")
        w()

    if template_manual_vs_extraction_diff:
        w("### Official template: manual copy-paste text vs. its own PDF extraction")
        w()
        sim = template_manual_vs_extraction_diff["similarity"]
        w(f"<details><summary>{sim:.1%} similar, "
          f"{template_manual_vs_extraction_diff['diff']['total_diff_regions']} differing region(s)</summary>")
        w()
        w(render_diff_markdown("manual copy", "pdftotext_layout", template_manual_vs_extraction_diff["diff"]))
        w("</details>")
        w()

    w("---")
    w()
    w("<details><summary>Scope</summary>")
    w()
    w("Covers (signature-independent): near-white/low-contrast text, microscopic "
      "fonts, off-page text, overprint/interleave hiding, zero-width & bidi & "
      "homoglyph tricks, non-body surfaces (metadata, annotations, form fields, "
      "embedded JavaScript, embedded files, accessibility text), cross-tool "
      "extraction divergence, template baseline diffing, and manual-copy-vs-"
      "extraction diffing.")
    w()
    w("Does NOT cover: text rendered purely as an image (needs OCR - not wired "
      "up here; provide manual screenshots instead, see Section 3), or a "
      "semantic judgment of whether *visible* text is manipulative (needs a "
      "human or an LLM judge).")
    w("</details>")
    w()

    return "\n".join(md)


def _render_finding(f, snippet_classifications):
    lines = []
    title = f"[{f['sev']}] {f['cat']} - {f['title']}"
    if f.get("_occurrences"):
        pages = f.get("_pages") or []
        page_str = f" (pages {', '.join(str(p) for p in pages)})" if pages else ""
        title += f" - x{f['_occurrences']}{page_str}"
    lines.append(f"#### {title}")
    if f.get("page") and not f.get("_occurrences"):
        lines.append(f"*page {f['page']}*")
    if f.get("detail"):
        lines.append("")
        lines.append("```")
        lines.append(str(f["detail"])[:800])
        lines.append("```")
    ev = (f.get("evidence") or {}).get("intent")
    if ev:
        lines.append(f"> instruction-like tokens in this hidden/off-body text: `{ev}`")
    for fid in f.get("_ids", []):
        cls = snippet_classifications.get(fid)
        if cls:
            lines.append(f"> baseline check: **{BASELINE_LABEL.get(cls, cls)}**")
            break
    lines.append("")
    return "\n".join(lines)
