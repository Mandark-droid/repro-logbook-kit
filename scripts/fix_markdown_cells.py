r"""Rewrite markdown the logbook renderer cannot show, in MARKDOWN cells only (never code, figure or artifact cells).

    <kit python> scripts/fix_markdown_cells.py --workspace <ws> [--apply]
        [--replace "old text" "new text"] ...

trackio 0.45.1 renders headings, tables, quotes, inline code, "- " bullets, **bold** and links only. This:
- turns single-asterisk *italics* into plain text (the emphasis is lost, not the words);
- turns numbered list items ("1. ", "2) ") into "- " bullets;
- turns "* " bullets into "- ";
- applies any --replace pairs, also inside markdown cells only.
Fenced code blocks and inline code are left alone. Pages keep LF line endings. Without --apply it is a dry run that
prints each change. Every change made this way must be disclosed in the logbook (a dated Declarations note).
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

CELL_RE = re.compile(
    r"(^|\n)---\n<!-- trackio-cell\n([\s\S]*?)\n-->\n([\s\S]*?)(?=\n---\n<!-- trackio-cell\n|\s*$)")
ITALIC = re.compile(r"(?<![*\w])\*(?![*\s])([^*\n]+?)(?<!\s)\*(?![*\w])")
NUMBERED = re.compile(r"(?m)^([ \t]*)\d+[.)][ \t]+(?=\S)")
STAR_BULLET = re.compile(r"(?m)^([ \t]*)\*[ \t]+(?=\S)")
FENCE = re.compile(r"(?ms)^(`{3,}).*?^\1[ \t]*$")
INLINE = re.compile(r"`[^`\n]+`")


def fix_body(body: str, replaces: list[tuple[str, str]]) -> str:
    keep: list[str] = []

    def stash(m: re.Match) -> str:
        keep.append(m.group(0))
        return f"\x00{len(keep) - 1}\x00"

    t = FENCE.sub(stash, body)
    t = INLINE.sub(stash, t)
    t = ITALIC.sub(lambda m: m.group(1), t)
    t = NUMBERED.sub(lambda m: m.group(1) + "- ", t)
    t = STAR_BULLET.sub(lambda m: m.group(1) + "- ", t)
    for old, new in replaces:
        t = t.replace(old, new)
    return re.sub("\x00(\\d+)\x00", lambda m: keep[int(m.group(1))], t)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workspace", type=Path, required=True)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--replace", nargs=2, action="append", default=[], metavar=("OLD", "NEW"))
    a = ap.parse_args()
    pages = sorted((a.workspace / ".trackio" / "logbook" / "pages").rglob("page.md"))
    if not pages:
        print("no pages found")
        return 2
    total = 0
    for f in pages:
        text = f.read_text(encoding="utf-8")
        out, pos, changed = [], 0, 0
        for m in CELL_RE.finditer(text):
            meta, body = m.group(2), m.group(3)
            start_body = m.start(3)
            out.append(text[pos:start_body])
            if '"type": "markdown"' in meta:
                nb = fix_body(body, [tuple(r) for r in a.replace])
                if nb != body:
                    changed += 1
                    cid = re.search(r"cell_[0-9a-f]+", meta)
                    print(f"  {f.parent.name}: {cid.group(0) if cid else '?'} changed")
                out.append(nb)
            else:
                out.append(body)
            pos = m.end(3)
        out.append(text[pos:])
        new = "".join(out)
        if changed and a.apply:
            f.write_text(new, encoding="utf-8", newline="\n")
        total += changed
    print(f"{total} markdown cell(s) {'changed' if a.apply else 'would change'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
