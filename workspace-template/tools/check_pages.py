"""Check that every logbook page will render: LF line endings, and every cell marker parses with trackio's own regex.

    <logbook tool python> tools/check_pages.py          # check only (exit 1 if broken)
    <logbook tool python> tools/check_pages.py --fix    # also rewrite CRLF pages to LF

The logbook tool python is tools/logbook-env/.venv/bin/python (Linux, macOS) or
tools\\logbook-env\\.venv\\Scripts\\python (Windows).

The renderer splits cells with an LF-only regex, so a CRLF page shows raw markdown and figures dump their HTML.
Run this after every batch of cell writes. A check that found no pages fails instead of passing.
"""
import json
import re
import sys
from pathlib import Path

# trackio's renderer regex (frontend logbook.js, renderMarkdown), unchanged as of trackio 0.45.1
CELL_RE = re.compile(
    r"(^|\n)---\n<!-- trackio-cell\n([\s\S]*?)\n-->\n([\s\S]*?)(?=\n---\n<!-- trackio-cell\n|\s*$)"
)


# trackio 0.45.1's markdown renderer knows headings (#..####), tables, "> " quotes, `code`, "- " bullets, **bold** and
# [links](...). Anything else shows as literal characters: *italics*, numbered lists ("1. ") and "* " bullets.
UNSUPPORTED = [
    (re.compile(r"(?<![*\w])\*(?![*\s])[^*\n]+?(?<!\s)\*(?![*\w])"), "*italics* (shows literal asterisks; use **bold**)"),
    (re.compile(r"(?m)^[ \t]*\d+[.)][ \t]+\S"), "numbered list (renders as one paragraph; use '- ' bullets)"),
    (re.compile(r"(?m)^[ \t]*\*[ \t]+\S"), "'* ' bullet (use '- ')"),
]
FENCE = re.compile(r"(?ms)^(`{3,}).*?^\1[ \t]*$")
INLINE_CODE = re.compile(r"`[^`\n]+`")


def syntax_issues(text: str) -> list[str]:
    out = []
    for meta, body in ((m.group(2), m.group(3)) for m in CELL_RE.finditer(text)):
        if '"type": "markdown"' not in meta and "type: markdown" not in meta:
            continue
        cid = re.search(r"cell_[0-9a-f]+", meta)
        plain = INLINE_CODE.sub("", FENCE.sub("", body))
        for rx, what in UNSUPPORTED:
            n = len(rx.findall(plain))
            if n:
                out.append(f"{cid.group(0) if cid else '?'}: {n} x {what}")
    return out


def main() -> int:
    fix = "--fix" in sys.argv
    root = Path(".trackio") / "logbook"
    pages = sorted(root.rglob("*.md")) if root.is_dir() else []
    if not pages:
        print("NOT CHECKED: no pages under .trackio/logbook. Run from the workspace root.")
        return 2
    bad = 0
    for f in pages:
        raw = f.read_bytes()
        crlf = raw.count(b"\r\n")
        if crlf and fix:
            raw = raw.replace(b"\r\n", b"\n")
            f.write_bytes(raw)
        text = raw.decode("utf-8", "replace")
        bom = text.startswith("﻿")
        markers = text.count("<!-- trackio-cell")
        parsed = len(CELL_RE.findall(text))
        issues = syntax_issues(text)
        ok = markers == parsed and not bom and (fix or crlf == 0) and not issues
        bad += not ok
        print(f"  {'OK    ' if ok else 'BROKEN'} {f.relative_to(root).as_posix():60} markers={markers:3} "
              f"parsed={parsed:3} crlf={crlf}{' BOM' if bom else ''}{' (fixed)' if crlf and fix else ''}")
        for line in issues:
            print(f"         markdown the renderer cannot show: {line}")
    # mis-encoded text in trackio's own JSON (a UTF-8 value read as cp1252 and written back, e.g. the Space emoji
    # after json.load(open(p)) without encoding="utf-8"). Each such round trip adds a layer.
    moji = re.compile("Ã[\u0080-¿ƒ†-›]|â€|Â[ -¿]")
    for f in [Path(".trackio") / "metadata.json", root / "logbook.json", root / "README.md"]:
        if not f.is_file():
            continue
        text = f.read_bytes().decode("utf-8", "replace")
        try:
            text = json.dumps(json.loads(text), ensure_ascii=False)
        except ValueError:
            pass
        if moji.search(text):
            bad += 1
            print(f"  BROKEN {f.as_posix():60} mis-encoded text (read without encoding='utf-8' and written back); "
                  "reset the value, e.g. the emoji to the target emoji")
    print(f"\n{len(pages)} page file(s), {bad} broken")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
