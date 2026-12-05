"""Turn raw voice takes into finished stems, and synthesise sound effects. Every ffmpeg command is logged, with file names only.

    python stems.py voice <raw.wav> <out.wav> [--pitch 1.3 --tempo 0.85]
    python stems.py sfx <buzzer|ding|bell|tick|squeak> <out.wav>

voice: optional pitch shift for a character (pitch > 1 is higher; tempo corrects the speed change), then trims
leading and trailing silence, normalises loudness to -16 LUFS and writes 48 kHz mono.
For example: a small character about 1.3 with tempo 0.85; a large one about 0.9 with tempo 1.05. A slow tempo can
blur words. Always transcribe the result with asr.py: pitching can break a word.

sfx: tones and envelopes only, so nothing needs a licence.
Run from the production folder; appends to ./assets_log.jsonl.
"""
import argparse
import datetime
import json
import subprocess
from pathlib import Path

import imageio_ffmpeg

FF = imageio_ffmpeg.get_ffmpeg_exe()
TRIM = ("silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.03,areverse,"
        "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.06,areverse")
NORM = "loudnorm=I=-16:TP=-1.5:LRA=11"
SFX = {
    "buzzer": ("aevalsrc='0.45*sgn(sin(2*PI*118*t))+0.25*sgn(sin(2*PI*177*t))':d=0.9:s=48000",
               "lowpass=f=1800,afade=t=in:d=0.01,afade=t=out:st=0.78:d=0.12,volume=0.7"),
    "ding": ("aevalsrc='(0.5*sin(2*PI*1760*t)+0.25*sin(2*PI*3520*t)+0.12*sin(2*PI*5280*t))*exp(-5*t)':d=1.2:s=48000",
             "afade=t=in:d=0.003,volume=0.8"),
    "bell": ("aevalsrc='(0.45*sin(2*PI*1318.5*t)+0.3*sin(2*PI*1975.5*t)+0.2*sin(2*PI*2637*t)"
             "+0.1*sin(2*PI*3951*t))*exp(-2.2*t)':d=2.2:s=48000", "afade=t=in:d=0.003,volume=0.8"),
    "tick": ("aevalsrc='0.8*sin(2*PI*2400*t)*exp(-90*t)':d=0.12:s=48000", "volume=0.8"),
    "squeak": ("aevalsrc='0.4*sin(2*PI*(900+2600*t)*t)*exp(-6*t)':d=0.35:s=48000", "afade=t=in:d=0.01,volume=0.7"),
}


# A media file is recognised by its first bytes, never by its name. A playlist or a text file that only carries a
# media extension is refused: handed to a decoder, such a file could make it read other local files or fetch a URL.
def media_kind(path):
    with open(path, "rb") as f:
        head = f.read(16)
    if head[4:8] == b"ftyp":
        return "mp4"
    if head[:4] == bytes.fromhex("1a45dfa3"):
        return "webm"
    if head[:8] == bytes.fromhex("89504e470d0a1a0a"):
        return "png"
    if head[:3] == bytes.fromhex("ffd8ff"):
        return "jpeg"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        return "wav"
    if head[:4] == b"fLaC":
        return "flac"
    if head[:4] == b"OggS":
        return "ogg"
    return None


def checked(*paths):
    """Refuse, before any decoder runs, an input that is missing or is not a real image, video or audio file."""
    for path in paths:
        try:
            kind = media_kind(path)
        except OSError:
            raise SystemExit(f"refused: cannot read {path}") from None
        if kind is None:
            raise SystemExit(f"refused: {path} is not a known image, video or audio file")


def run(args, out, what, source=None) -> int:
    shown = ["ffmpeg", "-y", "-loglevel", "error", *args, out]
    done = subprocess.run([FF, *shown[1:]], capture_output=True, text=True)
    if done.returncode:
        print("ffmpeg failed:", done.stderr[-400:])
        return 1
    record = {"date": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"), "tool": "ffmpeg",
              "what": what, "command": " ".join(Path(c).name if c in (out, source) else c for c in shown), "outputs": [Path(out).name]}
    with open("assets_log.jsonl", "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(record) + "\n")
    print("wrote", out)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("voice")
    v.add_argument("raw")
    v.add_argument("out")
    v.add_argument("--pitch", type=float, default=1.0)
    v.add_argument("--tempo", type=float, default=1.0)
    v.add_argument("--rate", type=int, default=24000, help="sample rate of the raw take")
    s = sub.add_parser("sfx")
    s.add_argument("name", choices=sorted(SFX))
    s.add_argument("out")
    a = ap.parse_args()
    if a.cmd == "sfx":
        src, post = SFX[a.name]
        return run(["-f", "lavfi", "-i", src, "-af", post, "-ac", "1", "-ar", "48000"], a.out,
                   f"sound effect {a.name}: synthesised tones, no source recording")
    checked(a.raw)
    shift = "" if a.pitch == 1.0 else f"asetrate={a.rate}*{a.pitch},aresample={a.rate},atempo={a.tempo},"
    return run(["-protocol_whitelist", "file", "-i", a.raw, "-af", f"{shift}{TRIM},{NORM},aresample=48000", "-ac", "1", "-ar", "48000"], a.out,
               f"voice stem from {Path(a.raw).name}: pitch {a.pitch}, tempo {a.tempo}, trim, loudness, 48 kHz mono", source=a.raw)


if __name__ == "__main__":
    raise SystemExit(main())
