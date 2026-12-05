r"""Prove the leak scanner fires before trusting it: plant canaries, check each is caught, check clean text is clean.

    <kit python> scripts/leakscan_selftest.py        # prints PASS or FAIL; exit 0 only on PASS

Canaries are built from character codes at run time, so this file holds no literal leak and does not trip the
scanner itself. It uses a temporary denylist, so it runs before you have written your own.
"""
from __future__ import annotations

import io
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import leakscan  # noqa: E402


def c(*codes: int) -> str:
    return "".join(map(chr, codes))


def s(*parts: str) -> str:
    return "".join(parts)


# name -> (planted text, kind the scanner must report)
DENY = s(c(81, 117, 105, 110, 99, 101), "Labs")        # a made-up private org name
CANARIES = {
    "drive path": (s("log at ", c(68, 58, 92), "work", c(92), "run.txt"), "drive-letter path"),
    "home dir": (s("cache in /", c(104, 111, 109, 101), "/alice/x"), "home-dir path"),
    "email": (s("mail ", "someone", c(64), "example.org"), "email address"),
    "hf token": (s("token ", c(104, 102, 95), "A" * 34), "Hugging Face token"),
    "github token": (s(c(103, 104, 112, 95), "B" * 36), "GitHub token"),
    "private key": (s("-----BEGIN RSA ", c(80, 82, 73, 86, 65, 84, 69), " KEY-----"), "private key"),
    "private ip": (s("host 192", c(46), "168.1.20 up"), "private IP address"),
    "session link": (s(c(99, 108, 97, 117, 100, 101), ".ai/code/session_", "abcdefgh1234"), "Claude session link"),
    "denylist": (s("made for ", DENY, " internally"), "internal name"),
    # a made-up UUID under the account-id key, as Claude Code writes it into every session file
    "account id": (s("{", c(34), "account", "Uuid", c(34), ":", c(34), "1234", "5678-90ab-cdef-1234-567890abcdef", c(34), "}"),
                   "account id field"),
}
CLEAN = "accuracy 0.874 on 1,200 examples; torch==2.5.1; nvidia-curand-cu12==10.3.9.90; see run.py and results/"


def main() -> int:
    fails: list[str] = []
    with tempfile.TemporaryDirectory(prefix="leakselftest_") as tmp:
        tmp = Path(tmp)
        deny = tmp / "deny.txt"
        deny.write_text(DENY + "\n", encoding="utf-8")
        leakscan.DENYLIST = deny  # a temporary list, so the test never depends on yours

        for name, (text, kind) in CANARIES.items():
            sc = leakscan.Scan([])
            sc.text(text, name)
            if not any(k == kind for k, _, _ in sc.leaks):
                fails.append(f"{name}: not caught (expected [{kind}])")

        sc = leakscan.Scan([])
        sc.text(CLEAN, "clean")
        if sc.leaks:
            fails.append(f"clean text flagged: {sc.leaks}")

        # inside archives: a zip member and a tar.gz member
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("inner/notes.txt", CANARIES["email"][0])
        (tmp / "bundle.zip").write_bytes(buf.getvalue())
        tbuf = io.BytesIO()
        with tarfile.open(fileobj=tbuf, mode="w:gz") as t:
            data = CANARIES["drive path"][0].encode()
            info = tarfile.TarInfo("logs/run.log")
            info.size = len(data)
            t.addfile(info, io.BytesIO(data))
        (tmp / "logs.tar.gz").write_bytes(tbuf.getvalue())
        sc = leakscan.Scan([])
        sc.path(tmp / "bundle.zip")
        sc.path(tmp / "logs.tar.gz")
        kinds = {k for k, _, _ in sc.leaks}
        for need in ("email address", "drive-letter path"):
            if need not in kinds:
                fails.append(f"archive member: [{need}] not caught")

        # a shipped denylist file is flagged by its name
        sc = leakscan.Scan([])
        sc.name(f"bundle/{leakscan.DENYLIST.name}")
        if not any(k == "scanner denylist shipped" for k, _, _ in sc.leaks):
            fails.append("a shipped denylist file was not flagged")

        # a denylist saved with a UTF-8 BOM or as UTF-16 (common Windows defaults) must still catch its first term
        for label, raw in (("utf-8 BOM", b"\xef\xbb\xbf" + DENY.encode() + b"\n"),
                           ("utf-16", (DENY + "\n").encode("utf-16"))):
            enc = tmp / f"deny_{label.replace(' ', '_')}.txt"
            enc.write_bytes(raw)
            leakscan.DENYLIST = enc
            sc = leakscan.Scan([])
            sc.text(CANARIES["denylist"][0], label)
            if not any(k == "internal name" for k, _, _ in sc.leaks):
                fails.append(f"denylist saved as {label}: its first term was not caught")

        # an allowed public handle exempts itself, but never an e-mail address or path that merely contains it
        handle = s("pub", c(108, 105, 99), "-handle")
        leakscan.DENYLIST = deny
        sc = leakscan.Scan([handle])
        sc.text(s("see huggingface.co/", handle, " for the Space"), "allowed handle")
        if sc.leaks:
            fails.append(f"an allow-listed handle on its own was flagged: {sc.leaks}")
        sc = leakscan.Scan([handle])
        sc.text(s("contact ", handle, c(64), "mail.example"), "handle e-mail")
        if not any(k == "email address" for k, _, _ in sc.leaks):
            fails.append("an e-mail address containing an allow-listed handle was not caught")
        sc = leakscan.Scan([handle])
        sc.text(s("log at ", c(68, 58, 92), handle, c(92), "run.txt"), "handle path")
        if not any(k == "drive-letter path" for k, _, _ in sc.leaks):
            fails.append("a path containing an allow-listed handle was not caught")

        # fail closed: no denylist -> NotGated
        leakscan.DENYLIST = tmp / "missing.txt"
        try:
            leakscan.Scan([])
            fails.append("a missing denylist did not refuse to scan")
        except leakscan.NotGated:
            pass

    for f in fails:
        print("  FAIL", f)
    print(f"\nleakscan self-test: {'PASS' if not fails else 'FAIL'} ({len(CANARIES)} canaries, archives, clean "
          "text, shipped-denylist check, BOM and UTF-16 denylists, allow-list scope, fail-closed check)")
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
