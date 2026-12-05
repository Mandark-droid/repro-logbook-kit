---
name: repro-logbook
description: How to write a paper reproduction's public Trackio logbook - page structure, claim pages, captured runs, interactive figures, the plain-language explainer layer, verdicts and hygiene. Load before the first logbook command and whenever adding pages, cells, figures or the explainer.
---

# Writing the reproduction logbook

The logbook is the public record of this reproduction: a static Hugging Face Space that people read and re-run from.
It has two layers: a **precision layer** (the exact claim, commands, captured output, numbers vs the paper) and a
**plain-language layer** that teaches a non-specialist what the paper is about. Treat the plain layer as a
deliverable, not decoration.

Always call trackio through the wrapper, never `trackio` directly (it fixes Windows line endings, which otherwise
stop every cell from rendering):

```
tools/logbook-env/.venv/bin/python tools/tl.py logbook <subcommand> ...           # Linux / macOS
tools\logbook-env\.venv\Scripts\python tools\tl.py logbook <subcommand> ...       # Windows
```

Shorthand below: `TL` = the line above for your platform, and `PY` = the paper environment's python
(`.venv/bin/python` or `.venv\Scripts\python`). The logbook tool has its own venv, so the paper's locked environment
(`.venv`, from `pyproject.toml` + `uv.lock`) stays exactly as published. Run the experiment itself with the paper
venv: `TL logbook run --page "..." -- PY run.py`. On Windows, write the interpreter after `--` with backslashes
(`.venv\Scripts\python`): with forward slashes the captured run fails with "Command not found".

## Page structure (create pages in this order)

| Page | Contents |
|---|---|
| `Explainer` | General-audience page (section "The explainer" below). Written last, listed first. |
| `Paper and protocol` | Paper id and version, the claim quoted verbatim with its table or figure, the falsification criterion, code and data sources with commit or revision, environment (`pyproject.toml` + `uv.lock`), hardware, and scale vs the paper. |
| `Data profile` | Done first, before any experiment (section "Data profile first" below). |
| `Claim: <short name>` | One page per claim (usually one). Layout below. |
| `Iteration log` | One entry per iteration, written before and completed after each run (section "One change per iteration" below). |
| `Dead ends and lessons` | Every approach that did not work and why, and every lesson learned, each citing its iteration. |
| `Runs and logs` | Every run, including failed ones, captured with `TL logbook run`. Nothing trimmed. |
| `Conclusion` | Pinned executive summary (outcome first), `## Scope & cost` table, the verdict, a `Declarations` cell (agent and model; how much human help, naming each instruction the human gave mid-session; whether other participants' reproductions were consulted), and exactly one current reproduction bundle artifact (rebuilt last; older ones marked superseded). |

Also write `README.md` at the workspace root: it becomes the Space README. It holds the title, a one-paragraph
summary with the verdict, the participant HF username(s) given in `TASK.md`, links to the pages, the licences of the
data and upstream code, and **how to re-run from public sources only**: where to get the upstream code (repo and
commit) and the data (Hub id and revision), the env sync, and `run.py all`, with both Windows and Linux path syntax.
Give `run.py` a `setup` stage that does those downloads when possible. The reproduction's own scripts carry the
licence in the workspace's `LICENSE` file (Apache License 2.0 in this template). Say so in the README's Licences
section, and include `LICENSE` in the bundle. The upstream code and data keep their own licences.

**The bundle must be a registered trackio artifact, or publishing will not upload it.** Build the zip
deterministically: fixed timestamps and modes, no `__pycache__`, and never the zip itself. Keep the full run logs
(`results/logs/*.log`) inside the bundle, because captured cells cut the middle out of long outputs. Then register
it in one of two ways:

- From this workspace: a captured run, with the logbook tool's python (trackio is not in the paper's environment),
  that calls `tl.install()`, `trackio.init(...)` and `trackio.log_artifact(<zip>, name=..., type="dataset")`. Attach
  it with `TL logbook cell artifact --page Conclusion <project>/<name>:v<N>`, the qualified name that
  `log_artifact` returns (a reference without the `<project>/` part is not uploaded on publish). It is then listed
  under `local_artifacts` in `.trackio/metadata.json`.
