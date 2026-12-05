"""Assemble the finished cut from one cue sheet: shots, code-drawn text, voice, sound effects and music.

    python assemble.py check <cues.json>              validate, print the timeline and total length; render nothing
    python assemble.py render <cues.json> <out.mp4>   validate, then render the cut

Run it from the production folder: every file path in the cue sheet is relative to it. render appends one line to
./assets_log.jsonl (cue sheet and output with their sha256, frame count, duration). Exit code 0 is a clean check or
a finished render, 1 is a refusal, 2 is a usage error. Warnings are printed and do not stop a render.

The cue sheet (all times in seconds on the film's timeline unless noted):

    {"width": 1280, "height": 720, "fps": 24,          master format; these are the defaults
     "font": "fonts/Example.ttf",                      optional font file (not covered by the self-test); default is Pillow's built-in font
     "fade": 3,                                        optional fade in and out of drawn elements, in frames
     "shots": [                                        in order, hard cuts, no gaps
       {"clip": "out/s01.mp4", "start": 0.5, "length": 3.0},     seconds of the clip to use, from "start"
       {"still": "out/s02.png", "length": 2.5, "push": 2}],      slow push-in, in percent over the shot
     "elements": [                                     drawn by code over the footage
       {"type": "caption", "text": "The result holds.", "start": 0.2, "end": 2.8},
       {"type": "label", "text": "Before", "position": "top-left", "start": 3.0, "end": 5.0},
       {"type": "number", "value": "42%", "unit": "of cases", "position": "centre", "start": 3.2, "end": 5.0}],
     "voice": [{"file": "out/v01.wav", "at": 0.3, "gain": 0}],
     "sfx": [{"file": "out/ding.wav", "at": 2.9, "gain": -6, "length": 0.8}],
     "music": {"file": "out/bed.wav", "gain": -13, "duck": -8, "loop": true, "silence": [[2.9, 3.4]]}}

Shots. Each shot is delivered at its exact length in frames. A clip is scaled to cover the master frame and
centre-cropped, never stretched. A clip shorter than "start" + "length" is refused: a frame is never frozen and a
clip is never slowed down. An optional "at" on a shot is checked against the running total, to catch gaps.
Elements. caption: a band at the bottom, wrapped to at most two lines. label: text at "position" (top-left, top,
top-right, left, centre, right). number: a large value with an optional small "unit" under it, shown at its final
value. Any element takes an optional "color" (a name or #RRGGBB).
Audio. "gain" is in dB. "length" plays only the first seconds of a file. The music bed is lowered by "duck" dB
while a voice file plays, repeats to cover the film when "loop" is true, is silent over each "silence" range, and
fades out at the end. The mix is stereo AAC at 48 kHz; if it would clip, the whole mix is lowered and this is said.
"""
import datetime
import hashlib
import json
import math
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import imageio.v3 as iio
import imageio_ffmpeg
import numpy as np
from PIL import Image, ImageColor, ImageDraw, ImageFont

FF = imageio_ffmpeg.get_ffmpeg_exe()
RATE = 48000
POSITIONS = {"top-left": (0.0, 0.0), "top": (0.5, 0.0), "top-right": (1.0, 0.0),
             "left": (0.0, 0.5), "centre": (0.5, 0.5), "center": (0.5, 0.5), "right": (1.0, 0.5)}
PACE = {"caption": 3.0, "label": 2.5, "number": 2.5}   # words per second a viewer can read
KEYS = {"top": {"width", "height", "fps", "font", "fade", "shots", "elements", "voice", "sfx", "music"},
        "shot": {"clip", "still", "start", "length", "push", "at"},
        "element": {"type", "text", "value", "unit", "position", "color", "start", "end"},
        "sound": {"file", "at", "gain", "length"},
        "music": {"file", "gain", "duck", "loop", "silence"}}


class Refuse(Exception):
    """The cue sheet or a source file cannot give a correct cut."""


def db(value):
    return 10.0 ** (value / 20.0)


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def number(errors, item, key, what, default=None, low=0.0):
    """Read a numeric field; record an error and return a harmless value when it is missing or out of range."""
    value = item.get(key, default)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or (low is not None and value < low):
        limit = "" if low is None else f" of at least {low:g}"
        errors.append(f"{what}: '{key}' must be a number{limit}, got {value!r}")
        return low or 0.0
    return float(value)


