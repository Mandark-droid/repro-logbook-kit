"""Music bed for the sample film, made by code: a marimba-like tune over a plucked bass. No source recording.

    python bed.py        writes out/bed.wav (48 kHz mono) and appends one line to assets_log.jsonl
"""
import datetime
import hashlib
import json
import wave

import numpy as np

RATE = 48000
BPM = 112
BEAT = 60 / BPM
NOTE = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


def freq(name):
    """'E4' -> Hz."""
    return 440.0 * 2 ** ((NOTE[name[0]] + 12 * (int(name[1]) - 4) - 9) / 12)


def marimba(f, seconds):
    t = np.arange(int(RATE * seconds)) / RATE
    tone = np.sin(2 * np.pi * f * t) * np.exp(-6 * t) + 0.3 * np.sin(2 * np.pi * 4 * f * t) * np.exp(-14 * t)
    return tone * np.minimum(1, t / 0.004)


def pluck(f, seconds):
    t = np.arange(int(RATE * seconds)) / RATE
    tone = np.sin(2 * np.pi * f * t) + 0.4 * np.sin(2 * np.pi * 2 * f * t) + 0.15 * np.sin(2 * np.pi * 3 * f * t)
    return tone * np.exp(-5 * t) * np.minimum(1, t / 0.006)


# one entry per half beat; "-" is a rest. Four bars, played three times with the last bar changed at the end.
TUNE = ("E4 G4 C5 G4 E4 G4 C5 -  "
        "F4 A4 C5 A4 F4 A4 C5 -  "
        "G4 B4 D5 B4 G4 B4 D5 E5 "
        "C5 -  G4 -  E4 G4 C5 -  ").split()
LAST = "C5 -  G4 -  C5 -  -  -  ".split()
BASS = ["C3", "C3", "F2", "F2", "G2", "G2", "C3", "G2"]   # one entry per two beats


def main():
    bars = 12
    total = int(RATE * (bars * 4 * BEAT + 2.0))
    mix = np.zeros(total)

    def put(sound, at, gain):
        start = int(RATE * at)
        mix[start:start + len(sound)] += gain * sound[: total - start]

    for rep in range(bars // 4):
        tune = TUNE[:24] + LAST if rep == bars // 4 - 1 else TUNE
        for i, name in enumerate(tune):
            if name != "-":
                put(marimba(freq(name), 0.9), (rep * 32 + i) * BEAT / 2, 0.5 if i % 2 else 0.7)
        for i, name in enumerate(BASS):
            put(pluck(freq(name), 1.0), (rep * 16 + i * 2) * BEAT, 0.6)
    mix = mix / np.abs(mix).max() * 0.7
    pcm = (mix * 32767).astype("<i2").tobytes()
    with wave.open("out/bed.wav", "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm)
    record = {"date": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"), "tool": "code",
              "what": "music bed: marimba-like tune over a plucked bass, sine tones with decay envelopes, no source "
                      "recording", "command": "python bed.py", "outputs": ["bed.wav"],
              "sha256": hashlib.sha256(pcm).hexdigest(), "seconds": round(total / RATE, 2), "bpm": BPM}
    with open("assets_log.jsonl", "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(record) + "\n")
    print("wrote out/bed.wav", record["seconds"], "s")


if __name__ == "__main__":
    main()
