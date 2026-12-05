"""Quality checks a reviewer who cannot watch or listen can still run on a clip or a finished cut.

    python qc_video.py sheet <video> <out.png> [--frames 4]        contact sheet of evenly spaced frames
    python qc_video.py motion <video> [--cuts 6.0,10.2,18.0]       freezes, stutter and jumps, per shot
    python qc_video.py sound <video-or-audio>                       loudness, peak, and when sound starts after silence

motion reports, for each shot between the given cut times: the longest stretch with no pixel changing (a dead
freeze), how often frames repeat (runs of 3 or more mean stutter from slowing a clip down), and sudden jumps.
It ignores the bottom 22% of the frame, where captions change.
sound prints the times at which sound resumes after a pause; compare them with the cue sheet to check timing.
"""
import argparse
import itertools
import subprocess

import imageio.v3 as iio
import imageio_ffmpeg
import numpy as np
from PIL import Image, ImageDraw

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


def sheet(path, out, frames) -> int:
    clip = iio.imread(path)
    n = len(clip)
    width = 480
    height = int(clip.shape[1] * width / clip.shape[2])
    picks = [round(i * (n - 1) / (frames - 1)) for i in range(frames)]
    page = Image.new("RGB", (width * frames, height))
    for col, i in enumerate(picks):
        im = Image.fromarray(clip[i]).resize((width, height))
        ImageDraw.Draw(im).text((6, 4), f"frame {i}/{n}", fill=(255, 255, 255))
        page.paste(im, (col * width, 0))
    page.save(out)
    print(f"{path}: {n} frames, {clip.shape[2]}x{clip.shape[1]} -> {out}")
    return 0


def motion(path, cuts) -> int:
    fps = iio.immeta(path).get("fps", 30)
    clip = iio.imread(path)
    small = clip[:, ::8, ::8, :].astype(np.int16).mean(axis=3)
    keep = int(small.shape[1] * 0.78)
    diff = np.abs(np.diff(small[:, :keep, :], axis=0)).mean(axis=(1, 2))
    edges = [0.0, *cuts, len(clip) / fps]
    worst = 0
    for start, end in zip(edges, edges[1:]):
        i, j = int(start * fps) + 1, int(end * fps) - 1
        seg = diff[i:j]
        still = seg < 0.05
        freeze = max((len(list(g)) for k, g in itertools.groupby(still) if k), default=0) / fps
        runs, count = [], 0
        for flag in still:
            if flag:
                count += 1
            else:
                runs.append(count + 1)
                count = 0
        stutter = sum(1 for r in runs if 3 <= r <= 8)
        jumps = [round((i + k) / fps, 2) for k, x in enumerate(seg) if x > 12]
        flag = " <-- look" if freeze > 0.8 or stutter > 10 else ""
        print(f"{start:6.1f}-{end:6.1f} s  longest freeze {freeze:4.1f} s  stutter runs {stutter:3d}  "
              f"jumps at {jumps[:5]}{flag}")
        worst = max(worst, 1 if flag else 0)
    return worst


def sound(path) -> int:
    done = subprocess.run([FF, "-hide_banner", "-protocol_whitelist", "file", "-i", path, "-vn", "-af",
                           "ebur128=peak=true,silencedetect=n=-38dB:d=0.35", "-f", "null", "-"],
                          capture_output=True, text=True)
    lines = done.stderr.splitlines()
    print([ln.strip() for ln in lines if ln.strip().startswith(("I:", "LRA:", "Peak:"))][-3:])
    starts = [round(float(ln.split("silence_end: ")[1].split(" ")[0]), 2) for ln in lines if "silence_end" in ln]
    print("sound starts at:", starts)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sheet")
    s.add_argument("video")
    s.add_argument("out")
    s.add_argument("--frames", type=int, default=4, choices=range(2, 65), metavar="2..64")
    m = sub.add_parser("motion")
    m.add_argument("video")
    m.add_argument("--cuts", default="")
    a = sub.add_parser("sound")
    a.add_argument("media")
    args = ap.parse_args()
    checked(getattr(args, "video", None) or args.media)
    if args.cmd == "sheet":
        return sheet(args.video, args.out, args.frames)
    if args.cmd == "motion":
        return motion(args.video, [float(x) for x in args.cuts.split(",") if x])
    return sound(args.media)


if __name__ == "__main__":
    raise SystemExit(main())
