# CLAUDE.md

This workspace reproduces the central claim of one machine-learning paper and records it in a public Trackio
logbook. Everything here becomes public: the code, the environment, the logs, the logbook and this agent session's
trace. Write every file, command and message as if a stranger will read it.

## Start here

1. `TASK.md`: the paper, the claim, the falsification criterion and the plan.
2. The `repro-logbook` skill: how the logbook is written, including the explainer. Load it before the first logbook
   command.
3. `paper/`: the PDF. Quote numbers from it, not from memory.
4. The data skills, used at fixed steps (the `repro-logbook` skill says where, and its rules take precedence):
   `explore-data` (data profile, first), `create-viz` (result and scale figures), `build-dashboard` (explainer and
   summary views) and `validate-data` (before every verdict).

## Workspace layout

- `run.py` is the single end-to-end entry point. Its `setup` stage fetches everything the reproduction needs from
  public sources at fixed revisions: the authors' code (repo and commit) into `upstream/`, and the data (Hub id and
  revision, or URL and checksum) into `data/`. Record those sources on the `Paper and protocol` page.
- `pyproject.toml` + `uv.lock`: the paper's environment, installed in `.venv/` with `uv sync`. If there is no
  `pyproject.toml` yet, create one with the paper's dependencies (pinned where the paper or its code pins them), run
  `uv lock`, then `uv sync`. Change dependencies only by editing `pyproject.toml` and re-locking, and say why in the
  logbook.
- `upstream/`: leave the authors' code unmodified unless the reproduction needs a patch, and document every patch.
- `repro_scripts/` holds helpers, `figures/` the figure scripts, `results/` small machine-readable results
  (`results.json`: paper number vs ours), and `outputs/` large or disposable files (not published).
- `.trackio/logbook/`: the logbook. Use the logbook tool's own python (`tools/logbook-env/.venv/bin/python`, or
  `tools\logbook-env\.venv\Scripts\python` on Windows) with `tools/tl.py` for every trackio command. The tool has
  its own venv, so the paper's `.venv` stays exactly as locked.

## Rules

- Relative paths only, everywhere. Use the venv by relative path.
- Be honest about scale: say when fewer steps, less data or fewer seeds than the paper were used.
- Keep every run's full log, including failed runs.
- Change one thing per iteration, starting from the paper's exact protocol as iteration 0, and keep the Iteration
  log and the Dead ends and lessons page current as you go (the `repro-logbook` skill says how).
- Never publish, never create Hub repos or Spaces, and never attach a trace from here.
- Don't print account details: they land in the public trace. `hf auth whoami` prints more than the username.
  To check authentication, print only the username, with the logbook tool's python:
  `-c "import huggingface_hub as h; print(h.whoami()['name'])"`.
  Never echo e-mail addresses or tokens, and don't list folders outside this workspace (caches, the home folder).
- Open every text file with `encoding="utf-8"` (Windows defaults to cp1252). Never hand-edit `.trackio/metadata.json`
  or `logbook.json`; if you must, read and write them with `encoding="utf-8"`. A plain `json.load(open(p))` turns the
  Space emoji into garbage, and every later edit makes it worse. `tools/check_pages.py` flags this as BROKEN.
- Paid compute (for example HF Jobs) only with explicit authorization in this session, with hardware, `--timeout`
  and a cost cap stated.
