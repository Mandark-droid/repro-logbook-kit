---
name: manage-reproduction
description: Manage ONE paper reproduction end to end from this kit - build its public workspace, hand it to a separate workspace session, gate the trace, bundle, audit, publish (only with the owner's approval) and verify the live logbook. Use when starting, checking on, finishing or publishing a reproduction.
---

# Managing a paper reproduction

A session opened in the kit (this repo) is the **kit session**. The reproduction itself, and its public Trackio
logbook, are written by a **separate workspace session in the paper's workspace**, outside this repo, because that session's trace may be
published. Keep it that way:

- The kit session never writes the public logbook's content and never attaches its own trace: its context can
  hold private material (your own notes, other projects, account details).
- The workspace session sees only the workspace: the template's `CLAUDE.md`, the `repro-logbook` skill, the data skills,
  `TASK.md` and the paper. It fetches the upstream code and data itself, from public sources, in `run.py setup`.
- **Nothing public happens without the owner's explicit approval**, asked each time: creating a Space, publishing a
  logbook or trace, uploading to the Hub, submitting anywhere.

**One workspace, one paper.** Reproduce its claim; if it can't be reproduced, falsify it with evidence; if the
paper's scale is out of reach, reproduce the method at a measured, declared toy scale (the workspace skill defines
how).

Shorthand: `KPY` = the kit's tool python (`.venv/bin/python`, or `.venv\Scripts\python` on Windows, after
`uv sync` in the kit root). `<ws>` = the paper's workspace.

## 0. Once per machine

1. `uv sync --python 3.12` in the kit root (trackio is pinned: `tools/tl.py` and `check_pages.py` match its
   renderer).
2. Write `scripts/leakscan_denylist.txt`: your private project, organisation, customer and machine names, one per
   line. It is git-ignored and must never ship. If you truly have none, write the single line `NONE`.
3. `KPY scripts/leakscan_selftest.py` must PASS.

## 1. Start

1. `KPY scripts/new_workspace.py <ws> --title "<paper title>" --arxiv <id> --space <owner>/<space> --participant <hf-username> [--env <dir with pyproject.toml + uv.lock>]`.
   It refuses if the workspace exists, sits inside the kit, or has a `CLAUDE.md` in a parent folder (it would load
   into the workspace session). It must print "Workspace ready".
2. Fill in `TASK.md` (the claim verbatim, the falsification criterion, the plan) and put the paper PDF in `paper/`.
3. Start the workspace session, with no user settings, plugins or MCP servers loaded:
   `cd <ws>; claude --setting-sources project --strict-mcp-config`
   First message: "Read CLAUDE.md and TASK.md, load the repro-logbook skill, and start."

## 2. Canary check after the session's first turn

The session file is the newest `*.jsonl` in `~/.claude/projects/<workspace path with every non-alphanumeric
character replaced by ->/`.

    KPY scripts/scrub_trace.py <that.jsonl> --workspace <ws> --out <scratch>/canary.jsonl

It must print CLEAN. A denylist hit means something private loaded into the session (user settings, an MCP server,
a plugin, memory). Stop the session, fix the cause, delete the session file and restart it. Never scrub private names
out of a trace: a trace that contains them came from a session that was not clean.

## 3. Data profile before any experiment

The session's first work item is the `Data profile` page: shape, quality, and a match against the paper's stated
counts, splits and subsets (the workspace skill has the checklist). Read it (`KPY -m trackio.cli logbook read <ws>`)
before letting experiments start. A "Data blockers" result is fixed or declared as a substitution. It is never
worked around silently.

## 4. While it runs

- Read progress without touching it: `KPY -m trackio.cli logbook read <ws>`. When the output is piped or
  redirected, set `PYTHONIOENCODING=utf-8` first, or it crashes on the first non-cp1252 character on Windows.
- Pass decisions (for example permission to use paid compute, with its limits) to the session
  through its human, or by messaging it. **Anything sent into the workspace session is part of its public trace**: use
  public-safe wording only. A message sent from another agent session shows that session's name in the
  trace: give it a neutral name first, or paste the message by hand.

## 5. Gates when the session says the logbook is complete

In this order. Any failure goes back to the session (or a re-run), never a manual patch of captured output.

1. Render: in the workspace, the logbook tool's python on `tools/check_pages.py` (all OK). If cells use markdown the
   renderer cannot show, `KPY scripts/fix_markdown_cells.py --workspace <ws>` previews a fix; disclose any applied
   change in the logbook's Declarations.
