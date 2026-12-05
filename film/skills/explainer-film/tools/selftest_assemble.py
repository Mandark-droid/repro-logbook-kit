"""Self-test for assemble.py. Needs no model and no network.

    python selftest_assemble.py [<folder>]

It synthesises two test clips, a still, two voice-like tones, a sound effect and a music-like tone, writes cue
sheets that use every feature, runs check and render, decodes the result and asserts on it. Without <folder> it
works in a temporary folder and removes it; with <folder> the files are kept there so the cuts can be looked at.
Prints one line per assertion, then PASS or FAIL. Exit code 0 or 1.
"""
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import imageio.v3 as iio
import imageio_ffmpeg
import numpy as np
from PIL import Image

FF = imageio_ffmpeg.get_ffmpeg_exe()
TOOL = Path(__file__).resolve().parent / "assemble.py"
W, H, FPS, RATE = 320, 180, 24, 48000
RESULTS = []


def ok(name, passed, detail=""):
    RESULTS.append(bool(passed))
    print(f"{'ok  ' if passed else 'FAIL'}  {name}" + (f"  [{detail}]" if detail else ""))


def tool(work, *args):
    done = subprocess.run([sys.executable, str(TOOL), *args], cwd=work, capture_output=True, text=True)
    return done.returncode, done.stdout + done.stderr


