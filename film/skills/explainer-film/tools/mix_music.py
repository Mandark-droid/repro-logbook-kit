"""Put a music bed under a cut that already has voice and sound effects.

    python mix_music.py <cut.mp4> <music.wav> <out.mp4> [--bed-db -13] [--silence 12.0-13.5]

The bed plays at --bed-db, dips further whenever the cut's own audio is speaking (sidechain compression), is cut to
silence over each --silence range (the music stops dead, then returns) and fades out at
the end. A bed shorter than the cut loops. The picture is copied untouched. The command is appended to ./assets_log.jsonl
with file names only.
After mixing, run asr.py on the result: every line must still transcribe correctly over the music.
"""
import argparse
import datetime
import json
import subprocess
from pathlib import Path

import imageio.v3 as iio
import imageio_ffmpeg

FF = imageio_ffmpeg.get_ffmpeg_exe()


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


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cut")
    ap.add_argument("music")
    ap.add_argument("out")
    ap.add_argument("--bed-db", type=float, default=-13.0)
    ap.add_argument("--silence", default="")
    a = ap.parse_args()
    checked(a.cut, a.music)
    length = iio.immeta(a.cut)["duration"]
    bed = f"[1:a]atrim=0:{length},volume={a.bed_db}dB"
    for span in [s for s in a.silence.split(",") if s]:
        start, end = (float(x) for x in span.split("-"))
        bed += f",volume='if(between(t,{start},{end}),0,1)':eval=frame,afade=t=in:st={end}:d=0.8"
    bed += f",afade=t=in:st=0:d=0.4,afade=t=out:st={max(0.0, length - 0.8):.2f}:d=0.8[m];"
    graph = (bed + "[0:a]asplit=2[v1][v2];[m][v1]sidechaincompress=threshold=0.03:ratio=6:attack=15:release=350[md];"
             "[v2][md]amix=inputs=2:normalize=0,alimiter=limit=0.9[a]")
    shown = ["ffmpeg", "-y", "-loglevel", "error", "-protocol_whitelist", "file", "-i", a.cut, "-protocol_whitelist", "file", "-stream_loop", "-1", "-i", a.music, "-filter_complex", graph,
             "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", a.out]
    done = subprocess.run([FF, *shown[1:]], capture_output=True, text=True)
    if done.returncode:
        print("ffmpeg failed:", done.stderr[-400:])
        return 1
    record = {"date": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"), "tool": "ffmpeg",
              "what": f"music bed mixed under {Path(a.cut).name}: bed {a.bed_db} dB, ducked under the voice, "
                      f"silent over {a.silence or 'no ranges'}",
              "command": " ".join(Path(c).name if c in (a.cut, a.music, a.out) else c for c in shown), "outputs": [Path(a.out).name]}
    with open("assets_log.jsonl", "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(record) + "\n")
    print("wrote", a.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