# A media file is recognised by its first bytes, never by its name. A playlist or a text file that only carries a
# media extension is refused: handed to ffmpeg, such a file could make it read other local files or fetch a URL.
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


def exists(errors, path, what):
    if not (isinstance(path, str) and Path(path).is_file()):
        errors.append(f"{what}: file not found: {path}")
        return False
    if not Path(path).resolve().is_relative_to(Path.cwd().resolve()):
        errors.append(f"{what}: {path} is outside the production folder")
        return False
    if what == "font":   # only the font slot takes a font, and it is recognised by its first bytes too
        with open(path, "rb") as f:
            head = f.read(4)
        if head not in (bytes.fromhex("00010000"), b"OTTO", b"ttcf", b"true"):
            errors.append(f"{what}: {path} is not a TrueType or OpenType font file")
            return False
        return True
    if media_kind(path) is None:
        errors.append(f"{what}: {path} is not a known image, video or audio file")
        return False
    return True


def unknown_keys(warns, item, kind, what):
    extra = sorted(set(item) - KEYS[kind])
    if extra:
        warns.append(f"{what}: unknown field(s) {', '.join(extra)} ignored")


def decode_audio(path):
    """Any audio file -> float32 array of shape (samples, 2) at 48 kHz."""
    # A .wav is named as such: a pure tone can otherwise be mistaken for another format by content probing.
    named = ["-f", "wav"] if Path(path).suffix.lower() == ".wav" else []
    done = subprocess.run([FF, "-v", "error", "-protocol_whitelist", "file", *named, "-i", str(path), "-vn", "-f", "f32le", "-ac", "2", "-ar",
                           str(RATE), "-"], capture_output=True)
    if done.returncode or not done.stdout:
        raise Refuse(f"{path}: no audio could be decoded")
    return np.frombuffer(done.stdout, dtype="<f4").reshape(-1, 2).copy()


# ---------------------------------------------------------------- drawn elements

def load_font(path, size):
    return ImageFont.truetype(path, size) if path else ImageFont.load_default(size=size)


def wrap(text, font, width):
    lines, line = [], ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if line and font.getlength(trial) > width:
            lines.append(line)
            line = word
        else:
            line = trial
    return lines + [line] if line else lines


def draw_element(el, text, width, height, font_path):
    """Draw one element once. Returns x, y, rgb, alpha (float arrays) and the number of text lines."""
    kind = el["type"]
    pad, margin = round(height * 0.02), round(height * 0.04)
    if kind == "caption":
        font = load_font(font_path, round(height * 0.05))
        rows = [(line, font) for line in wrap(text, font, width * 0.9)]
    elif kind == "label":
        rows = [(text, load_font(font_path, round(height * 0.045)))]
    else:
        rows = [(text, load_font(font_path, round(height * 0.16)))]
        if el.get("unit"):
            rows.append((str(el["unit"]), load_font(font_path, round(height * 0.045))))
    heights = [sum(font.getmetrics()) for _, font in rows]
    widest = max(font.getlength(line) for line, font in rows)
    w = width if kind == "caption" else math.ceil(widest) + 4 * pad
    h = sum(heights) + 2 * pad
    if widest > width * 0.9 or h > height - 2 * margin:
        raise Refuse("the text does not fit the frame; shorten it")
    plate = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(plate)
    draw.rounded_rectangle((0, 0, w - 1, h - 1), radius=0 if kind == "caption" else pad, fill=(0, 0, 0, 160))
    colour = ImageColor.getrgb(el.get("color", "white"))[:3]
    y = pad
    for (line, font), row_height in zip(rows, heights):
        draw.text((w / 2, y), line, font=font, fill=(*colour, 255), anchor="ma")
        y += row_height
    if kind == "caption":
        x, y = 0, height - margin - h
    else:
        ax, ay = POSITIONS[el.get("position", "top-left" if kind == "label" else "centre")]
        x, y = round(margin + ax * (width - 2 * margin - w)), round(margin + ay * (height - 2 * margin - h))
    pixels = np.asarray(plate, dtype=np.float32)
    return x, y, pixels[..., :3], pixels[..., 3:] / 255.0, len(rows)


