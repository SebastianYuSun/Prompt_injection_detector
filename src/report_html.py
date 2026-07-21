"""
Styled, self-contained HTML report (same 3-section structure and same
underlying data as report.py's markdown builder, reused via _group_findings/
TOOL_INFO/VERDICT_LABEL/BASELINE_LABEL to avoid duplicating classification
logic).

Everything pulled out of the PDF is untrusted content - it is HTML-escaped
before being placed in the page. A malicious PDF should not be able to place
live markup in its own scan report.
"""
import html
import os
from collections import defaultdict

from .scanner import SEV_ORDER
from .report import _group_findings, TOOL_INFO, VERDICT_LABEL, BASELINE_LABEL

SEV_CLASS = {"HIGH": "sev-high", "MEDIUM": "sev-medium", "LOW": "sev-low", "INFO": "sev-info"}
VERDICT_CLASS = {"red": "sev-high", "orange": "sev-medium", "yellow": "sev-low",
                  "green": "sev-good", "warning": "sev-medium"}


def e(s):
    return html.escape(str(s if s is not None else ""), quote=True)


CSS = """
:root{
  --bg:#F6F3EC; --surface:#FFFFFF; --surface-2:#FBF8F1;
  --text:#24211B; --text-muted:#746C5D; --border:#E6E0D2;
  --accent:#C15F3C; --accent-soft:#F1E0D4;
  --high:#B3261E; --high-soft:#FBEAE7;
  --medium:#8A6200; --medium-soft:#FBF1D9;
  --low:#55677A; --low-soft:#EAEEF2;
  --info:#6B6459; --info-soft:#EFEBE1;
  --good:#3F7A55; --good-soft:#E7F2EA;
  --diff-add:#2F6B3D; --diff-add-bg:#E9F3EA;
  --diff-del:#A13B2E; --diff-del-bg:#FBEAE6;
  --font-serif: ui-serif, Georgia, 'Iowan Old Style', 'Palatino Linotype', 'Times New Roman', serif;
  --font-sans: -apple-system, BlinkMacSystemFont, 'Segoe UI', 'Helvetica Neue', Arial, sans-serif;
  --font-mono: ui-monospace, 'SF Mono', 'Cascadia Code', Menlo, Consolas, monospace;
}
@media (prefers-color-scheme: dark){
  :root{
    --bg:#1B1913; --surface:#221F19; --surface-2:#2A261E;
    --text:#ECE6D9; --text-muted:#A79A85; --border:#3A3428;
    --accent:#E2916B; --accent-soft:#3A2A20;
    --high:#F2857A; --high-soft:#3B211D;
    --medium:#E3B355; --medium-soft:#362B16;
    --low:#9FB0C0; --low-soft:#232A30;
    --info:#B4A991; --info-soft:#2A251C;
    --good:#7FBE96; --good-soft:#1E2B22;
    --diff-add:#8FCB9C; --diff-add-bg:#1E2B21;
    --diff-del:#E39288; --diff-del-bg:#332120;
  }
}
:root[data-theme="dark"]{
  --bg:#1B1913; --surface:#221F19; --surface-2:#2A261E;
  --text:#ECE6D9; --text-muted:#A79A85; --border:#3A3428;
  --accent:#E2916B; --accent-soft:#3A2A20;
  --high:#F2857A; --high-soft:#3B211D;
  --medium:#E3B355; --medium-soft:#362B16;
  --low:#9FB0C0; --low-soft:#232A30;
  --info:#B4A991; --info-soft:#2A251C;
  --good:#7FBE96; --good-soft:#1E2B22;
  --diff-add:#8FCB9C; --diff-add-bg:#1E2B21;
  --diff-del:#E39288; --diff-del-bg:#332120;
}
:root[data-theme="light"]{
  --bg:#F6F3EC; --surface:#FFFFFF; --surface-2:#FBF8F1;
  --text:#24211B; --text-muted:#746C5D; --border:#E6E0D2;
  --accent:#C15F3C; --accent-soft:#F1E0D4;
  --high:#B3261E; --high-soft:#FBEAE7;
  --medium:#8A6200; --medium-soft:#FBF1D9;
  --low:#55677A; --low-soft:#EAEEF2;
  --info:#6B6459; --info-soft:#EFEBE1;
  --good:#3F7A55; --good-soft:#E7F2EA;
  --diff-add:#2F6B3D; --diff-add-bg:#E9F3EA;
  --diff-del:#A13B2E; --diff-del-bg:#FBEAE6;
}
*{box-sizing:border-box;}
body{
  margin:0; background:var(--bg); color:var(--text);
  font-family:var(--font-sans); line-height:1.55; font-size:16px;
  -webkit-font-smoothing:antialiased;
}
.wrap{max-width:880px; margin:0 auto; padding:56px 24px 96px;}
.eyebrow{
  font-family:var(--font-sans); font-size:12.5px; font-weight:600;
  letter-spacing:.08em; text-transform:uppercase; color:var(--accent);
  margin:0 0 8px;
}
h1{
  font-family:var(--font-serif); font-weight:500; font-size:32px;
  margin:0 0 4px; text-wrap:balance; letter-spacing:-.01em;
}
h2{
  font-family:var(--font-serif); font-weight:500; font-size:23px;
  margin:0 0 6px; text-wrap:balance;
}
h3{font-family:var(--font-sans); font-weight:600; font-size:15px; margin:0 0 10px;}
p{margin:0 0 12px; max-width:68ch;}
.muted{color:var(--text-muted);}
.mono{font-family:var(--font-mono); font-size:.92em;}
a{color:var(--accent);}

header.top{
  display:flex; flex-direction:column; gap:14px;
  padding-bottom:32px; margin-bottom:40px; border-bottom:1px solid var(--border);
}
.path{color:var(--text-muted); font-size:13.5px; word-break:break-all;}
.meta-row{display:flex; flex-wrap:wrap; align-items:center; gap:10px 16px;}
.pill{
  display:inline-flex; align-items:center; gap:8px;
  padding:6px 14px; border-radius:999px; font-weight:600; font-size:14px;
  font-family:var(--font-sans);
}
.pill .dot{width:8px; height:8px; border-radius:50%; background:currentColor;}
.sev-high{color:var(--high); background:var(--high-soft);}
.sev-medium{color:var(--medium); background:var(--medium-soft);}
.sev-low{color:var(--low); background:var(--low-soft);}
.sev-info{color:var(--info); background:var(--info-soft);}
.sev-good{color:var(--good); background:var(--good-soft);}

.chips{display:flex; flex-wrap:wrap; gap:8px;}
.chip{
  font-family:var(--font-sans); font-size:12.5px; font-weight:600;
  padding:4px 10px; border-radius:7px; font-variant-numeric:tabular-nums;
}

.callout{
  border-left:3px solid var(--high); background:var(--high-soft);
  padding:14px 18px; border-radius:0 8px 8px 0; font-size:14.5px;
}
.callout.good{border-left-color:var(--good); background:var(--good-soft);}
.callout strong{font-weight:700;}

section.block{margin:44px 0;}
section.block > p.intro{color:var(--text-muted); font-size:14.5px;}

table{width:100%; border-collapse:collapse; font-size:14px;}
th{
  text-align:left; font-size:11.5px; text-transform:uppercase; letter-spacing:.05em;
  color:var(--text-muted); font-weight:600; padding:8px 10px; border-bottom:1px solid var(--border);
}
td{padding:9px 10px; border-bottom:1px solid var(--border); vertical-align:top;}
tr:last-child td{border-bottom:none;}
.table-wrap{overflow-x:auto; border:1px solid var(--border); border-radius:10px; background:var(--surface);}
.table-wrap table{margin:0;}
td.mono, th.mono{font-variant-numeric:tabular-nums;}

.dot-yes{display:inline-block; width:9px; height:9px; border-radius:50%; background:var(--good);}
.dot-no{display:inline-block; width:9px; height:9px; border-radius:50%; background:var(--border);}

.card{
  background:var(--surface); border:1px solid var(--border); border-left:4px solid var(--info);
  border-radius:0 10px 10px 0; padding:14px 18px; margin-bottom:12px;
}
.card.sev-high{border-left-color:var(--high);}
.card.sev-medium{border-left-color:var(--medium);}
.card.sev-low{border-left-color:var(--low);}
.card.sev-info{border-left-color:var(--info);}
.card-title{font-weight:600; font-size:14.5px; margin-bottom:2px;}
.card-sub{color:var(--text-muted); font-size:12.5px; margin-bottom:8px;}
pre{
  background:var(--surface-2); border:1px solid var(--border); border-radius:8px;
  padding:10px 12px; overflow-x:auto; font-family:var(--font-mono); font-size:12.8px;
  margin:8px 0; white-space:pre-wrap; word-break:break-word;
}
.badge-baseline{
  display:inline-block; margin-top:6px; font-size:12px; padding:3px 9px;
  border-radius:6px; background:var(--info-soft); color:var(--info); font-weight:600;
}
.badge-baseline.artifact{background:var(--good-soft); color:var(--good);}
.badge-baseline.specific{background:var(--high-soft); color:var(--high);}

details{
  border:1px solid var(--border); border-radius:10px; background:var(--surface);
  padding:0; margin-bottom:12px; overflow:hidden;
}
details > summary{
  cursor:pointer; padding:12px 16px; font-weight:600; font-size:14px;
  list-style:none; display:flex; align-items:center; gap:8px;
}
details > summary::-webkit-details-marker{display:none;}
details > summary::before{
  content:"›"; display:inline-block; transition:transform .15s ease;
  color:var(--accent); font-size:16px; font-weight:700;
}
details[open] > summary::before{transform:rotate(90deg);}
details > summary + *{margin-top:0;}
details .details-body{padding:0 16px 16px;}

.tool-name{font-family:var(--font-mono); font-size:13px;}
.kind-tag{
  display:inline-block; white-space:nowrap;
  font-size:11px; font-weight:700; letter-spacing:.03em; text-transform:uppercase;
  color:var(--accent); background:var(--accent-soft); padding:2px 8px; border-radius:6px;
}

.gallery{display:grid; grid-template-columns:repeat(auto-fit,minmax(260px,1fr)); gap:16px;}
figure{margin:0; border:1px solid var(--border); border-radius:10px; overflow:hidden; background:var(--surface);}
figure img{display:block; width:100%; height:auto;}
figcaption{padding:8px 12px; font-size:12px; color:var(--text-muted); font-family:var(--font-mono); border-top:1px solid var(--border);}

.diffline{display:block; padding:1px 0;}
.diffline.add{background:var(--diff-add-bg); color:var(--diff-add);}
.diffline.del{background:var(--diff-del-bg); color:var(--diff-del);}
.diffline.ctx{color:var(--text-muted);}
.diff-region{margin-bottom:14px;}
.diff-region .region-label{font-size:11.5px; color:var(--text-muted); margin-bottom:4px; font-weight:600;}

footer.scope{
  margin-top:56px; padding-top:20px; border-top:1px solid var(--border);
  color:var(--text-muted); font-size:13px;
}
"""


