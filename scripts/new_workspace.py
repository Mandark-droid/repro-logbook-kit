r"""Build a clean, public-safe reproduction workspace from workspace-template/ and open its Trackio logbook.

    <kit python> scripts/new_workspace.py <workspace-dir> --title "<paper title>" --space <owner>/<space> \
        --participant <hf-username> [--participant ...] [--arxiv <id>] [--env <dir with pyproject.toml + uv.lock>]

The agent session that writes the logbook produces a trace that may be published, so it must start in a folder that
holds nothing private: no parent CLAUDE.md, nothing from this kit except the template, no personal files. This:

  * refuses if the workspace exists, sits inside the kit, or has a CLAUDE.md in any parent folder;
  * copies workspace-template/ (CLAUDE.md, the repro-logbook skill, the data skills, tools/, LICENSE, .gitignore),
    never bytecode;
  * writes TASK.md from TASK.template.md with the title, paper id, Space and participants filled in (you fill in the
    claim, the falsification criterion and the plan before starting the session);
  * gives the logbook tool its own venv (tools/logbook-env, from the kit's pyproject.toml + uv.lock), so the paper's
    environment stays exactly as locked;
  * optionally installs the paper's environment from --env (pyproject.toml + uv.lock) into .venv;
  * opens the logbook (`trackio logbook open`, not published) and records the paper id;
  * leak-scans every file it created. Anything found refuses.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

KIT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KIT / "scripts"))
from leakscan import ALLOWLIST, Scan, _load_terms  # noqa: E402


def uv() -> list[str]:
    exe = shutil.which("uv")
    return [exe] if exe else [sys.executable, "-m", "uv"]


def venv_python(venv: Path) -> Path:
    win = venv / "Scripts" / "python.exe"
    return win if win.is_file() else venv / "bin" / "python"


def run(cmd: list[str], cwd: Path) -> None:
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8"}
    r = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode:
        sys.exit(f"FAILED ({r.returncode}): {' '.join(map(str, cmd[:4]))} ...\n{r.stdout[-2000:]}\n{r.stderr[-2000:]}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("workspace", type=Path)
    ap.add_argument("--title", required=True, help="the paper's title")
    ap.add_argument("--space", required=True, help="Space the logbook will publish to, <owner>/<name>")
    ap.add_argument("--participant", action="append", required=True, help="HF username (repeat per team member)")
    ap.add_argument("--arxiv", default=None, help="arXiv id of the paper, e.g. 2401.12345")
    ap.add_argument("--env", type=Path, default=None, help="folder holding the paper's pyproject.toml + uv.lock")
    a = ap.parse_args()
    ws = a.workspace.resolve()

    try:  # fail before building anything if the leak gate cannot run
        Scan(_load_terms(ALLOWLIST))
    except Exception as e:
        sys.exit(f"NOT GATED: {e}. Not building the workspace.")
    if ws.exists():
        sys.exit(f"{ws.name} already exists; not overwriting.")
    if KIT == ws or KIT in ws.parents:
        sys.exit("refusing: the workspace must be outside the kit (the kit's files would load into the session)")
    for parent in ws.parents:
        if (parent / "CLAUDE.md").exists():
            sys.exit(f"refusing: {parent.name}/CLAUDE.md would load into the workspace session; pick another folder")
    if a.env and not ((a.env / "pyproject.toml").is_file() and (a.env / "uv.lock").is_file()):
        sys.exit("--env must hold pyproject.toml and uv.lock")

    print(f"creating {ws.name}: {a.title}")
    shutil.copytree(KIT / "workspace-template", ws, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    for d in ("paper", "upstream", "data", "repro_scripts", "figures", "results", "outputs"):
        (ws / d).mkdir(exist_ok=True)

    task = (KIT / "TASK.template.md").read_text(encoding="utf-8")
    fill = {"{{TITLE}}": a.title, "{{SPACE}}": a.space, "{{PARTICIPANTS}}": ", ".join(a.participant),
            "{{PAPER}}": f"arXiv {a.arxiv}, https://arxiv.org/abs/{a.arxiv}" if a.arxiv else "(add the paper link)"}
    for k, v in fill.items():
        task = task.replace(k, v)
    (ws / "TASK.md").write_text(task, encoding="utf-8", newline="\n")

    if a.env:
        shutil.copy2(a.env / "pyproject.toml", ws / "pyproject.toml")
        shutil.copy2(a.env / "uv.lock", ws / "uv.lock")
        print("  syncing the paper environment into .venv ...")
        run([*uv(), "sync", "-q", "--frozen"], ws)

    tenv = ws / "tools" / "logbook-env"
    tenv.mkdir()
    for f in ("pyproject.toml", "uv.lock"):
        shutil.copy2(KIT / f, tenv / f)
    print("  syncing the logbook tool env (trackio) ...")
    run([*uv(), "sync", "-q", "--frozen"], tenv)
    py = venv_python(tenv / ".venv")
    run([str(py), "tools/tl.py", "logbook", "open", a.space, "--title", f"Reproduction: {a.title}",
         "--no-serve", "--no-browser"], ws)
    meta_p = ws / ".trackio" / "metadata.json"
    meta = json.loads(meta_p.read_text(encoding="utf-8"))
    if a.arxiv:
        meta["paper"] = {"arxiv_id": a.arxiv}
    meta.setdefault("tags", [])  # an event's discovery tags, if it has any, go here before publishing
    meta_p.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8", newline="\n")
    run(["git", "init", "-q"], ws)

    s = Scan(_load_terms(ALLOWLIST))
    for f in sorted(ws.rglob("*")):
        rel = f.relative_to(ws)
        if f.is_file() and not ({".venv", ".git"} & set(rel.parts)):
            s.one(f, rel.as_posix())
    if s.leaks or s.unscanned:
        for kind, where, frag in s.leaks[:40]:
            print(f"  [{kind}] {where}: {frag}")
        for u in s.unscanned:
            print(f"  NOT SCANNED: {u}")
        print(f"\nWORKSPACE NOT CLEAN: fix the files above before starting the session in {ws.name}.")
        return 1
    print(f"\nleak scan: {s.files} file(s) clean")
    print(f"\nWorkspace ready: {ws.name}  (logbook -> {a.space}, not published)")
    print("Next: fill in TASK.md and add the paper PDF to paper/, then start the workspace session there with no user")
    print("settings, plugins or MCP servers:")
    print("    claude --setting-sources project --strict-mcp-config")
    print('First message: "Read CLAUDE.md and TASK.md, load the repro-logbook skill, and start."')
    return 0


if __name__ == "__main__":
    sys.exit(main())
