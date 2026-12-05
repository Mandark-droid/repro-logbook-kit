r"""Put a paper workspace's README.md (and LICENSE) on its published logbook Space, under trackio's front matter.

    <kit python> scripts/publish_readme.py --workspace <ws> --participant <hf-username> [--participant ...] [--dry-run]

`trackio logbook publish` overwrites the Space README with a generated stub (title, sdk, tags including
arxiv:<id>). Readers need the real README there: the participants' HF usernames, the verdict, public re-run
steps and licences. So after every publish, run this. It downloads the generated README, keeps its front matter
(sdk, tags), replaces the body with the workspace README (dropping any front matter of its own), leak-scans the
result and the LICENSE, and uploads both in one commit. Any leak, or a README without the participant username,
refuses. Run verify_live_space.py afterwards.
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from leakscan import ALLOWLIST, Scan, _load_terms  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workspace", type=Path, required=True)
    ap.add_argument("--participant", action="append", required=True,
                    help="HF username that must appear in the README (repeat for each team member)")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    ws = a.workspace.resolve()
    space = json.loads((ws / ".trackio" / "metadata.json").read_text(encoding="utf-8"))["space_id"]
    body = (ws / "README.md").read_text(encoding="utf-8").lstrip("﻿")
    if body.startswith("---\n"):
        body = body.split("---\n", 2)[2]
    missing = [p for p in a.participant if p not in body]
    if missing:
        print(f"REFUSED: README.md does not name every participant (missing: {', '.join(missing)})")
        return 1
    lic = ws / "LICENSE"

    from huggingface_hub import CommitOperationAdd, HfApi, hf_hub_download  # noqa: PLC0415
    with tempfile.TemporaryDirectory(prefix="pubreadme_") as tmp:
        tmp = Path(tmp)
        gen = Path(hf_hub_download(space, "README.md", repo_type="space", local_dir=tmp / "dl")).read_text(encoding="utf-8")
        if not gen.startswith("---\n"):
            print("REFUSED: the Space README has no front matter (was the logbook published?)")
            return 1
        front = gen.split("---\n", 2)[1]
        merged = "---\n" + front + "---\n\n" + body.lstrip("\n")
        if merged.count("sdk:") != 1:
            print("REFUSED: merged README must carry exactly one sdk: line")
            return 1
        out = tmp / "README.md"
        out.write_text(merged, encoding="utf-8", newline="\n")
        s = Scan(_load_terms(ALLOWLIST))  # raises NotGated without the denylist
        s.path(out)
        if lic.is_file():
            s.path(lic)
        if s.leaks or s.unscanned or s.files == 0:
            for kind, where, frag in s.leaks[:20]:
                print(f"  [{kind}] {where}: {frag}")
            print("REFUSED: leak scan not CLEAN")
            return 1
        ops = [CommitOperationAdd("README.md", str(out))]
        if lic.is_file():
            ops.append(CommitOperationAdd("LICENSE", str(lic)))
        print(f"{space}: README ({len(merged)} chars){' + LICENSE' if lic.is_file() else ''}, leak scan CLEAN")
        if a.dry_run:
            print("dry run: nothing uploaded")
            return 0
        r = HfApi().create_commit(repo_id=space, repo_type="space", operations=ops,
                                  commit_message="README: participant, verdict, public re-run steps and licences")
        print(r.commit_url)
    return 0


if __name__ == "__main__":
    sys.exit(main())