2. Bundle:
   `KPY scripts/make_bundle.py --workspace <ws> --page conclusion --name <slug>_repro_bundle --include run.py pyproject.toml uv.lock LICENSE README.md repro_scripts figures results`
   Add `upstream-patches` if the session patched upstream code.
3. Leak scan of everything publishable:
   `KPY scripts/leakscan.py <ws>/.trackio/logbook <ws>/evidence <ws>/run.py <ws>/repro_scripts <ws>/figures <ws>/results <ws>/README.md`
   must be CLEAN.
4. Trace (if traces are published): scrub the final session file to `<ws>/.trace/clean.jsonl` (step 2's command).
   It must be CLEAN. Then a human reads the scrubbed trace once.
5. Audit: run the `logbook-auditor` agent on the workspace. Zero blocking findings.
6. The deliverables of the event or venue you are reproducing for, item by item.

## 6. Publish (only with the owner's explicit approval, with the scan report shown)

1. Add any discovery tags the event asks for to `<ws>/.trackio/metadata.json`.
2. **The trace**, if it is published: after the workspace session has ended, so the trace is final, and as the last
   change before publishing.
   - Scrub to `.trace/clean.jsonl`; it must print CLEAN.
   - Read every human turn in it. Expect only the start prompt, the owner's own messages and the kit session's messages.
   - From the workspace: `TL logbook attach trace .trace/clean.jsonl --title "Agent session: <agent> (<model>), scrubbed"`
     (the scrubbed copy, never the original). `TL` is the workspace's logbook tool, as in the skill.
   - Leak-scan `.trackio/logbook` again. `trace_sources.json` and `workspace_baselines/` hold absolute paths but stay
     local: they are not under `logbook/` and not in the dataset export.
   - With a trace attached, publishing also uploads the workspace data files the trace touched (csv, parquet, jsonl,
     npy, model files), as listed in `.trackio/logbook/workspace.json`. Leak-scan every file it lists.
3. Before publishing, check what goes out:
   - The bundle must be a **registered trackio artifact** (`.trackio/metadata.json` lists it). A zip that is only
     described in a cell is not uploaded.
   - Leak-scan the trackio project DB (`$HF_HOME/trackio/<project>.db`) and the artifact blobs
     (`$HF_HOME/trackio/artifacts/<project>`). Publishing uploads all of them, superseded versions included.
   - Prune superseded bundle versions, which can carry outdated text (only for bundles registered with
     `trackio.log_artifact`; a `make_bundle.py` bundle is one file and needs none):
     `KPY scripts/prune_artifacts.py --project <p> --artifact <name> --keep <N>`. It is a dry run by default; add
     `--apply --backup-dir <scratch>`. Only the version the Conclusion's artifact cell points to stays.
   - Delete `__pycache__` and any re-run copies under `outputs/`.
4. From the workspace: `PYTHONIOENCODING=utf-8 TL logbook publish --public` (Windows PowerShell:
   `$env:PYTHONIOENCODING="utf-8"; TL logbook publish --public`). `--public` makes the artifacts bucket and the
   traces dataset public, and embeds the trace and workspace content in the Space; without it they stay private and
   the bundle cannot be downloaded. A bucket that already exists as private stays private: set it public with
   `trackio.logbook_trace.set_bucket_visibility(<bucket>, private=False)`.
5. `KPY scripts/publish_readme.py --workspace <ws> --participant <hf-username>`. trackio overwrites the Space README
   with a stub; this puts the workspace README (participants, verdict, public re-run steps, licences) and `LICENSE`
   under trackio's front matter, after a leak scan. Re-run it after every publish.
6. `KPY scripts/verify_live_space.py <owner>/<space> [--dataset <owner>/<space>-traces] [--require-tag arxiv:<id>]`
   must print LIVE OK. It also resolves registered artifacts by downloading one anonymously. If the history holds an
   earlier dirty commit, squash it (`HfApi.super_squash_history`) and verify again.
7. **A publish made from inside the workspace session skips these gates** (the trace is unscrubbed and the bucket may
   be private). To recover: from the kit, scrub the trace; from the workspace, `TL logbook remove trace
   <id>`, then attach the scrubbed one and republish with `--public`; then force the bucket public, squash the history of the Space and the
   `-traces` dataset, run `publish_readme.py`, and verify with `--dataset`.
8. Submitting to an event needs **a separate explicit approval**, after the owner has reviewed the live Space.