def write_clip(path, width, height, seconds, colours):
    """Moving coloured bars with a white square in the middle, encoded with the bundled ffmpeg."""
    enc = subprocess.Popen([FF, "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s",
                            f"{width}x{height}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-crf", "12",
                            "-pix_fmt", "yuv420p", str(path)], stdin=subprocess.PIPE)
    bar, side = width // 8, height // 3
    for k in range(round(seconds * FPS)):
        frame = np.zeros((height, width, 3), dtype=np.uint8)
        for x in range(0, width, bar):
            frame[:, x:x + bar] = colours[((x // bar) + k // 6) % len(colours)]
        frame[(height - side) // 2:(height + side) // 2, (width - side) // 2:(width + side) // 2] = 255
        enc.stdin.write(frame.tobytes())
    enc.stdin.close()
    enc.wait()


def write_tone(path, hertz, seconds, level=0.3, decay=0.0):
    t = np.arange(round(seconds * RATE)) / RATE
    tone = level * np.sin(2 * np.pi * hertz * t) * np.exp(-decay * t)
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(RATE)
        f.writeframes((tone * 32767).astype("<i2").tobytes())


def frames_of(path):
    done = subprocess.run([FF, "-v", "error", "-i", str(path), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                          capture_output=True)
    return np.frombuffer(done.stdout, dtype=np.uint8).reshape(-1, H, W, 3).astype(np.int16)


def audio_of(path):
    done = subprocess.run([FF, "-v", "error", "-i", str(path), "-vn", "-f", "f32le", "-ac", "2", "-ar", str(RATE),
                           "-"], capture_output=True)
    return np.frombuffer(done.stdout, dtype="<f4").reshape(-1, 2)[:, 0]


def level_at(audio, hertz, start, end):
    """Level in dB of one frequency over a stretch of the audio."""
    part = audio[int(start * RATE):int(end * RATE)]
    spectrum = np.abs(np.fft.rfft(part * np.hanning(len(part)))) / len(part)
    return 20 * np.log10(spectrum[round(hertz * len(part) / RATE)] + 1e-9)


def diff(a, b):
    return float(np.abs(a - b).mean())


def run(work):
    out = work / "out"
    out.mkdir(parents=True, exist_ok=True)
    write_clip(out / "a.mp4", 800, 360, 2.5, [(190, 60, 40), (40, 110, 180), (60, 150, 70)])     # wider than master
    write_clip(out / "b.mp4", 320, 240, 2.0, [(150, 60, 160), (190, 150, 40), (40, 150, 150)])   # taller than master
    yy, xx = np.mgrid[0:360, 0:640]
    board = (((xx // 20 + yy // 20) % 2) * 90 + 60).astype(np.uint8)
    Image.fromarray(np.stack([board, board // 2 + 40, 200 - board], axis=2)).save(out / "still.png")
    write_tone(out / "v1.wav", 440, 1.0)
    write_tone(out / "v2.wav", 440, 0.8)
    write_tone(out / "ding.wav", 2000, 0.6, decay=6.0)
    write_tone(out / "bed.wav", 1000, 1.5)

    cue = {"width": W, "height": H, "fps": FPS, "fade": 2,
           "shots": [{"clip": "out/a.mp4", "start": 0.25, "length": 2.0},
                     {"still": "out/still.png", "length": 2.0, "push": 2},
                     {"clip": "out/b.mp4", "start": 0.0, "length": 1.5, "at": 4.0}],
           "elements": [{"type": "caption", "text": "The result holds.", "start": 0.5, "end": 2.0},
                        {"type": "label", "text": "Before", "position": "top-right", "start": 2.2, "end": 3.8},
                        {"type": "number", "value": "42%", "unit": "of cases", "position": "centre",
                         "color": "#ffd24a", "start": 2.4, "end": 3.8},
                        {"type": "caption", "text": "It holds again.", "start": 4.2, "end": 5.4}],
           "voice": [{"file": "out/v1.wav", "at": 0.5}, {"file": "out/v2.wav", "at": 4.2, "gain": -2}],
           "sfx": [{"file": "out/ding.wav", "at": 2.0, "gain": -6, "length": 0.2}],
           "music": {"file": "out/bed.wav", "gain": -13, "duck": -8, "loop": True, "silence": [[3.0, 3.3]]}}
    total, count = 5.5, 132

    def sheet(name, **changes):
        (work / name).write_text(json.dumps({**cue, **changes}, indent=1), encoding="utf-8", newline="\n")
        return name

    sheet("cues.json")
    code, text = tool(work, "check", "cues.json")
    ok("check accepts the full cue sheet with no warning", code == 0 and "warning" not in text,
       text.strip().splitlines()[-1] if text.strip() else "")
    ok("check prints the total length and frame count", f"total {total:.3f} s, {count} frames" in text)
    ok("check renders nothing", not (work / "assets_log.jsonl").exists() and not list(work.glob("*.mp4")))
    code, text = tool(work, "render", "cues.json", "out/cut.mp4")
    ok("render succeeds", code == 0 and (out / "cut.mp4").is_file(), text.strip()[-200:] if code else "")
    code, text = tool(work, "render", sheet("plain.json", elements=[]), "out/plain.mp4")
    ok("render without elements succeeds", code == 0, text.strip()[-200:] if code else "")
    if not all(RESULTS):
        return

    cut, plain = frames_of(out / "cut.mp4"), frames_of(out / "plain.mp4")
    meta = iio.immeta(out / "cut.mp4")
    ok("exact frame count", len(cut) == count, f"{len(cut)} frames")
    ok("frame size", tuple(meta["size"]) == (W, H), str(meta["size"]))
    probe = subprocess.run([FF, "-hide_banner", "-i", str(out / "cut.mp4"), "-vf", "showinfo", "-f", "null", "-"],
                           capture_output=True, text=True).stderr
    times = [float(x) for x in re.findall(r"pts_time:\s*([0-9.]+)", probe)]
    steps = np.diff(times)
    ok("constant frame rate", len(times) == count and abs(meta["fps"] - FPS) < 1e-6
       and float(np.abs(steps - 1 / FPS).max()) < 1e-3, f"fps {meta['fps']}, step {steps.min():.4f}-{steps.max():.4f}")
    ok("H.264, yuv420p, stereo AAC at 48 kHz", all(s in probe for s in ("h264", "yuv420p", "aac", "48000 Hz",
                                                                       "stereo")))
    audio = audio_of(out / "cut.mp4")
    ok("audio length within one frame", abs(len(audio) / RATE - total) <= 1 / FPS, f"{len(audio) / RATE:.4f} s")
    data = (out / "cut.mp4").read_bytes()
    ok("faststart: index before the media data", 0 < data.find(b"moov") < data.find(b"mdat"))
    places = [str(p).encode() for p in (work, work.as_posix(), Path(tempfile.gettempdir()), Path.home())]
    ok("no local path in the file", not any(p in data for p in places) and b"mix.wav" not in data)

    band = slice(int(H * 0.78), H)
    ok("caption drawn in the bottom band", diff(cut[30, band], plain[30, band]) > 8
       and diff(cut[30, :H // 2], plain[30, :H // 2]) < 3,
       f"band {diff(cut[30, band], plain[30, band]):.1f}, top {diff(cut[30, :H // 2], plain[30, :H // 2]):.1f}")
    centre = (slice(H // 4, 3 * H // 4), slice(W // 4, 3 * W // 4))
    corner = (slice(0, H // 4), slice(W // 2, W))
    ok("number drawn in the centre", diff(cut[72][centre], plain[72][centre]) > 8,
       f"{diff(cut[72][centre], plain[72][centre]):.1f}")
    ok("label drawn top-right", diff(cut[72][corner], plain[72][corner]) > 4,
       f"{diff(cut[72][corner], plain[72][corner]):.1f}")
    ok("nothing drawn outside element times", diff(cut[50], plain[50]) < 2, f"{diff(cut[50], plain[50]):.2f}")
    ok("hard cuts on the exact frames", min(diff(plain[47], plain[48]), diff(plain[95], plain[96])) > 20
       and max(diff(plain[46], plain[47]), diff(plain[96], plain[97])) < 15,
       f"cuts {diff(plain[47], plain[48]):.0f} {diff(plain[95], plain[96]):.0f}, "
       f"inside {diff(plain[46], plain[47]):.0f} {diff(plain[96], plain[97]):.0f}")
    for name, index in (("wide clip", 10), ("tall clip", 110)):
        white = (plain[index] > 225).all(axis=2)
        wide, tall = int(white.any(axis=0).sum()), int(white.any(axis=1).sum())
        ok(f"{name} covers the frame without stretching", abs(wide - tall) <= 3 and wide > 40, f"{wide}x{tall}")
    moving = [diff(plain[k], plain[k + 1]) for k in range(48, 95)]
    ok("still pushes in on every frame", diff(plain[48], plain[95]) > 1 and min(moving) > 0,
       f"first to last {diff(plain[48], plain[95]):.2f}, least step {min(moving):.3f}")

    under, free = level_at(audio, 1000, 0.8, 1.4), level_at(audio, 1000, 2.4, 2.9)
    ok("music lower under a voice", -10.5 < under - free < -5.5, f"{under:.1f} dB under, {free:.1f} dB free")
    quiet = level_at(audio, 1000, 3.05, 3.25)
    ok("music silent over a silence range", quiet < free - 25, f"{quiet:.1f} dB")
    ok("voice present", level_at(audio, 440, 0.6, 1.4) > under + 6, f"{level_at(audio, 440, 0.6, 1.4):.1f} dB")
    ok("sound effect cut to its length", level_at(audio, 2000, 2.02, 2.18) > level_at(audio, 2000, 2.3, 2.5) + 25)

    log_text = (work / "assets_log.jsonl").read_text(encoding="utf-8")
    record = json.loads(log_text.splitlines()[0])
    ok("log line complete", record.get("tool") == "assemble" and record.get("cues") == "cues.json"
       and record.get("outputs") == ["cut.mp4"] and record.get("frames") == count
       and record.get("duration") == total and record.get("sha256") == hashlib.sha256(data).hexdigest()
       and len(record.get("cues_sha256", "")) == 64 and record.get("date", "").endswith("+00:00"))
    ok("log has file names only", work.name not in log_text and ":" + chr(92) not in log_text
       and "/" not in "".join(record["outputs"]) + record["cues"] and "\r" not in log_text)

    def refused(name, word, **changes):
        code, text = tool(work, "check", sheet("bad.json", **changes))
        ok(f"refused: {name}", code == 1 and word in text, f"exit {code}")

    short = [{"clip": "out/a.mp4", "start": 1.0, "length": 2.0}]
    refused("clip too short", "too short", shots=short, elements=[], voice=[], sfx=[])
    code, text = tool(work, "render", "bad.json", "out/bad.mp4")
    ok("refused: render of a clip too short", code == 1 and not (out / "bad.mp4").exists(), f"exit {code}")
    refused("missing file", "not found", voice=[{"file": "out/none.wav", "at": 0.5}])
    refused("gap between shots", "gap", shots=[cue["shots"][0], {**cue["shots"][2], "at": 2.5}], elements=[],
            voice=[cue["voice"][0]])
    refused("element past the end", "past the end",
            elements=[{"type": "caption", "text": "Late.", "start": 5.0, "end": 6.0}])
    refused("negative time", "at least 0", sfx=[{"file": "out/ding.wav", "at": -1}])
    code, text = tool(work, "check", sheet("warn.json", voice=[cue["voice"][0], {"file": "out/v2.wav", "at": 1.0}],
                                           elements=[{"type": "caption", "start": 0.5, "end": 1.5,
                                                      "text": "one two three four five six"}]))
    ok("warned, not refused: overlapping voices and a fast caption", code == 0 and "overlap" in text
       and "words per second" in text, f"exit {code}")
    code, text = tool(work, "render", sheet("loud.json", voice=[{"file": "out/v1.wav", "at": 0.5, "gain": 14}]),
                      "out/loud.mp4")
    peak = float(np.abs(audio_of(out / "loud.mp4")).max()) if code == 0 else 9.0
    ok("a clipping mix is lowered and reported", code == 0 and "would clip" in text and peak <= 1.0,
       f"peak {peak:.2f}")


def main() -> int:
    keep = len(sys.argv) > 1
    work = Path(sys.argv[1]).resolve() if keep else Path(tempfile.mkdtemp(prefix="assemble_selftest_"))
    try:
        run(work)
    finally:
        if not keep:
            shutil.rmtree(work, ignore_errors=True)
    passed = bool(RESULTS) and all(RESULTS)
    print(f"{'PASS' if passed else 'FAIL'}: {sum(RESULTS)} of {len(RESULTS)} assertions")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