def _pill(text, cls):
    return f'<span class="pill {cls}"><span class="dot"></span>{e(text)}</span>'


def _chip(label, count, cls):
    return f'<span class="chip {cls}">{count} {e(label)}</span>'


def _baseline_badge(cls_key):
    if not cls_key:
        return ""
    css = {"template_artifact": "artifact", "submission_specific": "specific",
           "baseline_unavailable": ""}.get(cls_key, "")
    return f'<span class="badge-baseline {css}">{e(BASELINE_LABEL.get(cls_key, cls_key))}</span>'


def _finding_card(f, snippet_classifications):
    sev_cls = SEV_CLASS.get(f["sev"], "sev-info")
    title = f"[{f['sev']}] {f['cat']} — {f['title']}"
    if f.get("_occurrences"):
        pages = f.get("_pages") or []
        page_str = f" (pages {', '.join(str(p) for p in pages)})" if pages else ""
        title += f" · ×{f['_occurrences']}{page_str}"
    sub = f"page {f['page']}" if f.get("page") and not f.get("_occurrences") else ""
    parts = [f'<div class="card {sev_cls}">', f'<div class="card-title">{e(title)}</div>']
    if sub:
        parts.append(f'<div class="card-sub">{e(sub)}</div>')
    if f.get("detail"):
        parts.append(f"<pre>{e(str(f['detail'])[:800])}</pre>")
    ev = (f.get("evidence") or {}).get("intent")
    if ev:
        parts.append(f'<div class="card-sub">instruction-like tokens: <span class="mono">{e(ev)}</span></div>')
    for fid in f.get("_ids", []):
        cls = snippet_classifications.get(fid)
        if cls:
            parts.append(_baseline_badge(cls))
            break
    parts.append("</div>")
    return "\n".join(parts)


