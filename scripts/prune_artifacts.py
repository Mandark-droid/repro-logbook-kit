r"""Keep only one version of a trackio artifact before publishing (trackio uploads every stored version).

    <kit python> scripts/prune_artifacts.py --project <trackio project> --artifact <name> \
        --keep <version> [--apply --backup-dir <folder>]

Only for bundles registered with `trackio.log_artifact` (stored in the project DB). A bundle attached as a path
artifact by make_bundle.py is a single file in the workspace and needs no pruning.

`trackio logbook publish` uploads the project's whole artifact store and its DB (bucket_storage.upload_project_to_bucket).
Superseded bundles can carry outdated text (for example an old verdict reason). This keeps exactly one version:
it deletes the other versions' blob files (unless the kept version references the same digest) and their
artifact_versions, run_artifact_links and alias rows, and points the 'latest' alias at the kept version. It is a dry
run unless --apply is given, and with --apply it first copies the DB to --backup-dir. Run it only while no trackio
process is writing to the project.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import sys
import time
from pathlib import Path


def trackio_dir() -> Path:
    env = os.environ.get("TRACKIO_DIR")
    if env:
        return Path(env)
    hf = os.environ.get("HF_HOME")
    return Path(hf) / "trackio" if hf else Path.home() / ".cache" / "huggingface" / "trackio"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", required=True)
    ap.add_argument("--artifact", required=True)
    ap.add_argument("--keep", type=int, required=True, help="version number to keep (vN -> N)")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--backup-dir", type=Path, default=None)
    a = ap.parse_args()
    if a.apply and not a.backup_dir:
        ap.error("--apply needs --backup-dir: the DB is copied there before anything is deleted")

    root = trackio_dir()
    db = root / f"{a.project}.db"
    store = root / "artifacts" / a.project / "blobs" / "sha256"
    if not db.is_file():
        print(f"no DB for project {a.project}")
        return 2
    con = sqlite3.connect(str(db))
    row = con.execute("select id from artifacts where name=?", (a.artifact,)).fetchone()
    if not row:
        print(f"artifact {a.artifact!r} not found in {a.project}")
        return 2
    art_id = row[0]
    versions = con.execute("select id, version, manifest from artifact_versions where artifact_id=?", (art_id,)).fetchall()
    keep = [v for v in versions if v[1] == a.keep]
    if not keep:
        print(f"version {a.keep} not found; have {[v[1] for v in versions]}")
        return 2
    keep_id = keep[0][0]
    keep_digests = {f["digest"] for f in json.loads(keep[0][2])}
    drop = [v for v in versions if v[0] != keep_id]
    drop_digests = {f["digest"] for v in drop for f in json.loads(v[2])} - keep_digests
    blobs = [store / d[:2] / d for d in sorted(drop_digests)]
    print(f"{a.project}/{a.artifact}: keep v{a.keep}; drop versions {[v[1] for v in drop]}; "
          f"{len(blobs)} blob file(s) to delete")
    for b in blobs:
        print(f"  blob {b.name[:16]}... {'present' if b.is_file() else 'missing'}")
    if not a.apply:
        print("dry run: nothing changed (add --apply)")
        return 0

    if a.backup_dir:
        a.backup_dir.mkdir(parents=True, exist_ok=True)
        bak = a.backup_dir / f"{a.project}.db.{time.strftime('%Y%m%dT%H%M%S')}.bak"
        shutil.copy2(db, bak)
        print(f"DB backed up to {bak}")
    drop_ids = [v[0] for v in drop]
    with con:
        q = ",".join("?" * len(drop_ids))
        if drop_ids:
            con.execute(f"delete from run_artifact_links where artifact_version_id in ({q})", drop_ids)
            con.execute(f"delete from artifact_aliases where artifact_version_id in ({q})", drop_ids)
            con.execute(f"delete from artifact_versions where id in ({q})", drop_ids)
        con.execute("insert or replace into artifact_aliases(artifact_id, alias, artifact_version_id) values (?,?,?)",
                    (art_id, "latest", keep_id))
    con.close()
    for b in blobs:
        if b.is_file():
            b.unlink()
            if b.parent.is_dir() and not any(b.parent.iterdir()):
                b.parent.rmdir()
    print("applied")
    return 0


if __name__ == "__main__":
    sys.exit(main())
