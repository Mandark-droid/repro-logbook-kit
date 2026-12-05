# Sample: "Does it hold?"

A 19-second film made from start to finish with the `explainer-film` skill and its tools, to show what the
method produces and what record it leaves. Watch it: [`sample.mp4`](sample.mp4).

![Three frames of the sample film](poster.jpg)

A clay beaver in a hard hat inspects a bridge of craft sticks. The bridge stands for a claim made in a paper;
loading it with bricks stands for running the experiment again.

## How it was made, in the skill's order

| Step | Tool | Where it ran | Result |
|---|---|---|---|
| Facts | by hand | | [`facts.md`](facts.md): three facts, each with its source |
| Script | by hand | | [`script.md`](script.md): six shots, one character, one world |
| Reference frame | `gen_modal.py image` | Modal, L4 | one wide still at 1280x720 (FLUX.2 klein 4B, 4 steps) |
| Keyframes | `gen_modal.py image` | Modal, L4 | five more shots, each an edit of the reference frame by the same model |
| Voice | `gen_modal.py voice`, `stems.py voice` | Modal, T4; local | five lines, one file per sentence (Chatterbox, built-in voice), trimmed and levelled |
| Voice check | Whisper | local | every line transcribed and compared with the script |
| Motion | `gen_modal.py video` | Modal, L40S | four clips of 81 frames at 1280x704 (Wan 2.2 TI2V 5B) |
| Sound effects | `stems.py sfx` | local | three synthesised tones |
| Music | [`bed.py`](bed.py) | local | a marimba-like bed made by code from sine tones |
| Cut | `assemble.py` | local | [`cues.json`](cues.json) rendered to `sample.mp4`: captions and the three verdict labels are drawn by code |

Every generated asset is one line in [`assets_log.jsonl`](assets_log.jsonl): the model and its exact commit, the
prompt, the seed, the settings, the GPU and the seconds it took. On Modal the whole film used about three minutes
of T4, four minutes of L4 and fourteen minutes of L40S.

## What the checks found

- **Words.** The cut transcribes as "A paper makes a claim, this bridge holds, but does it hold? So we build it
  again and test it ourselves. Every result is written down, even the wobbly ones. Then one honest verdict.", which
  is the script.
- **Motion.** No freeze, no stutter and no jump in any shot.
- **Picture against words.** One frame per line was read against its line; the poster above shows three of them.
- **Retakes.** Three keyframes were taken again with tighter prompts: one had a brick floating in the air, one
  showed the bridge from too far away to use, and one had a stray sheet of paper. The first takes stay in the log
  (`s3_brick.png`, `s4_load_b.png`, `s6_end.png`) and are not used. The cut was rendered twice; the second
  render gives two captions more time on screen.
- **Not checked by any tool:** how the voice and the music sound. A person has to listen. With a music bed under
  the whole film, `qc_video.py sound` finds no pauses to report, so voice timing was read from the transcript.

## Limits of this sample

It is a quarter of the length the method is written for, and two of its six shots are stills with a slow push.
The intermediate stills, clips and sound files named in the cue sheet are not kept in this folder; the log records
how each was made.

## Models and licences

FLUX.2 klein 4B (Apache-2.0), Wan 2.2 TI2V 5B (Apache-2.0), Chatterbox (MIT), Whisper for the transcript check
(MIT). Check each model card before reusing the method for your own purpose.
