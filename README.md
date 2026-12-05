# repro-logbook-kit

**Reproduce an ML paper with an AI agent, and publish the whole thing as a Trackio logbook that anyone can read,
check and re-run.**

This kit gives a coding agent (built for [Claude Code](https://docs.claude.com/en/docs/claude-code); the skills are
plain Markdown, so other agents can follow them too) the standard, the tools and the gates for a research-grade
reproduction logbook. It suits reproduction challenges, reading groups and course work, and works for any paper.

## Why a Trackio logbook?

A reproduction is only as good as a stranger's ability to check it. A README with a results table asks readers to
trust you. A [Trackio](https://github.com/gradio-app/trackio) logbook shows them:

- **Captured runs, not pasted numbers.** `trackio logbook run` records the exact command, the script source and its
  real output into a cell. Every number on every page can be traced to the run that printed it.
- **One public URL.** The logbook publishes as a static Hugging Face Space: pages, figures and artifacts, nothing to
  install, readable on a phone.
- **Interactive figures with their data.** Each figure cell carries its raw CSV next to it, so a reader (or an agent)
  can check what was plotted.
- **Artifacts that resolve.** The reproduction bundle (code, environment lock, logs, results) is a registered
  artifact with a fixed SHA-256, downloadable from a public bucket.
- **The agent's trace, if you want it.** A scrubbed session trace can be attached and published as a dataset, so
  people can see how the agent worked, not only what it concluded.
- **Teach, not only verify.** An Explainer page tells the paper as a story for non-specialists, with diagrams and
  something to play with.

This kit turns those features into a repeatable standard, so every logbook comes out complete and nothing private
goes public.

## What a logbook built with this kit contains

| Page | What is on it |
|---|---|
| Explainer | The paper as a five-minute story for a non-specialist: a hook, one running example, a "How it works" diagram, an interactive figure, paper vs ours, a glossary, honest limits. Listed first. |
| Paper and protocol | The claim quoted verbatim, the falsification criterion, code and data sources at fixed revisions, the environment, hardware, and scale vs the paper. |
| Data profile | Run before any experiment: shape, quality, and a match against the paper's stated counts and splits. Ends in "Data ready" or "Data blockers". |
| Claim: ... | Context, method, captured evidence, a results figure, a validation cell, and exactly one verdict: VERIFIED, FALSIFIED or INCONCLUSIVE, with a Scale line. |
| Iteration log | Iteration 0 is the paper's exact protocol; every later iteration changes exactly one thing, with a decision (keep, revert, dead end). Mirrored in `results/iterations.csv`. |
| Dead ends and lessons | What did not work and why, each tied to its iteration. |
| Runs and logs | Every run, failed ones included, nothing trimmed. |
| Conclusion | Pinned summary, scope and cost, the verdict, declarations (agent, model, human help), and the reproduction bundle. |

## The standard, in brief

- **Every number is captured.** No number in any cell comes from a scratch session or mental arithmetic.
- **One change per iteration**, from the paper's exact protocol as the baseline. Nothing is deleted.
- **Data profile first**, before any experiment.
- **Honest scale.** Full scale when possible; otherwise a declared toy scale, measured at two or more sizes with the
  trend toward the paper's number shown, and uncertainty reported.
- **A falsification needs a script**, a known-answer check of the pipeline, and the kind of problem named.
- **Plain words on every page**, and an Explainer that a non-specialist can follow.
- **Privacy by construction.** The agent works in a clean workspace with nothing private in it; everything that
  ships is leak-scanned, and the trace is scrubbed and scanned before it is attached.

The full rules are in [`workspace-template/.claude/skills/repro-logbook/SKILL.md`](workspace-template/.claude/skills/repro-logbook/SKILL.md).

## How it works

Two places, two agent sessions:

- **The kit (this repo) is where you manage the run.** You run the builder, the gates and the publishing steps from
  here, in a kit session. Its `manage-reproduction` skill walks that session through them, and its `logbook-auditor` agent does an
  adversarial pre-publish audit.
- **The workspace is where the reproduction happens.** A separate workspace session runs there with only the
  template's `CLAUDE.md`, the `repro-logbook` skill, four data skills, `TASK.md` and the paper. It fetches the
  authors' code and the data itself, from public sources, so anyone can re-run it the same way. That session writes
  the logbook and never publishes. Because it sees nothing private, its trace can be published.

## What is in the kit

```
workspace-template/                 copied into every new workspace
  CLAUDE.md                         instructions for the workspace session
  .claude/skills/repro-logbook/     the logbook standard (the main skill)
  .claude/skills/explore-data, create-viz, build-dashboard, validate-data
                                    general data skills, used at fixed steps (Apache-2.0, see _vendor/NOTICE.md)
  tools/tl.py                       trackio CLI wrapper (forces LF line endings on Windows, or no cell renders)
  tools/check_pages.py              checks every page will render; run after every batch of cell writes
  LICENSE, .gitignore
TASK.template.md                    the task card the workspace session starts from (claim, criterion, plan)
.claude/skills/manage-reproduction/ the kit session's workflow: start, canary check, gates, publish, verify
.claude/agents/logbook-auditor.md   read-only pre-publish audit
scripts/
  new_workspace.py                  build a clean workspace and open its logbook
  leakscan.py, leakscan_selftest.py fail-closed leak scanner (paths, accounts, e-mails, tokens, your private names;
                                    looks inside archives, traces and media metadata) and its self-test
  scrub_trace.py                    scrub a Claude Code session trace, then leak-scan it
  make_bundle.py                    deterministic reproduction zip + SHA-256 manifest, leak-gated, attached as a cell
  prune_artifacts.py                keep one bundle version before publishing (trackio uploads them all)
  fix_markdown_cells.py             rewrite markdown the logbook renderer cannot show
  publish_readme.py                 put the workspace README and LICENSE on the published Space
  verify_live_space.py              verify the live Space: pages render, artifacts resolve, nothing leaks
pyproject.toml, uv.lock             the tool environment (trackio pinned to the version the tools match)
film/                               optional: turn a finished reproduction into a short explainer film
  skills/explainer-film/            the method and its tools (generate on a Space or on Modal, check, assemble)
  agents/film-director.md           an agent that writes, produces and reviews the film
  install.py                        copies the skill and the agent into a .claude folder
  sample/                           a short finished film with its script, cue sheet and asset log
```

## Explainer films (optional)

A logbook's Explainer page tells the paper as a story. `film/` takes the same story one step further: a narrated,
animated film of 60 to 110 seconds that a non-specialist can follow, made with open models.

- **The method** (`film/skills/explainer-film/SKILL.md`): facts first, a script with one character and one world,
  a reference frame, keyframes by image editing, one voice file per sentence, motion, sound, then the cut. No model
  ever draws a number or a word: figures and captions are drawn by code from the facts.
- **Two places to run the models.** `gen.py` calls a public Hugging Face Space (free on ZeroGPU within the daily
  quota). `gen_modal.py` runs any diffusers pipeline, or Chatterbox for voice, on a rented GPU on Modal at an exact
  model commit. Both write the same asset log, so every picture, clip and line can be traced to its model, prompt
  and seed.
- **Checks a reviewer can run without watching:** transcribe the cut, find freezes and stutter, compare sound
  timing with the cue sheet.
- **The cut** is rendered from one cue sheet by `assemble.py`: shots at exact lengths, drawn captions, labels and
  numbers, voice, sound effects and a ducked music bed.

A finished example, made end to end with these tools, with its script, cue sheet and full asset log:
[`film/sample/`](film/sample/).

[![Three frames of the sample film](film/sample/poster.jpg)](film/sample/sample.mp4)

Install with `python film/install.py` (for your user) or `python film/install.py <project>`. The film session is
separate from the workspace session: it reads the published results, never the other way round.

## New here? The path from a paper to a published logbook

You pick one claim from one paper, an agent tries to reproduce it, and you publish the result as a logbook that
shows its evidence. The kit splits the work between two agent sessions so that the one doing the reproduction never
sees anything private. You stay in charge: nothing is published until you say so.

| Step | Where | What you do | You are done when |
|---|---|---|---|
| 1. Set up once | the kit | Install the tools, list your private names for the leak scanner, run its self-test | The self-test prints PASS |
| 2. Make a workspace | the kit | Run `new_workspace.py` for your paper; it creates a folder outside the kit | It prints "Workspace ready" |
| 3. Write the task | the workspace | Fill in `TASK.md`: the claim word for word, what result would falsify it, the plan. Add the PDF to `paper/` | Someone else could tell from `TASK.md` what counts as success |
| 4. Run the reproduction | the workspace | Start the workspace session and let it work; answer its questions | It says the logbook is complete |
| 5. Check the first turn | the kit | Run the canary check on the session's trace after its first turn | It prints CLEAN |
| 6. Run the gates | the kit | Open a kit session and ask for the `manage-reproduction` gates and the `logbook-auditor` | Pages render, the bundle is built, the scan is clean, the audit has no blocking finding |
| 7. Publish and verify | the kit | Read the result yourself, approve, publish, then verify the live Space | `verify_live_space.py` passes on the public URL |

The exact commands for steps 1 to 5 are in "Quick start" below. Steps 6 and 7 are driven by the
`manage-reproduction` skill, which lists every command and check in order.

**What each session is for**

- The **workspace session** does the science. It reads the paper, fetches the authors' code and data from public
  sources, runs the experiments, and writes every page of the logbook. Start it with
  `claude --setting-sources project --strict-mcp-config` so that none of your own settings, plugins or memory load
  into it.
- The **kit session** does the checking and the publishing. It never writes logbook content. Open it in the kit
  folder with a normal `claude` and say what you need, for example "run the gates for ../repro-mypaper".

**Things first-time users ask**

- *Do I need a GPU?* Not for the kit. The paper may need one; the workspace session says what it needs, and
  it uses paid compute only when you authorise it in that session, with the hardware, a timeout and a cost cap.
- *The paper's scale is out of my reach.* The logbook standard allows a smaller, declared scale: at least two sizes,
  the trend toward the paper's number shown, and the uncertainty reported. The verdict then says so.
- *What if the claim does not reproduce?* That is a result. A falsification needs a script that shows it and a
  check that the pipeline can find a known answer. "Inconclusive, and why" is also a valid verdict.
- *Can I look while it runs?* Yes: from the kit, `.venv/bin/python -m trackio.cli logbook read <workspace>` shows the
  pages so far without touching the session.
- *What must never go into the workspace?* Anything private. Whatever the workspace session reads or is told ends
  up in its trace, and the trace can be published.
- *Do I have to publish the trace?* No. If you do, only a scrubbed copy that scanned CLEAN is attached.
- *What does a finished logbook contain?* The pages in the table "What a logbook built with this kit contains"
  above. The `repro-logbook` skill in the workspace says what belongs in each.
- *Something failed at a gate.* Fix it in the workspace session (content) or in the kit (tools), then run the gate
  again. A gate that scanned nothing fails on purpose; it never reports clean.

## Quick start

You need Python 3.12, [uv](https://docs.astral.sh/uv/), git, Claude Code, and a Hugging Face account for
publishing. Commands below use Linux paths; on Windows use `.venv\Scripts\python` for `.venv/bin/python`.

```
git clone <this repo> repro-logbook-kit && cd repro-logbook-kit
uv sync --python 3.12

# your private names (projects, organisations, customers, machines), one per line; git-ignored, never shipped
# (if you truly have none, write the single line NONE). Save both files as plain UTF-8 text (in Windows
# PowerShell 5.1, `echo x > file` writes UTF-16: create them in an editor, or use Out-File -Encoding utf8).
echo "MyPrivateProject" > scripts/leakscan_denylist.txt
# public names that are fine to publish, e.g. your Hub username, one per line with a # reason
echo "my-hf-username  # my public Hub account" > scripts/leakscan_allow.txt

.venv/bin/python scripts/leakscan_selftest.py        # must print PASS

# a workspace OUTSIDE the kit, with no CLAUDE.md in any parent folder
.venv/bin/python scripts/new_workspace.py ../repro-mypaper \
    --title "The paper's title" --arxiv 2401.12345 \
    --space my-hf-username/repro-mypaper --participant my-hf-username \
    --env path/to/paper-env          # optional: a folder with the paper's pyproject.toml + uv.lock
```

Then fill in `TASK.md` (the claim verbatim, the falsification criterion, the plan), put the PDF in `paper/`, and
start the workspace session:

```
cd ../repro-mypaper
claude --setting-sources project --strict-mcp-config
```

First message: "Read CLAUDE.md and TASK.md, load the repro-logbook skill, and start."

`--setting-sources project --strict-mcp-config` keeps your user settings, plugins, memory and MCP servers out of the
session, so its trace holds only the workspace. After its first turn, run the canary check from the kit:

```
.venv/bin/python scripts/scrub_trace.py ~/.claude/projects/<workspace folder, dashed>/<session>.jsonl \
    --workspace ../repro-mypaper --out /tmp/canary.jsonl          # must print CLEAN
```

When the session says the logbook is complete, open a session in the kit and ask it to run the
`manage-reproduction` skill's gates and the `logbook-auditor` agent. You publish only after they pass and you have
read the result yourself.

## Traps the tools already handle

- trackio 0.45.1 writes CRLF on Windows, and then no cell renders: always go through `tools/tl.py`.
- The logbook renderer shows only headings, tables, quotes, code, `- ` bullets, bold and links: `check_pages.py`
  fails on italics, numbered lists and `* ` bullets.
- Bytecode embeds absolute paths: never ship `__pycache__`.
- Library warnings and tracebacks print absolute paths into captured output: filter warnings, and install an
  excepthook that prints relative paths.
- trackio uploads every stored version of an artifact: prune superseded bundles first.
- A trace records the working directory on every line, the home folder, the account e-mail and session links:
  attach only a scrubbed trace that scanned CLEAN.
- A gate that scanned nothing fails; it never reports clean.

## Licence and credits

Apache License 2.0 (`LICENSE`). The four data skills in `workspace-template/.claude/skills/` are copied unchanged
from Anthropic's `data` plugin (version 1.1.0, Apache License 2.0; see `workspace-template/.claude/skills/_vendor/`).
Trackio is developed by Hugging Face and Gradio. Issues and pull requests that make logbooks better are welcome.