def composite(frame, layers, index, fade):
    for layer in layers:
        if layer["f0"] <= index < layer["f1"]:
            k = min(1.0, (index - layer["f0"] + 1) / (fade + 1), (layer["f1"] - index) / (fade + 1))
            h, w = layer["alpha"].shape[:2]
            region = frame[layer["y"]:layer["y"] + h, layer["x"]:layer["x"] + w]
            alpha = layer["alpha"] * k
            region[:] = (region * (1.0 - alpha) + layer["rgb"] * alpha + 0.5).astype(np.uint8)
    return frame


# ---------------------------------------------------------------- validation and planning

def plan(cue):
    """Validate the cue sheet and return everything a render needs. Raises Refuse listing every error."""
    errors, warns = [], []
    if not isinstance(cue, dict):
        raise Refuse("the cue sheet must be a JSON object")
    unknown_keys(warns, cue, "top", "cue sheet")
    width, height = cue.get("width", 1280), cue.get("height", 720)
    if not all(isinstance(v, int) and v >= 16 and v % 2 == 0 for v in (width, height)):
        raise Refuse(f"width and height must be even whole numbers of at least 16, got {width!r} x {height!r}")
    fps = number(errors, cue, "fps", "cue sheet", 24, 1.0)
    fade = int(number(errors, cue, "fade", "cue sheet", 3))
    font_path = cue.get("font")
    if font_path is not None and not exists(errors, font_path, "font"):
        font_path = None
    half = 0.5 / fps

    def frame_at(seconds):
        return int(seconds * fps + 0.5 + 1e-9)

    shots, t = [], 0.0
    for i, shot in enumerate(cue.get("shots") or [], 1):
        what = f"shot {i}"
        unknown_keys(warns, shot, "shot", what)
        if ("clip" in shot) == ("still" in shot):
            errors.append(f"{what}: needs exactly one of 'clip' or 'still'")
            continue
        kind = "clip" if "clip" in shot else "still"
        length = number(errors, shot, "length", what, low=1.0 / fps)
        start = number(errors, shot, "start", what, 0.0) if kind == "clip" else 0.0
        push = number(errors, shot, "push", what, 0.0) if kind == "still" else 0.0
        if "at" in shot and abs(number(errors, shot, "at", what) - t) > half:
            side = "a gap" if shot["at"] > t else "an overlap"
            errors.append(f"{what}: 'at' is {shot['at']} but the shots before it end at {t:.3f}: {side}")
        if exists(errors, shot[kind], what):
            try:
                if kind == "still":
                    with Image.open(shot["still"]) as im:
                        im.verify()
                    if push == 0:
                        warns.append(f"{what}: a still with no push is a frozen picture; give it a small push")
                    elif push > 20:
                        errors.append(f"{what}: 'push' is a percent between 0 and 20, got {push:g}")
                else:
                    meta = iio.immeta(shot["clip"])
                    long = float(meta.get("duration") or 0.0)
                    if start + length > long + half:
                        errors.append(f"{what}: {shot['clip']} is {long:.2f} s long, too short for {length:g} s "
                                      f"from {start:g} s. Use a shorter length or another clip: a frame is never "
                                      "frozen and a clip is never slowed down.")
                    if abs(float(meta.get("fps") or fps) - fps) > 0.01:
                        warns.append(f"{what}: {shot['clip']} runs at {meta.get('fps')} frames per second, the "
                                     f"master at {fps:g}: frames will repeat or drop")
            except Refuse:
                raise
            except Exception as err:
                errors.append(f"{what}: cannot read {shot[kind]}: {type(err).__name__}")
        shots.append({"kind": kind, "file": shot[kind], "start": start, "push": push, "t0": t, "t1": t + length,
                      "f0": frame_at(t), "f1": frame_at(t + length)})
        t += length
    if not shots:
        errors.append("the cue sheet has no usable shots")
    total = t

    layers = []
    for i, el in enumerate(cue.get("elements") or [], 1):
        kind = el.get("type")
        what = f"element {i} ({kind})"
        if kind not in PACE:
            errors.append(f"{what}: 'type' must be caption, label or number")
            continue
        unknown_keys(warns, el, "element", what)
        text = str(el.get("value" if kind == "number" else "text", "")).strip()
        start, end = number(errors, el, "start", what), number(errors, el, "end", what)
        if not text:
            errors.append(f"{what}: needs a {'value' if kind == 'number' else 'text'}")
        elif end <= start:
            errors.append(f"{what}: 'end' must be after 'start'")
        elif end > total + half:
            errors.append(f"{what}: ends at {end:g} s, past the end of the film ({total:.3f} s)")
        elif el.get("position", "centre") not in POSITIONS or (kind == "caption" and "position" in el):
            errors.append(f"{what}: 'position' must be one of {', '.join(sorted(POSITIONS))} (not for captions)")
        else:
            try:
                x, y, rgb, alpha, lines = draw_element(el, text, width, height, font_path)
            except (Refuse, ValueError, OSError) as err:
                errors.append(f"{what}: {err}")
                continue
            words = len(text.split()) + len(str(el.get("unit", "")).split())
            if words / (end - start) > PACE[kind]:
                warns.append(f"{what}: {words} words in {end - start:.2f} s is faster than {PACE[kind]:g} words "
                             "per second")
            if lines > 2:
                warns.append(f"{what}: wraps to {lines} lines; a caption band holds two")
            layers.append({"kind": kind, "text": text, "t0": start, "t1": end, "f0": frame_at(start),
                           "f1": min(frame_at(end), frame_at(total)), "x": x, "y": y, "rgb": rgb, "alpha": alpha})

    sounds = []
    for kind in ("voice", "sfx"):
        for i, item in enumerate(cue.get(kind) or [], 1):
            what = f"{kind} {i}"
            unknown_keys(warns, item, "sound", what)
            at = number(errors, item, "at", what, 0.0)
            gain = number(errors, item, "gain", what, 0.0, None)
            if not exists(errors, item.get("file"), what):
                continue
            pcm = decode_audio(item["file"])
            if "length" in item:
                pcm = pcm[:int(number(errors, item, "length", what, low=0.02) * RATE)]
                pcm[-480:] *= np.linspace(1.0, 0.0, len(pcm[-480:]), dtype=np.float32)[:, None]
            end = at + len(pcm) / RATE
            if end > total + 2 * half:
                errors.append(f"{what}: {item['file']} ends at {end:.2f} s, past the end of the film "
                              f"({total:.3f} s). Move it, or set a 'length' to cut it.")
            sounds.append({"kind": kind, "file": item["file"], "at": at, "end": end, "gain": gain, "pcm": pcm})
    voices = sorted((s for s in sounds if s["kind"] == "voice"), key=lambda s: s["at"])
    for a, b in zip(voices, voices[1:]):
        if b["at"] < a["end"] - 1e-6:
            warns.append(f"voice files overlap: {a['file']} runs to {a['end']:.2f} s, {b['file']} starts at "
                         f"{b['at']:.2f} s")

    music = cue.get("music")
    if music is not None:
        unknown_keys(warns, music, "music", "music")
        bed = {"file": music.get("file"), "gain": number(errors, music, "gain", "music", -13.0, None),
               "duck": -abs(number(errors, music, "duck", "music", -8.0, None)), "loop": bool(music.get("loop", True)),
               "silence": music.get("silence") or []}
        if not all(isinstance(r, list) and len(r) == 2 and 0 <= r[0] < r[1] for r in bed["silence"]):
            errors.append("music: 'silence' must be a list of [start, end] pairs")
        if exists(errors, bed["file"], "music"):
            bed["pcm"] = decode_audio(bed["file"])
        music = bed

    for line in warns:
        print("warning:", line)
    if errors:
        raise Refuse("\n".join(errors))
    return {"width": width, "height": height, "fps": fps, "fade": fade, "shots": shots, "layers": layers,
            "sounds": sounds, "music": music, "total": total, "frames": frame_at(total)}


