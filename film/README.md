# Film pipeline

A reusable way to make short animated explainer films with open models, on free Hugging Face Spaces or on a rented
GPU on Modal, packaged for Claude Code as one skill and one agent.

- `skills/explainer-film/SKILL.md`: the method (script with punch lines, consistent character, keyframes, motion,
  voice, sound, music, checks, asset log) and the common problems with their fixes.
- `skills/explainer-film/tools/`: `gen.py` (call a Space, log the asset), `gen_modal.py` (the same on a rented
  GPU on Modal: any diffusers pipeline for images and clips, Chatterbox for voice), `asr.py` (transcribe to check words),
  `stems.py` (voice stems and synthesised sound effects), `qc_video.py` (contact sheets, freeze and stutter
  detection, sound timing), `mix_music.py` (music bed under a cut), `assemble.py` (the finished cut from one cue
  sheet: shots, drawn captions, labels and numbers, voice, sound effects, music) and `selftest_assemble.py` (its
  test, which needs no model and no network).
- `agents/film-director.md`: an agent that runs the method end to end and reviews its own cuts.
- `sample/`: a short film made end to end with these tools, with its facts, script, cue sheet and asset log.

## Install

    python install.py              for this user: every project sees it
    python install.py <project>    into one project's .claude folder

Then, in any project: ask for an explainer film, or start the `film-director` agent with the facts the film may
use, the audience and a working folder.

## What it needs

Python 3.12, the packages in `skills/explainer-film/tools/requirements.txt`, and a Hugging Face login
(`hf auth login`). ZeroGPU Spaces are free within the account's daily quota. Your token is sent to the Space you
call: use a fine-grained read-only token with no write scopes. Tested on Windows.

Optional, for `gen_modal.py`: `pip install modal`, `modal token new`, and a Modal account. Calls cost GPU seconds
on that account; the tool deploys nothing and each call ends its own app.

## Version

0.2: pictures, motion, voice, sound effects, music, checks, and the assembly of the finished cut from a cue sheet:
shots cut together at exact lengths, captions, labels and numbers drawn over the footage, and the sound mix with a
ducked music bed. Charts are not drawn by the tool. The self-test covers WAV sound and
the built-in font; other audio formats and the `font` option go through the same code but are not covered by it.
