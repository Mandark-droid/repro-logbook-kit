---
name: explainer-film
description: Make a short narrated, animated explainer film (60 to 110 seconds) that tells a technical result as a funny story a child could follow, using open models on free Hugging Face Spaces or a rented GPU on Modal. Covers the script with punch lines, a consistent character, keyframes, motion, voice, sound effects, music, the checks, and the asset log. Use when asked for an explainer video, a story video, or an animated summary of a paper, a result or a product.
---

# Explainer film

A method for turning a result into a short film: one character, one world, a joke on every step of the
explanation, and every fact still true. Models run on public Hugging Face Spaces through `tools/gen.py`, which
costs nothing on ZeroGPU Spaces within the account's daily quota, or on a rented GPU through `tools/gen_modal.py`.
Both log every call.

The tools are in `tools/` next to this file. Copy them into a production folder, or call them by path. They work
from the current directory: outputs go to `./out/`, the record to `./assets_log.jsonl`.

    python -m venv .venv && .venv/bin/pip install -r <skill>/tools/requirements.txt     (Windows: .venv\Scripts\pip)
    hf auth login                                                                       (once; a fine-grained READ-ONLY token)

Your Hugging Face token is sent to every Space you call, and a Space is someone else's server. Log in with a
fine-grained read-only token that has no write scopes.

## The order of work

Do these in order. Each has a check that must pass before the next starts, because each later step costs more to
redo.

1. **Facts.** List every number and claim the film may use, each with its source. Nothing else may appear.
2. **Script.** Write it, then check it (section "Script").
3. **Reference frame.** One image that fixes the character and the world.
4. **Keyframes.** Every other shot, derived from the reference frame by image editing.
5. **Voice.** One file per sentence. Transcribe every one.
6. **Motion.** Animate each keyframe. Look at frames from every clip.
7. **Sound effects and music.**
8. **Assemble.** Write the cue sheet, run `tools/assemble.py check` until it is clean, render with
   `tools/assemble.py render`, then run the three checks on the cut (section "Checks").

## Where the models run

Two tools make assets, and both write the same `assets_log.jsonl`, so a film can mix them shot by shot.

- **`tools/gen.py`: a public Hugging Face Space.** The default. A ZeroGPU Space costs nothing within the account's
  daily quota, and the model's own authors often run it. Its limits: a queue, a quota, a time limit per call, and a
  Space can change or disappear.
- **`tools/gen_modal.py`: a rented GPU on Modal.** For when a Space is busy, gone, or too small for the shot (a
  longer clip, a larger frame, many takes in a row). It runs any diffusers pipeline for images and clips, and
  Chatterbox for voice, at an exact model commit that goes into the log. It costs GPU seconds on your own Modal
  account: fetch the model first (CPU), pick the smallest GPU that fits, and set `timeout_minutes`. Nothing is
  deployed and nothing keeps running after a call. Spend only within a budget you were given.

The rules of the method are the same on both: no model draws text, every other shot is an edit of an existing
frame, one voice file per sentence, every take logged.

## Script

- **One world, one character, start to finish.** Every abstract idea becomes a person, object or event in that
  world. The antagonist is whatever causes the problem being explained (a leaky bucket can stand for a
  cache that loses entries).
- **Three acts:** the problem shown happening to the character; the claim and the check; the twist or the
  consequence, then the answer. End on the same framing as the opening, changed.
- **A punch line on every step of the explanation.** Each joke must carry a step. If a joke can be removed without
  losing an explanation step, cut it or tie it in. List the punch lines at the end of the script with the step each
  one carries.