def show(p):
    print(f"master {p['width']}x{p['height']} at {p['fps']:g} frames per second")
    for i, s in enumerate(p["shots"], 1):
        detail = f"from {s['start']:g} s" if s["kind"] == "clip" else f"push {s['push']:g}%"
        print(f"  shot {i:2d}  {s['t0']:7.3f}-{s['t1']:7.3f} s  {s['f1'] - s['f0']:5d} frames  {s['kind']:5s} "
              f"{s['file']}  {detail}")
    for layer in p["layers"]:
        print(f"  {layer['kind']:8s} {layer['t0']:7.3f}-{layer['t1']:7.3f} s  {layer['text']}")
    for s in p["sounds"]:
        print(f"  {s['kind']:8s} {s['at']:7.3f}-{s['end']:7.3f} s  {s['file']}  {s['gain']:+g} dB")
    if p["music"]:
        m = p["music"]
        print(f"  music    {m['file']}  {m['gain']:+g} dB, {m['duck']:+g} dB under voice, loop {m['loop']}")
    print("cuts at:", ",".join(f"{s['t0']:.3f}" for s in p["shots"][1:]) or "none")
    print(f"total {p['total']:.3f} s, {p['frames']} frames")


# ---------------------------------------------------------------- picture

def clip_frames(shot, width, height, fps):
    count, size = shot["f1"] - shot["f0"], width * height * 3
    scale = f"fps={fps:g},scale={width}:{height}:force_original_aspect_ratio=increase:flags=lanczos"
    proc = subprocess.Popen([FF, "-v", "error", "-protocol_whitelist", "file", "-ss", f"{shot['start']:.6f}", "-i", shot["file"], "-an", "-vf",
                             f"{scale},crop={width}:{height},setsar=1", "-frames:v", str(count), "-f", "rawvideo",
                             "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    try:
        for done in range(count):
            data = proc.stdout.read(size)
            if len(data) < size:
                raise Refuse(f"{shot['file']} gave only {done} of {count} frames from {shot['start']:g} s: the "
                             "clip is too short. A frame is never frozen and a clip is never slowed down.")
            yield np.frombuffer(data, dtype=np.uint8).reshape(height, width, 3).copy()
    finally:
        proc.stdout.close()
        proc.kill()
        proc.wait()


def still_frames(shot, width, height):
    count = shot["f1"] - shot["f0"]
    with Image.open(shot["file"]) as im:
        picture = im.convert("RGB")
    cover = max(width / picture.width, height / picture.height)
    w, h, cx, cy = width / cover, height / cover, picture.width / 2, picture.height / 2
    for k in range(count):
        zoom = 1.0 + shot["push"] / 100.0 * (k / (count - 1) if count > 1 else 0.0)
        box = (cx - w / zoom / 2, cy - h / zoom / 2, cx + w / zoom / 2, cy + h / zoom / 2)
        yield np.array(picture.resize((width, height), Image.LANCZOS, box=box))


# ---------------------------------------------------------------- sound

def mix(p):
    """Voice, sound effects and the ducked music bed -> float array (samples, 2), exactly the film's length."""
    n = round(p["frames"] / p["fps"] * RATE)
    out, speech = np.zeros((n, 2), dtype=np.float32), np.zeros(n, dtype=np.float32)
    for s in p["sounds"]:
        i = int(s["at"] * RATE)
        part = s["pcm"][:max(0, n - i)]
        out[i:i + len(part)] += part * db(s["gain"])
        if s["kind"] == "voice":
            speech[i:i + len(part)] = 1.0
    m = p["music"]
    if m:
        bed = m["pcm"]
        if m["loop"] and len(bed) < n:
            bed = np.tile(bed, (math.ceil(n / len(bed)), 1))
        bed = bed[:n]
        win = RATE // 4                                   # the dip under a voice eases in and out over 0.25 s
        padded = np.concatenate([np.zeros(win // 2 + 1), speech, np.zeros(win - win // 2)])
        total = np.cumsum(padded)
        level = db(m["gain"] + m["duck"] * (total[win:] - total[:-win])[:n] / win)
        ramp = int(0.8 * RATE)
        for start, end in m["silence"]:
            i, j = int(start * RATE), min(n, int(end * RATE))
            level[i:j] = 0.0
            level[j:j + ramp] *= np.linspace(0.0, 1.0, ramp)[:len(level[j:j + ramp])]
        level[-ramp:] *= np.linspace(1.0, 0.0, len(level[-ramp:]))
        out[:len(bed)] += bed * level[:len(bed), None].astype(np.float32)
    peak = float(np.abs(out).max()) if n else 0.0
    if peak > 0.98:
        out *= 0.98 / peak
        print(f"the mix would clip (peak {20 * math.log10(peak):+.1f} dB): the whole mix was lowered by "
              f"{20 * math.log10(peak / 0.98):.1f} dB")
    return out


# ---------------------------------------------------------------- render

def render(cue_path, out_path, p):
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    width, height, fps = p["width"], p["height"], p["fps"]
    with tempfile.TemporaryDirectory() as tmp:
        wav = Path(tmp) / "mix.wav"
        with wave.open(str(wav), "wb") as f:
            f.setnchannels(2)
            f.setsampwidth(2)
            f.setframerate(RATE)
            f.writeframes((np.clip(mix(p), -1.0, 1.0) * 32767.0).astype("<i2").tobytes())
        written = 0
        with open(Path(tmp) / "encode.log", "w+", encoding="utf-8", errors="replace") as log:
            enc = subprocess.Popen(
                [FF, "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{width}x{height}", "-r",
                 f"{fps:g}", "-i", "-", "-f", "wav", "-i", str(wav), "-map", "0:v", "-map", "1:a", "-c:v", "libx264",
                 "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", "-r", f"{fps:g}", "-c:a", "aac", "-b:a", "192k",
                 "-ar", str(RATE), "-ac", "2", "-map_metadata", "-1", "-movflags", "+faststart", str(out_path)],
                stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=log)
            try:
                for shot in p["shots"]:
                    frames = (clip_frames(shot, width, height, fps) if shot["kind"] == "clip"
                              else still_frames(shot, width, height))
                    for frame in frames:
                        enc.stdin.write(composite(frame, p["layers"], written, p["fade"]).tobytes())
                        written += 1
                enc.stdin.close()
                failed = enc.wait() != 0
            except BaseException as err:
                enc.kill()
                enc.wait()
                out_path.unlink(missing_ok=True)
                if isinstance(err, OSError):
                    log.seek(0)
                    raise Refuse("ffmpeg stopped while encoding: " + log.read()[-400:]) from None
                raise
            log.seek(0)
            if failed or written != p["frames"]:
                out_path.unlink(missing_ok=True)
                raise Refuse(f"encoding failed after {written} of {p['frames']} frames: " + log.read()[-400:])
    record = {"date": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"), "tool": "assemble",
              "what": f"cut assembled from the cue sheet: {len(p['shots'])} shots, {len(p['layers'])} drawn "
                      f"elements, {len(p['sounds'])} sounds, music {'yes' if p['music'] else 'no'}",
              "cues": Path(cue_path).name, "cues_sha256": sha256(cue_path), "outputs": [out_path.name],
              "sha256": sha256(out_path), "frames": written, "duration": round(written / fps, 3),
              "size": f"{width}x{height}", "fps": fps}
    with open("assets_log.jsonl", "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
    print(f"wrote {out_path.name}: {written} frames, {written / fps:.3f} s")


def main() -> int:
    args = sys.argv[1:]
    if not ((len(args) == 2 and args[0] == "check") or (len(args) == 3 and args[0] == "render")):
        print(__doc__)
        return 2
    try:
        try:
            cue = json.loads(Path(args[1]).read_text(encoding="utf-8"))
        except (OSError, ValueError) as err:
            raise Refuse(f"cannot read the cue sheet {Path(args[1]).name}: {err}") from None
        try:
            p = plan(cue)
        except (AttributeError, KeyError, TypeError) as err:
            raise Refuse(f"the cue sheet is not in the documented format ({type(err).__name__}: {err})") from None
        show(p)
        if args[0] == "render":
            render(args[1], args[2], p)
    except Refuse as err:
        print("REFUSED:")
        for line in str(err).splitlines():
            print("  " + line)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
