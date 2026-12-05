r"""Build a paper's reproduction bundle (allowlist zip + SHA256 manifest) and attach it to a logbook page.

    <kit python> scripts/make_bundle.py --workspace <ws> --page conclusion \
        --name <paper>_repro_bundle --include run.py pyproject.toml uv.lock LICENSE README.md repro_scripts figures results

Run from the kit. The workspace is the paper's clean public workspace. What it guarantees:
  * allowlist only: what --include names, minus caches, bytecode, model weights, dot-files and default exclusions
    (every skipped file is listed); run logs (*.log) are kept, because captured cells cut long outputs;
  * leak gate before archiving: every staged file goes through scripts/leakscan.py, and the zip is scanned again
    after it's built (paths can hide in archive metadata). Any hit refuses, and there is no override flag here:
    fix the file or exclude it;
  * deterministic zip (fixed timestamps and modes), so the published SHA256 is reproducible by anyone;
  * the cell, not the metadata registration, decides idempotency; the cell is verified after adding; size is refreshed.
trackio's page writes are forced to LF (same patch as tools/tl.py) so the attached cell still renders on Windows.
The zip uploads only on `publish`, never on `sync`.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import pathlib
import re
import sys
import warnings
import zipfile

warnings.filterwarnings("ignore")
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from leakscan import ALLOWLIST, Scan, _load_terms  # noqa: E402

# no .pyc next to the template: compiled bytecode embeds this repo's absolute path (caught by new_workspace's scan)
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE.parent / "workspace-template" / "tools"))
import tl  # noqa: E402  (the same LF patch the workspace uses)

tl.install()
from trackio import logbook  # noqa: E402  (after the LF patch)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(errors="replace")

SKIP_DIRS = {"__pycache__", ".git", ".ipynb_checkpoints", "node_modules", ".venv", ".trackio", "outputs", "weights"}
SKIP_EXT = {".pyc", ".pyo", ".safetensors", ".bin", ".pt", ".pth", ".ckpt"}
DEFAULT_EXCLUDE = {".env", "leakscan.py", "leakscan_selftest.py", "leakscan_denylist.txt", "leakscan_allow.txt"}
ZIP_EPOCH = (1980, 1, 1, 0, 0, 0)


def stage(includes: list[str], exclude: set[str]) -> tuple[list[pathlib.Path], list[pathlib.Path]]:
    files, skipped = [], []
    for inc in includes:
        p = pathlib.Path(inc)
        if not p.exists():
            sys.exit(f"--include {inc}: does not exist in the workspace")
        cands = [p] if p.is_file() else sorted(f for f in p.rglob("*") if f.is_file())
        for f in cands:
            if any(part in SKIP_DIRS for part in f.parts) or f.suffix.lower() in SKIP_EXT \
                    or f.name in exclude or (f.name.startswith(".") and f.name not in {".gitignore", ".python-version"}):
                skipped.append(f)
                continue
            files.append(f)
    return sorted(set(files)), skipped


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workspace", required=True, type=pathlib.Path)
    ap.add_argument("--page", required=True, help="page slug, e.g. conclusion")
    ap.add_argument("--name", required=True, help="bundle stem, e.g. mypaper_repro_bundle")
    ap.add_argument("--include", nargs="+", required=True)
    ap.add_argument("--exclude", nargs="*", default=[])
    ap.add_argument("--title", default=None)
    a = ap.parse_args()

    os.chdir(a.workspace)  # every path below is workspace-relative, as published
    files, skipped = stage(a.include, DEFAULT_EXCLUDE | set(a.exclude))
    if not files:
        sys.exit("nothing to bundle")

    s = Scan(_load_terms(ALLOWLIST))
    for f in files:
        s.one(f, f.as_posix())
    if s.leaks or s.unscanned:
        for kind, where, frag in s.leaks[:40]:
            print(f"  [{kind}] {where}: {frag}")
        for u in s.unscanned:
            print(f"  NOT SCANNED: {u}")
        sys.exit("\nREFUSING to bundle: fix or --exclude the files above (they would go to a public bucket).")

    os.makedirs("evidence", exist_ok=True)
    out = pathlib.Path("evidence") / f"{a.name}.zip"
    manifest = ["# Reproduction bundle manifest", "", "Every file in this archive, with its SHA256.", "",
                "| file | bytes | sha256 |", "| --- | --- | --- |"]
    blobs = [(f.as_posix(), f.read_bytes()) for f in files]
    manifest += [f"| `{n}` | {len(b)} | `{hashlib.sha256(b).hexdigest()}` |" for n, b in blobs]
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for n, b in blobs + [("MANIFEST.md", ("\n".join(manifest) + "\n").encode())]:
            info = zipfile.ZipInfo(n, date_time=ZIP_EPOCH)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, b)

    s2 = Scan(_load_terms(ALLOWLIST))  # the archive itself, as it will be uploaded
    s2.one(out, out.as_posix())
    if s2.leaks or s2.unscanned:
        out.unlink()
        sys.exit(f"REFUSING: the built zip failed the leak scan ({len(s2.leaks)} hit(s)); deleted it.")

    size = out.stat().st_size
    print(f"leak gate: clean ({len(files)} file(s) + the zip)")
    print(f"bundled {len(files)} file(s) -> {out.as_posix()} ({size} bytes)")
    for f in files:
        print(f"    {f.as_posix()}")
    for f in skipped:
        print(f"    (excluded) {f.as_posix()}")
    print(f"zip sha256 = {hashlib.sha256(out.read_bytes()).hexdigest()}")

    proj = logbook.require_project_dir()
    meta = logbook.read_metadata(proj)
    rel = out.as_posix()
    page_file = pathlib.Path(".trackio/logbook/pages") / a.page / "page.md"
    if not page_file.is_file():
        sys.exit(f"page '{a.page}' has no page.md (create it with tools/tl.py logbook page first)")
    page_txt = page_file.read_text(encoding="utf-8")
    cell_uri = f"{logbook.PATH_ARTIFACT_URI_PREFIX}{rel}"
    prior = next((e for e in meta.get("local_path_artifacts", []) if e.get("path") == rel), None)

    if cell_uri in page_txt:
        old = prior.get("size") if prior else None
        if old == size:
            print("artifact cell already present and current")
            return 0
        if prior:
            prior["size"] = size
        else:
            meta.setdefault("local_path_artifacts", []).append(
                {"path": rel, "abs_path": str(out.resolve()), "size": size, "artifact_type": "dataset"})
            print("WARNING: cell existed with no registration; re-registered")
        logbook.write_metadata(proj, meta)
        txt = page_txt.replace(f'"path": "{rel}", "size": {old}', f'"path": "{rel}", "size": {size}')
        txt = re.sub(r"(\*\*📦 Artifact\*\* `" + re.escape(rel) + r"`[^\n]*?· )[\d.]+ [kMG]?B",
                     lambda m: m.group(1) + logbook._format_size(size).lstrip(" ·"), txt)
        page_file.write_text(txt.replace("\r\n", "\n"), encoding="utf-8", newline="\n")
        print(f"artifact cell refreshed: size {old} -> {size} B")
    else:
        if prior:
            meta["local_path_artifacts"].remove(prior)
            logbook.write_metadata(proj, meta)
            print("repaired: registration without a cell; re-adding")
        logbook.add_path_artifact_cell(proj, a.page, str(out), size, artifact_type="dataset",
                                       title=a.title or f"Reproduction bundle: {out.name}")
        if cell_uri not in page_file.read_text(encoding="utf-8"):
            sys.exit(f"FAILED: no artifact cell for {rel} on '{a.page}' after adding")
        print(f"added artifact cell on page '{a.page}'")
    print("NOTE: the zip uploads on `publish`, not on `sync`.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