- **Humour never bends a fact.** Check each line against the facts list. Watch for count against share ("twice
  as many errors" and "twice the error rate" are different claims) and for "like this" pointing at an
  extreme example.
- **The picture must be able to show the line.** If a joke depends on something the models cannot draw reliably
  (a precise foot or hand pose, a specific gesture between two characters, any written word), rewrite the line or move the
  joke into the code-drawn layer.
- **Write it as a shot table:** shot number, shot size (wide, medium, close, insert), picture, narration or
  dialogue, sound cues, on-screen text. Change shot size on every cut.
- **Pace.** A narrated caption can run at up to 3 words per second; on-screen text at 2.5; 2.0 while a chart is
  moving. Leave a held beat before each punch line lands. Plan 60 to 110 seconds; three full acts usually need 95 or more.
- **Rule of three and a callback:** set a gag up early, repeat it once, pay it off at the end.
- State the verdict and the main limit plainly in the last act.

## Pictures

**No model ever draws a number, a word or a chart.** Models make the world and the acting. Numbers, labels,
captions and charts are drawn by code from the facts and laid over the footage. Put "No text" in every image
prompt, and inspect every frame for invented letters, numerals (clock faces, signs, cards) and logos.

**Reference frame.** Generate one wide shot with a text-to-image Space (for example `Qwen/Qwen-Image`). Describe the
material and the light, not only the subject, for example "paper cut-out animation still, layered card, soft shadows, flat daylight" or
"stop-motion still, handmade miniature set, felt textures, one warm lamp", plus two palette colours. Give colours a meaning and
keep it (one colour for right, one for wrong).

**Every other shot is an edit of an existing frame, never a fresh generation.** This is what keeps the character
identical. Use an image-editing Space (for example `black-forest-labs/FLUX.1-Kontext-Dev`) with prompts of the form
"Same character, same set, same style. Change the camera to ... The character now ... Keep the design identical."

Common problems, and the fix:

| Problem | Fix |
|---|---|
| Stray marks, signs or scribble with letter-like shapes | A second edit: "remove ...; keep everything else exactly the same". Check the frame edges. |
| Numerals on a clock or dial | Edit them out: "only plain tick marks". |
| A named colour comes out wrong and recolours the props | Name the colour by reference to something already in the frame, and say which props keep their colour. |
| A second character's arm reaching into frame becomes a new creature | Do not composite two characters by prompt. Split it into two shots. |
| An unwanted or unsettling detail | Edit only that feature, and name what replaces it. |
| The framing cuts off a prop the joke needs | Retake wider and name the prop "clearly visible in frame". |

Keep a contact sheet of every batch (`tools/qc_video.py sheet` for clips; paste stills side by side) and look at it.

## Motion

Animate each keyframe with an image-to-video Space. Prefer a model that gives at least the master size at 24 frames per
second (for example `Lightricks/LTX-2.5` at 1344x768; sizes must be multiples of 64, and its audio track is
discarded). A clip made at 832x480 and 16 frames per second looks soft and uneven once stretched.

- Always say "The camera is locked off and completely still: no zoom, no pan" unless the script asks for a move.
  Without it the model pushes in.
- Describe small, physical actions in order. Big actions drift: a small rise can become a jump.
- Characters go off model late in a clip (eyes lose their pupils, a pose relaxes). Look at four frames of every
  clip and use only the part that holds. Put the action in the first two seconds.
- **Never freeze a frame and never slow a clip down.** A dead frame and repeated frames both read as glitches.
  If a shot must hold, shoot a separate calm clip for the hold, or continue with a slow 2% push on the sharp
  keyframe still. Deliver every shot at its exact length.
- One master format for the whole film (1280x720 at 24). Check a cut with `tools/qc_video.py motion`.

## Voice

- Use a text-to-speech Space with a built-in voice and **no reference audio** (for example `ResembleAI/Chatterbox` with
  the audio prompt set to null). That way no real person's voice is cloned.
- **One file per sentence.** A whole line read in one take comes out rushed; separate files let the cue sheet place
  the pauses that make the jokes work.
- Characters can share the one voice: for example `tools/stems.py voice --pitch 1.3 --tempo 0.85` for a
  small character and `--pitch 0.9 --tempo 1.05` for a large one. A slow tempo can blur words.
- **Transcribe every stem with `tools/asr.py`, after pitching.** Pitching can break words. Retake with another
  seed, a slower setting or a respelling until the transcript matches.
- A cut-off line is recorded whole and cut in the mix by the sound that interrupts it.

## Sound effects and music

- Sound effects: `tools/stems.py sfx buzzer|ding|bell|tick|squeak`. Synthesised tones, so no licence question.
- Music: an instrumental bed from a music Space (for example `stabilityai/stable-audio-3`). Ask for instruments, tempo,
  "instrumental only, no vocals", "low intensity so a narrator can talk over it", and the film's length.
- The mix: the bed sits about 13 dB down, dips under speech, and stops dead at each comic cut-off, returning when
  the tension resolves. `tools/assemble.py` does this from the cue sheet (`music`, with its `silence` ranges).
  `tools/mix_music.py` does the same for a cut that already exists and has no bed yet.

## The cue sheet

One `cues.json` is the single source for timing, and `tools/assemble.py` turns it into the finished cut:

    python tools/assemble.py check cues.json               validate, print the timeline and total length
    python tools/assemble.py render cues.json out/cut.mp4  validate, then render; logged in assets_log.jsonl

A small complete example. File paths are relative to the production folder, times are in seconds on the film's
timeline, gains are in dB:

    {
      "width": 1280, "height": 720, "fps": 24,
      "shots": [
        {"clip": "out/s01.mp4", "start": 0.5, "length": 3.0},
        {"still": "out/s02.png", "length": 2.5, "push": 2}
      ],
      "elements": [
        {"type": "caption", "text": "The result holds.", "start": 0.3, "end": 2.8},
        {"type": "label", "text": "Before", "position": "top-left", "start": 3.2, "end": 5.3},
        {"type": "number", "value": "42%", "unit": "of cases", "position": "centre", "start": 3.4, "end": 5.3}
      ],
      "voice": [
        {"file": "out/v01.wav", "at": 0.3},
        {"file": "out/v02.wav", "at": 3.4, "gain": -1}
      ],
      "sfx": [{"file": "out/ding.wav", "at": 3.0, "gain": -6, "length": 0.8}],
      "music": {"file": "out/bed.wav", "gain": -13, "duck": -8, "loop": true, "silence": [[2.9, 3.4]]}
    }

| Part | Fields | What happens |
|---|---|---|
| Master | `width`, `height`, `fps` (default 1280, 720, 24); optional `font` (a font file, not covered by the self-test; default is Pillow's built-in font); optional `fade` (frames, default 3) | One format for the whole film. Drawn elements fade in and out over `fade` frames. |
| `shots`, in order | `clip` with `start` and `length`, or `still` with `length` and `push` (percent); optional `at` | Hard cuts, each shot at its exact length in frames. A clip is scaled to cover the frame and centre-cropped, never stretched. A clip shorter than `start` + `length` is refused. `at` is checked against the running total, to catch a gap. |
| `elements` | `type`, `start`, `end`; optional `color` (a name or `#RRGGBB`) | Drawn by code over the footage. |
| caption | `text` | A band at the bottom, at most two lines. |
| label | `text`, `position` | `top-left`, `top`, `top-right`, `left`, `centre` or `right`. |
| number | `value`, optional `unit`, `position` | A large value with the small unit under it. |
| `voice`, `sfx` | `file`, `at`; optional `gain`, `length` | Placed at `at`. `length` plays only the first seconds: record a cut-off line whole and cut it here. |
| `music` | `file`; optional `gain` (-13), `duck` (-8), `loop` (true), `silence` | The bed is lowered by `duck` while a voice file plays, repeats to cover the film, is silent over each `[start, end]` range in `silence`, and fades out at the end. |

Rules the cue sheet must follow:

- Tie every on-screen element to the line that says it. A number is on screen only while the line about it is
  spoken, and appears at its final value: no count-ups, which show values nobody measured.
- The tool refuses: a missing file, a negative time, a gap between shots, an element or a sound that runs past the
  end of the film, text that does not fit the frame, and a clip that is too short for its shot.
- The tool warns, and still renders: voice files that overlap, a caption faster than 3 words per second (2.5 for
  a label or a number), a caption of more than two lines, a still with no push, and a clip whose frame rate
  differs from the master.
- The output is H.264 with stereo AAC at 48 kHz, constant frame rate. If the mix would clip, the whole mix is
  lowered and the amount is printed.
- `check` prints the cut times in the form `tools/qc_video.py motion --cuts` takes.

`tools/selftest_assemble.py` tests the tool on synthetic clips and tones, with no model and no network.

## Checks (a reviewer who cannot watch or listen can run all three)

1. **Words:** extract the audio of the cut and transcribe it (`tools/asr.py`). Every line present, in order, right
   words.
2. **Timing:** `tools/qc_video.py sound <cut>` prints when sound starts after each pause; compare with the cue
   sheet. `tools/qc_video.py motion <cut> --cuts ...` finds freezes, stutter and jumps.
3. **Picture against words:** one frame from each shot at the moment its key line is spoken, beside that line.
   Read each pair: does the picture show what is being said? Check frame edges for stray marks.

Say plainly what these checks do not cover: how the voices and the music sound. A person must listen.

## Rights and the record

- Only public material goes into prompts. A Space receives, and may log, everything sent to it.
- Prefer Spaces run by the model's own authors. Before publishing, check the licence on each MODEL CARD,
  not the Space's licence field, which covers the Space's code. Several of the example models carry non-commercial,
  revenue-capped or use-restricted licences, and some forbid training other models on their outputs. Record each
  model's licence in the film's credit.
- `assets_log.jsonl` has the Space, its commit, the prompt, the seed and the output for every asset, and the
  command for every processed sound. Write the film's "made with" credit from it, and keep superseded takes listed
  as not used.
- A Space can change or disappear: keep the outputs.