- From the kit, by the kit session: `scripts/make_bundle.py` builds the zip, leak-gates it and attaches
  it as a path artifact, listed under `local_path_artifacts`.

## Every number is captured

Every number that appears in any cell (the Explainer included) must be printed by a captured run. Never type in a
number from a scratch session, a mental calculation or an uncaptured script. Each run that is not captured still
gets an iteration entry (`run_cell = uncaptured`) and produces no reported number. When a module that a captured run
imported changes afterwards, re-capture that run. Before the verdict, re-read every sentence that states a number or a
mechanism against the captured output and the raw data, so you never write "always", "every" or "only" where the
data says otherwise.

`pages/index.md` is the table of contents only. Never write findings there.

## One change per iteration (research discipline)

This is a research-grade reproduction: every number must be traceable to one deliberate change. So:

- **Iteration 0 is the baseline:** the paper's protocol exactly as written (or the official code exactly as released,
  unmodified). Every later iteration names its **parent** and changes **exactly one thing** relative to it: one
  parameter, one code change, one data choice, or one environment change. Never two at once. If a fix truly needs
  several edits (for example, one bug touching two lines), it is still one logical change: say so explicitly.
- **A sweep is one iteration** when it varies a single parameter over a stated grid with everything else held fixed
  (for example, the learning rate over 0.5x to 2x of the paper's value).
- **Write the entry before running:** id (`it00`, `it01`, ...), parent, the single change (`what: from -> to`), why,
  and the expected effect. **Complete it after the run:** the run cell id, the metric, the change against the parent
  (and against the paper), and the decision: `keep` (becomes the parent of the next iteration), `revert`, or
  `dead end`.
- **Machine-readable copy:** append each iteration to `results/iterations.csv` (columns: `id, parent, change, why,
  expected, run_cell, metric, value, delta_vs_parent, decision`), written by script or by hand at the moment it
  happens, never reconstructed later. Add one markdown cell per iteration to the `Iteration log` page.
- **Seeds and determinism:** fix and record every seed. If a run is nondeterministic, say so and repeat it before
  attributing a difference to the change.
- **Nothing is deleted.** A failed or reverted iteration keeps its entry and its captured run.
- **Dead ends and lessons:** when an iteration ends as `dead end`, or when an iteration teaches something general
  (a sensitivity, a pitfall in the data or the code, a mismatch with the paper's text), add a cell to
  `Dead ends and lessons`: what was tried (iteration id), what happened (with the number), why we think it happened,
  and what it rules out or what to do instead. Write it at the time, not at the end.
- **The verdict cites its iterations:** the verdict cell names the iteration ids its numbers come from, and the
  final `results.json` records them.

## Data profile first (before any experiment)

Before the first experiment, profile every dataset the claim uses (follow the `explore-data` skill, with the
overrides in "Using the data skills"), with a committed script (`repro_scripts/profile_data.py`) captured through
`TL logbook run --page "Data profile"`. This finds data problems before they look like reproduction failures, and it
is evidence in its own right.

- **Shape and grain:** rows, columns, what one row is, and the key. Is the key unique, and are there duplicates?
- **Matches the paper?** Compare the row counts, splits, label sets, class balance and number of items, annotators or
  models with what the paper states (cite the page). Any mismatch is a finding: record it before running anything.
- **Per column:** type, null rate (warn above 5%, alert above 20%), distinct count, top and bottom values. For
  numbers: min, max, mean, median, a few percentiles. For text: lengths, and empty or whitespace-only values.
- **Quality flags:** placeholders ("N/A", -1, 999999), impossible values, inconsistent spellings of the same
  category, encoding problems, and any leakage between train and test (overlapping ids or near-duplicate items).
- **What the claim depends on:** the exact subset, filter or split the paper uses, and whether it can be rebuilt
  exactly. If not, say what is used instead. That is a substitution, and it is declared on the claim page.

Keep the output ASCII and short (counts and tables, not raw rows). Personal data in a dataset never goes into the
logbook: report counts, never the values. End the page with one cell: "Data ready" or "Data blockers", listing
each blocker.

## A claim page

1. Context cell, titled "What this claim means": two or three plain sentences, then the claim verbatim with the
   paper's number and table or figure reference.
2. Method cell: the exact protocol, any substitution (which model or data replaced which, why it is comparable, the
   expected effect), and the scale (full or reduced, with numbers).
3. Evidence: `TL logbook run --page "<page>" --no-artifacts -- PY run.py ...` Captured, never pasted. Use
   `--no-artifacts` unless the output file is a deliberate artifact.
4. Results figure (see "Figures", built with `create-viz` choices): ours vs the paper, with the paper's tolerance or
   error bars shown.
5. Validation cell (`validate-data`): methodology, calculations and conclusions checked before the verdict.
6. Verdict cell: exactly one of **VERIFIED**, **FALSIFIED** or **INCONCLUSIVE**, then a **Scale** line, a reason tied
   to the falsification criterion, and one sentence titled "What we found, simply". No middle positions ("verified with
   caveats" reads as inconclusive). A FALSIFIED verdict needs a script that shows the problem and names its kind
   (paper error, official-code bug, setup difference).

(The numbered steps above describe the page; inside logbook cells, use `- ` bullets, see "Hygiene".)

## Scale: full when possible, measured toy scale when not

Aim to reproduce at the paper's scale. When that does not fit (model size, data, compute), reproduce the **method**
at a smaller scale. This is allowed, but it has to be declared and measured, never passed off as full scale:

- **Scale line in every verdict:** `Scale: full` or `Scale: toy (<what was reduced>: ours vs the paper, e.g. 1B vs
  7B parameters, 2,000 vs 50,000 examples, 3 vs 10 seeds)`.
- **Measure the scale effect, don't assume it.** Run at two or more scales (sizes, sample counts or seeds) and plot
  the metric against scale with the paper's value marked. Then a reader can see whether the trend heads toward the
  paper's number or away from it. Report the per-scale numbers in `results.json`.
- **Uncertainty at reduced scale:** fewer samples mean wider intervals. Report seeds, standard deviations or
  bootstrap intervals, so "smaller but consistent" and "too small to tell" can be told apart.
- **Falsifying at toy scale:** this only works when the claim should already hold at that scale (the paper says so,
  or the trend across the measured scales shows it). Otherwise the honest verdict is INCONCLUSIVE, with the scale
  blocker stated.
- **Before a falsification:** check the claim's regime (conditions, bound direction, which models or data it covers)
  and validate the pipeline on a case with a known answer. A pipeline bug can manufacture a falsification.

## The explainer

The `Explainer` page has to work for someone who has never heard of the subfield, and the whole logbook should let
a non-technical reader learn the paper, not only check it.

**Audience rules for every page, not only the Explainer:**

- Every page opens with a short "In plain words" cell (two to four sentences): what this page is for, and what a
  non-specialist should take away from it. The precise material follows it.
- Short sentences and everyday words. Define every technical term at first use, on every page. In the plain layer,
  name a symbol in words first ("the learning rate, eta"), and don't use bare equations.
- Give numbers a meaning: say what a difference amounts to in practice, not only its value.
- **Use charts and diagrams wherever they explain better than text**, and only there. No decorative figures.

**Tell it as a story.** The Explainer is read top to bottom like a short article, in about five minutes, and it
should be hard to stop reading. Craft rules:

- **Open with a hook, not a definition:** one concrete scene or question a newcomer can picture (a specific
  input, a specific mistake, a surprising number), and why it matters to them.
- **One running example, threaded through the whole page.** Pick one concrete case early (one input, one
  image, one prompt) and return to it at every step: the problem shows up in it, the method fixes it in it,
  and the test checks it. Make the abstract concrete, then generalise.
- **A clear arc:** the setting (what people do today) -> the problem (what quietly goes wrong, shown in the
  running example) -> the insight (the paper's one idea, in a sentence) -> how it works (the diagram) -> the
  test (the reproduction told as an honest attempt to break the claim: what could have gone wrong, what was
  checked) -> the payoff (what was found) -> so what (what changes for someone who uses or builds these systems).
- **Show, don't tell.** Each figure is a beat in the story: the text before it sets up a question, the figure
  answers it, and the caption says what to notice. Prefer "drag the slider and watch the gap close"
  over "the method improves performance".
- **Cell titles are headlines that carry the story** ("The easy fix breaks on long inputs", "One setting decides
  the trade-off"), so a reader skimming only the titles still gets the plot.
- **Honest storytelling.** No hype, no overstated words ("revolutionary", "proves"). The tension is real, the
  result is stated at its true size with its uncertainty, and the limits are part of the story, not a footnote.

**Explainer page, in this order** (the arc above mapped onto cells):

- **"In plain words":** the problem the paper tackles, why anyone should care, what the paper claims, what was
  tested and what was found. Everyday language, with one analogy if it genuinely helps.
- **"How it works" diagram:** the paper's method as a picture, drawn as inline SVG: the steps from input to result,
  with the step the paper changes highlighted next to the usual way. Add a second diagram for the test protocol
  when it is not obvious (for example, how a train/test split keeps the test items unseen). A diagram is a figure
  cell; its `--raw` file is a plain-text description of the diagram, which doubles as alt text. Keep the source in
  `figures/` (for example `figures/diagram_method.html`, or a script that writes it).
- **The interactive figure:** one or more figure cells the reader can play with. Use sliders, scrubbers, toggles or
  a live input, built only from this reproduction's own outputs. It should let the reader *discover* the claim (for
  example, drag a threshold and watch which method wins), not just look at a bar chart.
- **"What we found" chart:** the paper's number against ours, simple enough to read in five seconds.
- **"Words you will see":** a short glossary. Every technical term used more than once gets a one-line definition at
  first use, on every page.
- **Honest limits:** what could not be tested and why, in plain words.
- **"Check it yourself":** links to the claim page, the runs and the bundle.

**Caption on every figure:** what to look at and what it shows ("the orange bars are taller than the blue ones in
every group: that is the claim"). On the claim pages too: a "What this claim means" opener, a "What we found, simply" closer,
and a caption on every figure that says what to look at.

## Figures

- `TL logbook cell figure --page "<page>" --title "..." --html fig.html --raw fig.csv`. The `--raw` file holds exactly
  the plotted numbers, so an agent or a reviewer can check them.
- The HTML must be self-contained and lean: inline SVG plus a little vanilla JS, about 5 to 50 KB, no CDN or external
  scripts, no large inlined bundles (a multi-megabyte inline script can stop a page loading). It must be readable in light and dark themes and
  at phone width.
- Generate every figure from a committed script (`figures/make_*.py`) that reads the run outputs. Nothing hand-typed.
- Live training dashboards (`trackio.init()` inside a run) need trackio in the paper env. Add it only if the paper
  has a training loop worth showing, and record the dependency change in the logbook.

## Using the data skills (part of the standard workflow)

Four general-purpose skills ship in this workspace (`.claude/skills/`, Apache 2.0, see `_vendor/NOTICE.md`). Use each
at its step. Where one conflicts with this skill, **this skill wins**: they were written for dashboards and reports
in general, not for a public logbook.

| Step | Skill | Use it for | Overrides |
|---|---|---|---|
| 1. Data profile (before any experiment) | `explore-data` | the profiling checklist and quality framework for every dataset the claim uses | Run it as a committed `repro_scripts/profile_data.py`, captured with `TL logbook run --page "Data profile"`. Counts only: never print personal values or raw rows. There is no data warehouse here, so ignore the warehouse/SQL paths and the connector placeholders. |
| 2. Results and scale figures | `create-viz` | chart-type choice, honest axes, labelling, colour-blind-safe palettes | Logbook figures are interactive, self-contained HTML (inline SVG plus vanilla JS, about 5 to 50 KB, no CDN) with a `--raw` CSV, not PNGs. Use PNG only for static extras (a README image), never as the only form of a result. |
| 3. Explainer page and Conclusion summary | `build-dashboard` | layout patterns (KPI cards such as paper vs ours, filters, linked charts, sortable tables) | **No Chart.js and no CDN scripts.** Draw the charts as inline SVG with vanilla JS, keep each figure lean, readable in dark mode and at phone width, and keep its data next to it (`--raw`). One figure cell per interactive view, not one giant page. |
| 4. Before every verdict, and before saying the logbook is done | `validate-data` | QA of methodology, calculations, aggregation and whether the conclusion follows from the evidence | Record the result as a markdown cell, titled "Validation", on the claim page, just before the verdict: what was checked, what it found, and what was fixed. A FALSIFIED verdict also needs the known-answer pipeline check from "Scale" above. |

## Hygiene

- **Relative paths only:** in commands and in scripts (cwd-anchored). Always call the venv's python by relative path;
  bare `python` resolves to the wrong interpreter.
- Put `warnings.filterwarnings("ignore")` before any library import in run scripts. Library warnings print absolute
  module paths into the captured output.
- Keep script stdout ASCII (on Windows, captured output is decoded as cp1252, so unicode turns into mojibake).
- Don't hand-edit captured output. To fix a bad run, remove the whole cell (`TL logbook cell remove <id>`) and re-run.
  **Never remove a valid captured run for a cosmetic change** (a comment, a docstring): add the re-capture next to
  it, because the original's timestamp is evidence (for example, that the data profile ran before any experiment).
  Removing a cell is for output that is wrong or would leak; list every removed cell in `Runs and logs`.
- Install an excepthook at the top of `run.py` that prints tracebacks with paths relative to the workspace, so a
  failed run can stay in the logbook instead of being removed for printing absolute paths.
- Run Python with `PYTHONDONTWRITEBYTECODE=1` (or delete `__pycache__` before saying the logbook is done): bytecode
  embeds absolute paths.
- Don't hand-write `page.md` headings or files with a BOM. Let `TL logbook page` create pages.
- **Write only the markdown the logbook can render:** headings, tables, `> ` quotes, `code`, `- ` bullets,
  `**bold**` and `[links](...)`. `*italics*`, numbered lists (`1. `) and `* ` bullets show up as literal characters
  or as one run-on paragraph. `check_pages.py` fails on all three.
- **README links must be absolute**, to the rendered logbook: `https://<owner>-<space>.static.hf.space/#/<page>`. A bare
  `#/page` goes nowhere on the Hub, and `<owner>-<space>.hf.space` returns 404 for a static Space.
- After every batch of cell writes, run the logbook tool's python on `tools/check_pages.py`. Every page must show
  markers == parsed.
- No secrets in any file, command or output. Tokens come from the environment and are never echoed.
- **Never run `publish`, never create a Space or a Hub repo, and never attach a trace.** Publishing is done outside
  this workspace after a separate privacy check. When the logbook is ready, say so and stop.
- Spending: paid compute (for example an HF Job) costs money. Only start one when `TASK.md` or the user authorizes it
  in this session, with its hardware, `--timeout` and cost cap stated. Validate on tiny inputs locally first, so that
  a paid job only repeats something that already works.

## Done means

- The Data profile page ends in "Data ready" or names its blockers.
- The Iteration log has an entry for every run (baseline `it00` first, one change per iteration, each with its
  decision) and matches `results/iterations.csv`.
- Dead ends and lessons records every dead end and lesson with its iteration id.
- Every claim page has a Validation cell and ends in a verdict with its Scale line (and, at toy scale, a
  scale-trend figure).
- Every page opens with an "In plain words" cell.
- The Explainer page has the plain-language opener, a "How it works" diagram, at least one interactive figure, a
  paper-vs-ours chart and the glossary.
- The Conclusion has a pinned summary, a Scope & cost table, a Declarations cell and one current bundle.
- `README.md` exists with the participant username(s) and public re-run steps.
- Every number in every cell comes from a captured run, `check_pages.py` passes, and `run.py` reproduces from a
  clean checkout of this workspace.
