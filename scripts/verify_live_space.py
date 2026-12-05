r"""Verify a PUBLISHED logbook from its live bytes: pages render, artifacts resolve, nothing leaks, history is clean.

    <kit python> scripts/verify_live_space.py <owner>/<space> [--dataset <owner>/<traces>] [--require-tag T ...]

Live, not local: `publish` and `pin` rewrite pages right before uploading, so a local check proves nothing about what
the renderer receives. It uses trackio's own cell regex, takes the page list from the tree API (never inferred), and
requires every artifact link to serve non-HTML bytes. Also:
  * every file of the Space (and of the traces dataset, if given) is downloaded and run through scripts/leakscan.py;
  * the commit count is reported, because a clean tip over dirty history still leaks (squash with
    HfApi.super_squash_history after the tip is clean);
  * required README tags (for example an event's discovery tags, or arxiv:<id>) can be enforced.
Exit 0 only when everything passes. A Space with no pages, or a scan that read nothing, fails.
"""
from __future__ import annotations

import argparse
import re
import sys
import tempfile
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from leakscan import ALLOWLIST, Scan, _load_terms  # noqa: E402
from huggingface_hub import HfApi, hf_hub_download  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(errors="replace")

CELL_RE = re.compile(r"(^|\n)---\n<!-- trackio-cell\n([\s\S]*?)\n-->\n([\s\S]*?)(?=\n---\n<!-- trackio-cell\n|\s*$)")


def fetch(url: str, timeout: int = 30) -> bytes | None:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "repro-verify"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()
    except Exception:
        return None


ANCHOR_RE = re.compile(r"https://huggingface\.co/buckets/([^/#]+/[^/#]+)#([^/#]+)/([^\s\)\"'<>`]+)")


def resolve_registered_artifact(url: str) -> bool:
    """A trackio-registered artifact is linked as a bucket-page anchor (<bucket>#<project>/<name>), which returns
    HTML. It resolves when the bucket is public and an anonymous download of one of that project's artifact blobs
    succeeds and is not an HTML page."""
    m = ANCHOR_RE.fullmatch(url)
    if not m:
        return False
    bucket, project = m.group(1), m.group(2)
    try:
        import huggingface_hub as h  # noqa: PLC0415
        if getattr(h.bucket_info(bucket), "private", True):
            return False
        prefix = f"trackio/artifacts/{project}/blobs/"
        blobs = [f.path for f in h.list_bucket_tree(bucket, recursive=True)
                 if getattr(f, "path", "").startswith(prefix) and getattr(f, "size", 0)]
    except Exception:
        return False
    if not blobs:
        return False
    body = fetch(f"https://huggingface.co/buckets/{bucket}/resolve/{sorted(blobs)[-1]}")  # anonymous: no token
    return body is not None and not body[:40].lstrip().lower().startswith(b"<!doctype")


def download_all(api: HfApi, repo: str, repo_type: str, dest: Path) -> list[Path]:
    out = []
    for f in api.list_repo_files(repo, repo_type=repo_type):
        out.append(Path(hf_hub_download(repo, f, repo_type=repo_type, local_dir=dest / repo_type)))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("space")
    ap.add_argument("--dataset", help="the logbook's published traces dataset, to leak-scan too")
    ap.add_argument("--require-tag", nargs="*", default=[])
    a = ap.parse_args()
    api, ok = HfApi(), True
    print(f"LIVE VERIFY: {a.space}")

    with tempfile.TemporaryDirectory(prefix="live_") as tmp:
        tmp = Path(tmp)
        try:
            files = download_all(api, a.space, "space", tmp)
        except Exception as e:
            print(f"  [!] cannot list or download the Space: {e}")
            return 1
        pages = sorted(f for f in files if f.suffix == ".md" and "pages" in f.parts)
        if not pages:
            print("  [!] INCOMPLETE: no pages/**.md on the live Space; refusing to report OK")
            return 1

        art_total = art_live = 0
        for f in pages:
            b = f.read_bytes()
            txt = b.decode("utf-8", "replace")
            markers, parsed, crlf = txt.count("<!-- trackio-cell"), len(CELL_RE.findall(txt)), b.count(b"\r\n")
            good = markers == parsed
            ok &= good
            print(f"  {'OK    ' if good else 'BROKEN'} {f.relative_to(tmp / 'space').as_posix():58} "
                  f"markers={markers:3} parsed={parsed:3} crlf={crlf}")
            for m in re.finditer(r"https://huggingface\.co/buckets/[^\s\)\"'<>`]+", txt):
                url = m.group(0)
                if url.endswith("/") or url.endswith("logbook-files"):
                    continue
                art_total += 1
                if "#logbook-files/" in url:
                    body = fetch(url.replace("-artifacts#logbook-files/", "-artifacts/resolve/logbook-files/"))
                    live = body is not None and not body[:40].lstrip().lower().startswith(b"<!doctype")
                else:
                    live = resolve_registered_artifact(url)
                if live:
                    art_live += 1
                else:
                    ok = False
                    print(f"        [!] DEAD ARTIFACT: {url[:110]}")
            if re.search(r"trackio-(local-path|artifact)://", txt):
                ok = False
                print("        [!] UNREWRITTEN artifact URI: publish did not upload it")
        print(f"  artifacts resolved: {art_live}/{art_total}")

        readme = next((f for f in files if f.name == "README.md" and f.parent == tmp / "space"), None)
        tags = re.findall(r"^\s*-\s*(\S+)\s*$", readme.read_text(encoding="utf-8"), re.M) if readme else []
        for t in a.require_tag:
            if t not in tags:
                ok = False
                print(f"  [!] README tag missing: {t}")

        scan_dirs = [tmp / "space"]
        if a.dataset:
            try:
                download_all(api, a.dataset, "dataset", tmp)
                scan_dirs.append(tmp / "dataset")
            except Exception as e:
                ok = False
                print(f"  [!] cannot download the traces dataset {a.dataset}: {e}")
        s = Scan(_load_terms(ALLOWLIST))
        for d in scan_dirs:
            s.path(d)
        print(f"  leak scan of live files: {s.files} file(s), {len(s.leaks)} leak(s), {len(s.unscanned)} unscanned")
        for kind, where, frag in s.leaks[:40]:
            print(f"        [{kind}] {where}: {frag}")
        for u in s.unscanned:
            print(f"        NOT SCANNED: {u}")
        ok &= not s.leaks and not s.unscanned and s.files > 0

    try:
        n = len(list(api.list_repo_commits(a.space, repo_type="space")))
        print(f"  commits on the Space: {n}" + ("  (history kept: earlier commits are public too)" if n > 1 else ""))
    except Exception as e:
        print(f"  [!] could not read commit history: {e}")
    print(f"\n  VERDICT: {'LIVE OK (renders, artifacts live, no leaks)' if ok else '*** BROKEN ***'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