def _diff_html(label_a, label_b, diff_result):
    if diff_result["identical"]:
        return f'<p class="muted">{e(label_a)} and {e(label_b)} are word-for-word identical.</p>'
    total = diff_result["total_diff_regions"]
    shown = len(diff_result["blocks"])
    note = (f"{total} differing regions found; showing the {shown} largest."
            if shown < total else f"{total} differing region(s) found.")
    parts = [f'<p class="muted" style="font-size:13px">{e(note)}</p>']
    for i, blk in enumerate(diff_result["blocks"], 1):
        parts.append('<div class="diff-region">')
        parts.append(f'<div class="region-label">Region {i}</div><pre>')
        if blk["context_before"]:
            parts.append(f'<span class="diffline ctx">  … {e(blk["context_before"])}</span>')
        if blk["removed"]:
            parts.append(f'<span class="diffline del">- [only in {e(label_a)}] {e(blk["removed"])}</span>')
        if blk["added"]:
            parts.append(f'<span class="diffline add">+ [only in {e(label_b)}] {e(blk["added"])}</span>')
        if blk["context_after"]:
            parts.append(f'<span class="diffline ctx">  {e(blk["context_after"])} …</span>')
        parts.append('</pre></div>')
    return "\n".join(parts)


def build_html_report(pdf_path, conference_cfg, scan_result, extractions, phrase_table,
                       template_notes, paper_notes, snippet_classifications,
                       paper_vs_extraction_diffs, template_manual_vs_extraction_diff,
                       paper_images, template_images):
    from collections import Counter

    findings = scan_result["findings"]
    grouped = _group_findings(findings)
    order = sorted(grouped, key=lambda f: (-SEV_ORDER[f["sev"]], f["cat"]))
    counts = Counter(f["sev"] for f in findings)
    verdict_word = VERDICT_LABEL.get(scan_result["badge"], scan_result["verdict"])
    verdict_cls = VERDICT_CLASS.get(scan_result["badge"], "sev-info")
    high_findings = [f for f in order if f["sev"] == "HIGH"]

    parts = []

    def w(s):
        parts.append(s)

    # ---------------------------------------------------------------- head
    w(f"<!doctype html><html><head><meta charset='utf-8'>")
    w(f"<title>Scan report — {e(os.path.basename(pdf_path))}</title>")
    w(f"<style>{CSS}</style></head><body><div class='wrap'>")

    # ---------------------------------------------------------------- header
    w("<header class='top'>")
    w(f"<div class='eyebrow'>Prompt-Injection Scan Report</div>")
    w(f"<h1>{e(os.path.basename(pdf_path))}</h1>")
    w(f"<div class='path mono'>{e(pdf_path)}</div>")
    w("<div class='meta-row'>")
    w(_pill(verdict_word, verdict_cls))
    w(f"<span class='muted' style='font-size:14px'>{e(conference_cfg.get('display_name', ''))}</span>")
    w("</div>")
    w("<div class='chips'>")
    w(_chip("HIGH", counts.get("HIGH", 0), "sev-high" if counts.get("HIGH") else "sev-info"))
    w(_chip("MEDIUM", counts.get("MEDIUM", 0), "sev-medium" if counts.get("MEDIUM") else "sev-info"))
    w(_chip("LOW", counts.get("LOW", 0), "sev-low" if counts.get("LOW") else "sev-info"))
    w(_chip("INFO", counts.get("INFO", 0), "sev-info"))
    w("</div>")
    w("</header>")

    # ================================================================ Section 1
    w("<section class='block'>")
    w("<div class='eyebrow'>Section 1</div><h2>Paper info &amp; result</h2>")
    if high_findings:
        w(f"<p><strong>Prompt injection DETECTED — {len(high_findings)} location(s).</strong></p>")
        w("<div class='table-wrap'><table><tr><th>Page</th><th>Type</th><th>What was found</th></tr>")
        import re as _re
        for f in high_findings:
            detail = str(f.get("detail", "")).replace("\n", " ")
            m = _re.search(r"(?:reconstructed(?: line)?|raw line): ('|\")(.*?)\1", detail)
            shown = m.group(2)[:140] if m else detail[:140]
            w(f"<tr><td class='mono'>{e(f.get('page','?'))}</td><td>{e(f['cat'])}</td>"
              f"<td class='mono'>{e(shown)}</td></tr>")
        w("</table></div>")
        w("<div class='callout' style='margin-top:14px'><strong>Action:</strong> report this to the "
          "program committee before letting an AI read/summarize/score this PDF. Do not rely on an "
          "LLM's summary of this paper until the flagged pages are manually reviewed.</div>")
    else:
        w(f"<div class='callout good'><strong>No HIGH-severity structural anomalies detected.</strong> "
          f"({counts.get('MEDIUM',0)} MEDIUM / {counts.get('LOW',0)} LOW / {counts.get('INFO',0)} INFO "
          f"findings below, usually benign.)</div>")

    refs = conference_cfg.get("reference_urls", {})
    if refs:
        w("<details style='margin-top:16px'><summary>Reference policy links</summary><div class='details-body'>")
        for group, urls in refs.items():
            links = ", ".join(f"<a href='{e(u)}'>{e(u)}</a>" for u in urls)
            w(f"<p style='font-size:13.5px'><strong>{e(group.replace('_',' '))}:</strong> {links}</p>")
        w("</div></details>")
    w("</section>")

    # ================================================================ Section 2
    w("<section class='block'>")
    w("<div class='eyebrow'>Section 2</div><h2>Automated tool comparison</h2>")
    w("<p class='intro'>Every tool below is a deterministic, rule-based PDF parser — "
      "<strong>none of them use an LLM/AI to read the document.</strong> They mechanically walk the "
      "PDF's internal text/glyph objects and either agree or disagree on what text is actually stored "
      "there. This detection layer cannot itself be hijacked by a prompt-injection payload the way an "
      "LLM asked to summarize the PDF could be.</p>")

    w("<div class='table-wrap'><table><tr><th>Tool</th><th>Kind</th><th>What it does</th></tr>")
    for tool, (kind, desc) in TOOL_INFO.items():
        w(f"<tr><td class='tool-name'>{e(tool)}</td><td><span class='kind-tag'>{e(kind)}</span></td>"
          f"<td class='muted'>{e(desc)}</td></tr>")
    w("</table></div>")

    w("<h3 style='margin-top:26px'>Do the tools agree on the flagged phrase(s)?</h3>")
    if phrase_table:
        w("<div class='table-wrap'><table><tr><th>Flagged phrase</th>")
        for t in phrase_table["tools"]:
            w(f"<th class='mono'>{e(t)}</th>")
        w("</tr>")
        for row in phrase_table["rows"]:
            w(f"<tr><td class='mono'>{e(row['phrase'][:60])}</td>")
            for tool in phrase_table["tools"]:
                v = row["presence"].get(tool)
                dot = "dot-yes" if v is True else "dot-no"
                label = "yes" if v is True else ("no" if v is False else "n/a")
                w(f"<td><span class='{dot}'></span> {e(label)}</td>")
            w("</tr>")
        w("</table></div>")
    else:
        w("<p class='muted'>No HIGH/MEDIUM phrases with reconstructable text to cross-check.</p>")
    for tool, data in extractions.items():
        if data.get("error"):
            w(f"<p class='muted' style='font-size:13px'><strong>{e(tool)}</strong>: extractor error — {e(data['error'])}</p>")

    w("<h3 style='margin-top:26px'>Baseline: does the phrase also exist in the blank official template?</h3>")
    w("<ul class='muted' style='font-size:13.5px'>")
    for n in template_notes:
        w(f"<li>{e(n)}</li>")
    w("</ul>")

    w("<h3 style='margin-top:26px'>Full structural findings (all detectors)</h3>")
    if not findings:
        w("<p class='muted'>None.</p>")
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
            w(_finding_card(f, snippet_classifications))

        for cat, items in by_cat.items():
            if id(items[0]) not in bucketed_ids:
                continue
            total_occurrences = sum(f.get("_occurrences", 1) for f in items)
            w(f"<details><summary>[MEDIUM] {e(cat)} — {len(items)} groups / "
              f"{total_occurrences} occurrence(s), no instruction-like content</summary>"
              f"<div class='details-body'><div class='table-wrap'><table><tr><th>Page(s)</th><th>Detail</th></tr>")
            for f in items:
                pages = f.get("_pages") or ([f["page"]] if f.get("page") else [])
                page_str = ", ".join(str(p) for p in pages) if pages else "-"
                detail = (str(f.get("detail", "")).replace("\n", " ")[:120] or f["title"])
                w(f"<tr><td class='mono'>{e(page_str)}</td><td class='muted'>{e(detail)}</td></tr>")
            w("</table></div></div></details>")

        if low_info:
            w(f"<details><summary>LOW / INFO findings ({len(low_info)} groups, usually benign)</summary>"
              f"<div class='details-body'>")
            for f in low_info:
                w(_finding_card(f, snippet_classifications))
            w("</div></details>")

    rendered = scan_result.get("rendered") or {}
    if rendered:
        w("<h3 style='margin-top:26px'>Rendered suspect pages (automated render, not a human screenshot)</h3>")
        w("<div class='gallery'>")
        for pg, path in sorted(rendered.items()):
            w(f"<figure><img src='{e(os.path.basename(path))}' alt='rendered page {pg}'>"
              f"<figcaption>page {pg}</figcaption></figure>")
        w("</div>")
    w("</section>")

    # ================================================================ Section 3
    w("<section class='block'>")
    w("<div class='eyebrow'>Section 3</div><h2>Manual (non-tool) cross-validation</h2>")
    w("<p class='intro'>Everything here was produced by a human directly interacting with the PDF or "
      "its extracted text (drag-select copy-paste, on-screen search) — none of this pipeline's "
      "extractors were involved. An independent check on Section 2: if a human sees the same thing "
      "by hand, it isn't an artifact of one particular parsing library.</p>")

    if paper_images:
        w("<h3>This paper: manual search/copy-paste screenshots</h3><div class='gallery'>")
        for path in paper_images:
            w(f"<figure><img src='{e(path)}' alt='manual evidence'><figcaption>{e(os.path.basename(path))}</figcaption></figure>")
        w("</div>")
    if template_images:
        w("<h3 style='margin-top:20px'>Official template: manual search screenshots (negative control)</h3><div class='gallery'>")
        for path in template_images:
            w(f"<figure><img src='{e(path)}' alt='template manual evidence'><figcaption>{e(os.path.basename(path))}</figcaption></figure>")
        w("</div>")
    if not paper_images and not template_images:
        w("<p class='muted'>No screenshots provided. Drop any number of <code>.png</code>/<code>.jpg</code> "
          "files into <code>baselines/&lt;conference&gt;/paper_id_&lt;id&gt;/</code> and/or "
          "<code>.../official_template/</code> — see baselines/README.md.</p>")

    if paper_vs_extraction_diffs:
        w("<h3 style='margin-top:26px'>This paper: manual copy-paste text vs. each extractor (word-level diff)</h3>")
        w("<p class='muted' style='font-size:13px'>Caveat: a viewer's drag-select and an extractor both read "
          "the same underlying PDF text layer, so this cannot by itself catch a glyph/CMap-spoofing trick "
          "where the rendered pixels show something different from the text layer entirely — only a "
          "screenshot (above) or OCR can do that. A high region count on a multi-column paper is usually "
          "just column/figure/caption reordering, not a red flag by itself.</p>")
        for tool, result in paper_vs_extraction_diffs.items():
            sim = result["similarity"]
            w(f"<details><summary>manual copy vs {e(tool)} — {sim:.1%} similar, "
              f"{result['diff']['total_diff_regions']} differing region(s)</summary>"
              f"<div class='details-body'>{_diff_html('manual copy', tool, result['diff'])}</div></details>")
    else:
        w("<ul class='muted' style='font-size:13.5px'>")
        for n in paper_notes:
            w(f"<li>{e(n)}</li>")
        w("</ul>")

    if template_manual_vs_extraction_diff:
        w("<h3 style='margin-top:26px'>Official template: manual copy-paste text vs. its own PDF extraction</h3>")
        sim = template_manual_vs_extraction_diff["similarity"]
        w(f"<details><summary>{sim:.1%} similar, "
          f"{template_manual_vs_extraction_diff['diff']['total_diff_regions']} differing region(s)</summary>"
          f"<div class='details-body'>"
          f"{_diff_html('manual copy', 'pdftotext_layout', template_manual_vs_extraction_diff['diff'])}"
          f"</div></details>")
    w("</section>")

    # ---------------------------------------------------------------- footer
    w("<footer class='scope'>")
    w("<p><strong>Scope.</strong> Covers: near-white/low-contrast text, microscopic fonts, off-page text, "
      "overprint/interleave hiding, zero-width &amp; bidi &amp; homoglyph tricks, non-body surfaces "
      "(metadata, annotations, form fields, embedded JavaScript, embedded files, accessibility text), "
      "cross-tool extraction divergence, template baseline diffing, and manual-copy-vs-extraction diffing. "
      "Does not cover text rendered purely as an image (needs OCR — provide manual screenshots instead, "
      "see Section 3), or a semantic judgment of whether visible text is manipulative (needs a human or "
      "an LLM judge).</p>")
    w("</footer>")

    w("</div></body></html>")
    return "\n".join(parts)
