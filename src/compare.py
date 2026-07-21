"""
Word-level side-by-side comparison between two plain-text sources.

Used to diff a human's manual copy-paste of a PDF's visible text against an
automated tool's extraction of the same PDF. Line-by-line diffing is too
noisy here (PDF viewers and extraction tools wrap lines differently even when
the underlying words match), so this compares WORD sequences instead and
collapses long unchanged runs into short "... N words unchanged ..."
placeholders - what's left is the actual added/removed content, which is
what we want a reviewer's eye drawn to.
"""
import difflib


def diff_blocks(text_a, text_b, context_words=6, max_blocks=12):
    """
    Returns dict(total_diff_regions=int, blocks=[...], identical=bool).
    Each block: dict(removed=str, added=str, context_before=str, context_after=str).
    Blocks are ranked by size (largest changed span first) since that's the
    signal most likely to be a real injection rather than wrapping noise.
    """
    a = (text_a or "").split()
    b = (text_b or "").split()
    if not a and not b:
        return dict(total_diff_regions=0, blocks=[], identical=True)

    sm = difflib.SequenceMatcher(None, a, b, autojunk=True)
    raw_blocks = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            continue
        raw_blocks.append(dict(
            tag=tag,
            removed=" ".join(a[i1:i2]),
            added=" ".join(b[j1:j2]),
            context_before=" ".join(a[max(0, i1 - context_words):i1]),
            context_after=" ".join(a[i2:i2 + context_words]),
            size=(i2 - i1) + (j2 - j1),
        ))

    if not raw_blocks:
        return dict(total_diff_regions=0, blocks=[], identical=True)

    ranked = sorted(raw_blocks, key=lambda x: -x["size"])
    return dict(total_diff_regions=len(raw_blocks), blocks=ranked[:max_blocks], identical=False)


def similarity_ratio(text_a, text_b):
    a = (text_a or "")
    b = (text_b or "")
    if not a and not b:
        return 1.0
    return difflib.SequenceMatcher(None, a, b, autojunk=True).ratio()


def render_diff_markdown(label_a, label_b, diff_result):
    """Render diff_blocks() output as a readable markdown block."""
    lines = []
    if diff_result["identical"]:
        lines.append(f"_`{label_a}` and `{label_b}` are word-for-word identical._")
        return "\n".join(lines)

    total = diff_result["total_diff_regions"]
    shown = len(diff_result["blocks"])
    if shown < total:
        lines.append(f"_{total} differing regions found; showing the {shown} largest (most likely to be real content, not wrapping noise)._")
    else:
        lines.append(f"_{total} differing region(s) found._")
    lines.append("")
    for i, blk in enumerate(diff_result["blocks"], 1):
        lines.append(f"**Region {i}:**")
        lines.append("```diff")
        if blk["context_before"]:
            lines.append(f"  ... {blk['context_before']}")
        if blk["removed"]:
            lines.append(f"- [only in {label_a}] {blk['removed']}")
        if blk["added"]:
            lines.append(f"+ [only in {label_b}] {blk['added']}")
        if blk["context_after"]:
            lines.append(f"  {blk['context_after']} ...")
        lines.append("```")
        lines.append("")
    return "\n".join(lines)
