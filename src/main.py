#!/usr/bin/env python3
"""
CLI entrypoint.

    python -m src.main /path/to/12345.pdf --conference neurips2026

The paper ID is derived from the PDF's filename stem (12345.pdf -> "12345")
and used to look up baselines/<conference>/paper_id_12345/ for your manual
copy-paste comparison. That folder and the CLI pdf's filename stem must
match. See baselines/README.md for the expected layout.

Writes report.md and report.html to <output_dir>/<conference>/<paper_stem>/
plus any rendered suspect-page PNGs next to them. <output_dir> is gitignored
(see .gitignore) - reports are never committed.

The paper itself is read from wherever you point the CLI argument; it is
never copied into this repo by this script.
"""
import argparse
import os
import re
import shutil
import sys

import yaml

from .scanner import run_structural_scan
from .extractors import extract_all, phrase_presence
from .baseline import load_official_template, load_paper_manual_copy, classify_snippet
from .compare import diff_blocks, similarity_ratio
from .report import build_report
from .report_html import build_html_report

HIGH_MEDIUM = {"HIGH", "MEDIUM"}
SNIPPET_RE = re.compile(r"(?:reconstructed(?: line)?|raw line): ('|\")(.*?)\1", re.S)


def _extract_snippet(detail):
    if not detail:
        return None
    m = SNIPPET_RE.search(detail)
    if m:
        return m.group(2)
    return None


def _copy_evidence_images(images, paper_out_dir, subdir):
    """Copy manual-evidence screenshots into the report's output folder so
    the markdown's relative image links work, and return their new
    report-relative paths."""
    if not images:
        return []
    target_dir = os.path.join(paper_out_dir, "manual_evidence", subdir)
    os.makedirs(target_dir, exist_ok=True)
    copied = []
    for src in images:
        base = os.path.basename(src)
        shutil.copy2(src, os.path.join(target_dir, base))
        copied.append(os.path.join("manual_evidence", subdir, base))
    return copied


def main():
    ap = argparse.ArgumentParser(description="PDF prompt-injection scan pipeline")
    ap.add_argument("pdf", help="path to the PDF under review (never copied into this repo)")
    ap.add_argument("--conference", default=None,
                     help="key under config/config.yaml to use (default: first entry)")
    ap.add_argument("--config", default=os.path.join(os.path.dirname(__file__), "..", "config", "config.yaml"))
    args = ap.parse_args()

    if not os.path.isfile(args.pdf):
        print(f"[FATAL] not a file: {args.pdf}", file=sys.stderr)
        sys.exit(2)

    with open(args.config, encoding="utf-8") as f:
        full_cfg = yaml.safe_load(f)

    conf_key = args.conference or next(iter(full_cfg))
    if conf_key not in full_cfg:
        print(f"[FATAL] unknown --conference {conf_key!r}; available: {list(full_cfg)}", file=sys.stderr)
        sys.exit(2)
    conf_cfg = full_cfg[conf_key]

    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    output_dir = os.path.join(repo_root, conf_cfg.get("output_dir", "output"))
    paper_id = os.path.splitext(os.path.basename(args.pdf))[0]
    paper_out_dir = os.path.join(output_dir, conf_key, paper_id)
    os.makedirs(paper_out_dir, exist_ok=True)

    print(f"[1/5] structural scan ...")
    scan_result = run_structural_scan(args.pdf, render_dir=paper_out_dir)
    print(f"      verdict: {scan_result['verdict']}")

    print(f"[2/5] cross-tool extraction ...")
    extractions = extract_all(args.pdf)
    for tool, data in extractions.items():
        status = "ok" if data.get("text") is not None else f"FAILED: {data.get('error')}"
        print(f"      {tool}: {status}")

    baseline_root = os.path.join(repo_root, conf_cfg.get("baseline_root", ""))

    print(f"[3/5] baseline: official template ...")
    template_baseline = load_official_template(baseline_root)
    for n in template_baseline["notes"]:
        print(f"      {n}")

    print(f"[4/5] baseline: paper manual copy (paper_id_{paper_id}) ...")
    paper_baseline = load_paper_manual_copy(baseline_root, paper_id)
    for n in paper_baseline["notes"]:
        print(f"      {n}")

    print(f"[5/5] building report ...")

    # HIGH/MEDIUM structural findings -> classify against the template baseline
    snippet_classifications = {}
    phrase_rows = []
    tools = list(extractions.keys())
    for f in scan_result["findings"]:
        if f["sev"] not in HIGH_MEDIUM:
            continue
        snippet = _extract_snippet(f.get("detail"))
        if not snippet or len(snippet) < 8:
            continue
        snippet_classifications[id(f)] = classify_snippet(template_baseline, snippet)
        phrase_rows.append({
            "phrase": snippet,
            "presence": phrase_presence(extractions, snippet),
        })

    # manual copy (this paper) vs each extractor
    paper_vs_extraction_diffs = {}
    if paper_baseline["manual_text"]:
        for tool, data in extractions.items():
            if data.get("text") is None:
                continue
            paper_vs_extraction_diffs[tool] = {
                "diff": diff_blocks(paper_baseline["manual_text"], data["text"]),
                "similarity": similarity_ratio(paper_baseline["manual_text"], data["text"]),
            }

    # manual copy (template) vs template's own pdftotext_layout extraction
    template_manual_vs_extraction_diff = None
    if template_baseline["manual_text"] and template_baseline["pdf_extractions"]:
        layout_text = template_baseline["pdf_extractions"].get("pdftotext_layout", {}).get("text")
        if layout_text is not None:
            template_manual_vs_extraction_diff = {
                "diff": diff_blocks(template_baseline["manual_text"], layout_text),
                "similarity": similarity_ratio(template_baseline["manual_text"], layout_text),
            }

    paper_images = _copy_evidence_images(paper_baseline.get("images"), paper_out_dir, "paper")
    template_images = _copy_evidence_images(template_baseline.get("images"), paper_out_dir, "official_template")

    report_kwargs = dict(
        pdf_path=args.pdf,
        conference_cfg=conf_cfg,
        scan_result=scan_result,
        extractions=extractions,
        phrase_table={"tools": tools, "rows": phrase_rows} if phrase_rows else None,
        template_notes=template_baseline["notes"],
        paper_notes=paper_baseline["notes"],
        snippet_classifications=snippet_classifications,
        paper_vs_extraction_diffs=paper_vs_extraction_diffs,
        template_manual_vs_extraction_diff=template_manual_vs_extraction_diff,
        paper_images=paper_images,
        template_images=template_images,
    )

    md_path = os.path.join(paper_out_dir, "report.md")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(build_report(**report_kwargs))

    html_path = os.path.join(paper_out_dir, "report.html")
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(build_html_report(**report_kwargs))

    print(f"\nOK - markdown report: {md_path}")
    print(f"OK - html report:     {html_path}")
    print(f"Verdict: {scan_result['verdict']}")


if __name__ == "__main__":
    main()
