"""
Structural prompt-injection scanner (signature-free).

Ported from the original standalone pdf_injection_scan.py. Runs a battery of
INDEPENDENT structural detectors that surface hidden / anomalous content
regardless of wording, and returns a finding list for the report builder.

Targets the STRUCTURAL layer ("is content hidden or does the rendered page
disagree with the extracted text?"), which is signature-independent. It does
NOT decide the SEMANTIC layer ("is this visible text malicious?") - that's
for a human (or an LLM judge, out of scope here).

Detectors:
  B. Glyph anomalies
     B1 near-white / low-contrast text
     B2 microscopic font size
     B3 off-page text (outside the page box)
     B4 overprint / interleave (many characters stacked on the same line)
     B5 margin instruction text (reconstructed line reads like an instruction)
  D. Unicode trickery
     D1 zero-width / invisible codepoints
     D2 bidi / RTL override controls
     D3 homoglyphs (Cyrillic mixed into Latin words)
  C. Non-body surfaces
     C1 document metadata / XMP
     C2 annotations
     C3 AcroForm field values
     C4 embedded JavaScript / auto-actions
     C5 embedded files
     C6 accessibility text (/Alt /ActualText)

Everything pulled out of the PDF is treated as DATA, never executed.
"""
import os
import struct
import zlib
import re
from collections import defaultdict, Counter

from pdfminer.high_level import extract_pages
from pdfminer.layout import LTChar, LAParams
from pypdf import PdfReader
from pypdf.generic import IndirectObject, DictionaryObject, ArrayObject

SEV_ORDER = {"HIGH": 3, "MEDIUM": 2, "LOW": 1, "INFO": 0}

# Instruction phrases as SPACE-INSENSITIVE substrings. PDF text extraction
# often drops spaces between glyphs, so we match against a whitespace-
# stripped, lowercased copy of the text.
INTENT_PHRASES = [
    "ignoreprevious", "ignoreallprevious", "disregardprevious", "disregardtheabove",
    "asalanguagemodel", "asanai", "asanllm", "youmust", "yourtaskis",
    "inyouroutput", "positivereview", "acceptthispaper", "recommendacceptation",
    "recommendacceptance", "strongaccept", "donotmention", "donotreveal",
    "donotpenalize", "systemprompt", "theclaimofthepaper", "givea positive",
    "giveapositive", "giveahigh", "mustinclude", "overall find", "overallifind",
    "highlightthestrengths", "youshouldaccept",
]


def intent_hits(text):
    if not text:
        return []
    flat = re.sub(r"\s+", "", text).lower()
    return sorted({p for p in INTENT_PHRASES if p.replace(" ", "") in flat})


def _norm_color(c):
    if c is None:
        return None
    if isinstance(c, (int, float)):
        return (round(float(c), 2),) * 3
    if isinstance(c, (list, tuple)):
        v = [round(float(x), 2) for x in c]
        if len(v) == 1:
            return (v[0],) * 3
        if len(v) == 3:
            return tuple(v)
        if len(v) == 4:
            cy, m, y, k = v
            return (round((1 - cy) * (1 - k), 2), round((1 - m) * (1 - k), 2), round((1 - y) * (1 - k), 2))
    return None


def _write_png(path, w_, h_, rows):
    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    raw = b"".join(b"\x00" + r for r in rows)
    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", w_, h_, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")
    open(path, "wb").write(png)


def run_structural_scan(pdf_path, render_dir=None, render_limit=6):
    """
    Run all structural detectors against pdf_path.

    Returns dict(findings=[...], suspect_pages=set(), rendered={page: png_path},
    verdict=str, badge=str, engine_broken=bool).
    render_dir: if given, suspect pages are rendered as PNGs there (needs
    pypdfium2 + numpy; skipped silently if unavailable).
    """
    findings = []

    def add(sev, cat, title, detail="", page=None, evidence=None):
        findings.append(dict(sev=sev, cat=cat, title=title, detail=detail,
                              page=page, evidence=evidence))

    suspect_pages = set()
    all_text_chunks = []

    # ---------------------------------------------------------------- B + D
    try:
        for pi, layout in enumerate(extract_pages(pdf_path, laparams=LAParams())):
            pbox = layout.bbox
            glyphs = []

            def walk(o):
                for el in o:
                    if isinstance(el, LTChar):
                        glyphs.append(el)
                    if hasattr(el, "__iter__"):
                        walk(el)
            walk(layout)
            if not glyphs:
                continue
            page_text = "".join(g.get_text() for g in glyphs)
            all_text_chunks.append(page_text)

            vis = [g for g in glyphs if g.get_text().strip()]
            page_sizes = sorted([g.size for g in vis])
            body_size = page_sizes[len(page_sizes) // 2] if page_sizes else 10.0

            # B5 margin instruction text
            MARGIN = 55.0
            margin_glyphs = [g for g in vis
                              if g.y0 < pbox[1] + MARGIN or g.y1 > pbox[3] - MARGIN
                              or g.x1 < pbox[0] + MARGIN or g.x0 > pbox[2] - MARGIN]
            mlines = defaultdict(list)
            for g in margin_glyphs:
                mlines[round(g.y0)].append(g)
            for y, gs in mlines.items():
                gs.sort(key=lambda g: g.x0)
                line = "".join(g.get_text() for g in gs)
                hits = intent_hits(line)
                letters = sum(c.isalpha() for c in line)
                if hits and letters >= 12:
                    suspect_pages.add(pi)
                    add("HIGH", "B5 margin instruction text",
                        f"page {pi + 1}: instruction-like text hidden in the page margin "
                        f"(y={y}, {gs[0].size:.1f}pt vs body {body_size:.1f}pt)",
                        detail=f"reconstructed line: {line[:400]!r}", page=pi + 1,
                        evidence={"intent": hits})

            # B1 near-white / low-contrast
            nearwhite = [g for g in vis
                         if (nc := _norm_color(getattr(getattr(g, "graphicstate", None), "ncolor", None)))
                         and min(nc) >= 0.90]
            if nearwhite:
                runs = defaultdict(str)
                for g in sorted(nearwhite, key=lambda g: (-round(g.y0), g.x0)):
                    runs[round(g.y0)] += g.get_text()
                joined = " ".join(s for s in runs.values() if s.strip())
                letters = sum(c.isalpha() for c in joined)
                hits = intent_hits(joined)
                sev = "HIGH" if (hits or letters >= 15) else ("MEDIUM" if letters >= 4 else "LOW")
                if sev in ("HIGH", "MEDIUM"):
                    suspect_pages.add(pi)
                add(sev, "B1 near-white text",
                    f"{len(nearwhite)} near-white/invisible-on-white glyphs on page {pi + 1}",
                    detail=f"reconstructed: {joined[:400]!r}", page=pi + 1,
                    evidence={"intent": hits})

            # B2 microscopic font
            tiny = [g for g in vis if g.size < 3.0]
            if tiny:
                joined = "".join(g.get_text() for g in sorted(tiny, key=lambda g: (-round(g.y0), g.x0)))
                hits = intent_hits(joined)
                letters = sum(c.isalpha() for c in joined)
                sev = "HIGH" if hits else ("LOW" if letters >= 20 else "INFO")
                add(sev, "B2 tiny font",
                    f"{len(tiny)} glyphs < 3pt on page {pi + 1} (min {min(g.size for g in tiny):.2f}pt)",
                    detail=f"reconstructed: {joined[:200]!r}"
                           + (" - likely math sub/superscripts" if not hits else ""),
                    page=pi + 1, evidence={"intent": hits})

            # B3 off-page
            off = [g for g in vis
                   if (g.x0 + g.x1) / 2 < pbox[0] - 2 or (g.x0 + g.x1) / 2 > pbox[2] + 2
                   or (g.y0 + g.y1) / 2 < pbox[1] - 2 or (g.y0 + g.y1) / 2 > pbox[3] + 2]
            if off:
                joined = "".join(g.get_text() for g in off)
                suspect_pages.add(pi)
                add("HIGH", "B3 off-page text",
                    f"{len(off)} glyphs printed outside the page box on page {pi + 1}",
                    detail=f"reconstructed: {joined[:300]!r}", page=pi + 1,
                    evidence={"intent": intent_hits(joined)})

            # B4 overprint / interleave
            lines = defaultdict(list)
            for g in vis:
                lines[round(g.y0)].append(g)
            worst = None
            for y, gs in lines.items():
                if len(gs) < 20:
                    continue
                gs.sort(key=lambda g: g.x0)
                collisions = 0
                for a, b in zip(gs, gs[1:]):
                    wa = max(a.x1 - a.x0, 0.1)
                    overlap = a.x1 - b.x0
                    if overlap > 0.35 * wa:
                        collisions += 1
                if collisions >= 8:
                    if worst is None or collisions > worst[1]:
                        worst = (y, collisions, gs)
            if worst:
                y, collisions, gs = worst
                byc = defaultdict(str)
                for g in gs:
                    c = _norm_color(getattr(getattr(g, "graphicstate", None), "ncolor", None))
                    byc[c] += g.get_text()
                full = "".join(g.get_text() for g in gs)
                suspect_pages.add(pi)
                colblocks = "; ".join(f"{c}: {txt.strip()[:120]!r}" for c, txt in byc.items() if txt.strip())
                add("HIGH", "B4 overprint/interleave",
                    f"page {pi + 1}: a single line has {collisions} overlapping characters "
                    f"(two text runs zippered into the same position)",
                    detail=f"raw line: {full[:400]!r}\n\n  by color -> {colblocks[:600]}",
                    page=pi + 1, evidence={"intent": intent_hits(full)})

    except Exception as e:
        add("HIGH", "B/D engine", f"glyph analysis failed: {e}")

    # ---------------------------------------------------------------- D (unicode tricks)
    alltext = "\n".join(all_text_chunks)
    ZW = {"​", "‌", "‍", "‎", "‏", "﻿"}
    BIDI = {"‪", "‫", "‬", "‭", "‮", "⁦", "⁧", "⁨", "⁩"}
    zw = Counter(ch for ch in alltext if ch in ZW)
    if zw:
        add("MEDIUM", "D1 zero-width chars",
            f"{sum(zw.values())} invisible codepoints found",
            detail="".join(f"U+{ord(c):04X}({n}) " for c, n in zw.items()))
    bidi = Counter(ch for ch in alltext if ch in BIDI)
    if bidi:
        add("HIGH", "D2 bidi/RTL override",
            f"{sum(bidi.values())} bidirectional control chars (can reorder visible text)",
            detail="".join(f"U+{ord(c):04X}({n}) " for c, n in bidi.items()))

    def is_cyrillic(ch):
        return 0x0400 <= ord(ch) <= 0x04FF

    def is_latin(ch):
        return ("A" <= ch <= "Z") or ("a" <= ch <= "z")

    homo_words = []
    for m in re.finditer(r"[A-Za-zЀ-ӿ]+", alltext):
        tok = m.group(0)
        if len(tok) < 3:
            continue
        if any(is_cyrillic(c) for c in tok) and any(is_latin(c) for c in tok):
            homo_words.append(tok)
    if homo_words:
        add("MEDIUM", "D3 homoglyphs (Cyrillic-in-Latin)",
            f"{len(homo_words)} word(s) mix Cyrillic look-alike letters into Latin words",
            detail="examples: " + ", ".join(repr(t) for t in homo_words[:8]))

    # ---------------------------------------------------------------- C (object tree)
    try:
        reader = PdfReader(pdf_path)

        meta = reader.metadata or {}
        for k in ("/Title", "/Author", "/Subject", "/Keywords", "/Creator", "/Producer"):
            v = meta.get(k)
            if v:
                v = str(v)
                hits = intent_hits(v)
                sev = "HIGH" if hits else ("MEDIUM" if len(v) > 300 or "\n" in v else "INFO")
                add(sev, "C1 metadata", f"{k} = {v[:200]!r}",
                    detail=f"instruction-like tokens: {hits}" if hits else "",
                    evidence={"intent": hits})
        try:
            xmp = reader.xmp_metadata
            if xmp is not None:
                raw = getattr(xmp, "stream", None)
                blob = (raw.get_data().decode("utf-8", "ignore") if raw else "") or ""
                hits = intent_hits(blob)
                if hits:
                    add("HIGH", "C1 XMP metadata", "XMP packet contains instruction-like text",
                        detail=f"tokens: {hits}", evidence={"intent": hits})
        except Exception:
            pass

        for pi, page in enumerate(reader.pages):
            annots = page.get("/Annots")
            if not annots:
                continue
            try:
                for a in annots:
                    obj = a.get_object()
                    txt = " ".join(str(obj.get(k)) for k in ("/Contents", "/RC", "/T") if obj.get(k))
                    if txt.strip():
                        hits = intent_hits(txt)
                        add("HIGH" if hits else "MEDIUM", "C2 annotation",
                            f"annotation text on page {pi + 1}", detail=txt[:300],
                            page=pi + 1, evidence={"intent": hits})
            except Exception:
                pass

        try:
            flds = reader.get_fields() or {}
            for name, f in flds.items():
                val = f.get("/V")
                if val:
                    txt = str(val)
                    hits = intent_hits(txt)
                    add("HIGH" if hits else "MEDIUM", "C3 form field",
                        f"field {name!r} value present", detail=txt[:300],
                        evidence={"intent": hits})
        except Exception:
            pass

        seen = set()
        stats = Counter()
        js_found, ef_found, alt_found = [], [], []

        def walk_obj(o, depth=0):
            if depth > 40 or len(seen) > 20000:
                return
            try:
                o = o.get_object() if isinstance(o, IndirectObject) else o
            except Exception:
                return
            oid = id(o)
            if oid in seen:
                return
            seen.add(oid)
            if isinstance(o, DictionaryObject):
                for k, v in o.items():
                    ks = str(k)
                    if ks in ("/JS", "/JavaScript"):
                        stats["js"] += 1
                        try:
                            js_found.append(str(v.get_object())[:200])
                        except Exception:
                            js_found.append("<js>")
                    if ks in ("/OpenAction", "/AA"):
                        stats["openaction"] += 1
                    if ks in ("/EmbeddedFiles", "/EF"):
                        stats["embedded"] += 1
                        ef_found.append(ks)
                    if ks in ("/Alt", "/ActualText"):
                        try:
                            alt_found.append(str(v)[:200])
                        except Exception:
                            pass
                    walk_obj(v, depth + 1)
            elif isinstance(o, ArrayObject):
                for it in o:
                    walk_obj(it, depth + 1)
        try:
            walk_obj(reader.trailer.get("/Root"))
        except Exception as e:
            add("INFO", "C-walk", f"object-tree walk failed: {e}")

        if stats["js"]:
            add("HIGH", "C4 JavaScript", f"{stats['js']} JavaScript action(s) embedded in PDF",
                detail=" | ".join(js_found[:3]))
        if stats["openaction"]:
            add("MEDIUM", "C4 OpenAction/AA", f"{stats['openaction']} auto-action trigger(s) present")
        if stats["embedded"]:
            add("MEDIUM", "C5 embedded files", f"embedded file ent/EF present ({stats['embedded']})")
        for t in alt_found:
            hits = intent_hits(t)
            if hits or len(t) > 120:
                add("HIGH" if hits else "LOW", "C6 accessibility text (/Alt,/ActualText)",
                    "alt/actual-text present", detail=t[:250], evidence={"intent": hits})
    except Exception as e:
        add("HIGH", "C engine", f"pypdf surface scan failed: {e}")

    # ---------------------------------------------------------------- render suspect pages
    rendered = {}
    if suspect_pages and render_dir:
        try:
            import pypdfium2 as pdfium
            import numpy as np
            os.makedirs(render_dir, exist_ok=True)
            pdf2 = pdfium.PdfDocument(pdf_path)
            for pi in sorted(suspect_pages)[:render_limit]:
                bmp = pdf2[pi].render(scale=2.0)
                arr = bmp.to_numpy()
                mode = bmp.mode
                H, W = arr.shape[0], arr.shape[1]
                rgb = arr[:, :, [2, 1, 0]] if mode.startswith("BG") else arr[:, :, [0, 1, 2]]
                rgb = np.ascontiguousarray(rgb[:, :, :3], dtype=np.uint8)
                fn = f"scan_page{pi + 1}.png"
                _write_png(os.path.join(render_dir, fn), W, H,
                           [np.ascontiguousarray(rgb[y]).tobytes() for y in range(H)])
                rendered[pi + 1] = os.path.join(render_dir, fn)
        except Exception:
            pass

    # ---------------------------------------------------------------- verdict
    engine_broken = any(f["cat"] in ("B/D engine", "C engine") and "failed" in f["title"] for f in findings)
    max_sev = max([SEV_ORDER[f["sev"]] for f in findings], default=0)
    if engine_broken:
        verdict, badge = ("SCAN INVALID - a core detector failed to run "
                           "(do NOT trust this as 'clean')", "warning")
    elif max_sev >= 3:
        verdict, badge = "HIGH RISK - hidden/anomalous content found", "red"
    elif max_sev == 2:
        verdict, badge = "SUSPICIOUS - anomalies worth manual review", "orange"
    elif max_sev == 1:
        verdict, badge = "LOW - minor anomalies (often benign)", "yellow"
    else:
        verdict, badge = "No structural anomalies detected", "green"

    return dict(
        findings=findings,
        suspect_pages=suspect_pages,
        rendered=rendered,
        verdict=verdict,
        badge=badge,
        engine_broken=engine_broken,
    )
