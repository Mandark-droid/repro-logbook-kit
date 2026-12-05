r"""Leak gate for everything that is about to be published: nothing personal, private or machine-specific goes public.

Usage:
    python scripts/leakscan.py <path> [<path> ...]      # files, folders, zips, tarballs, .jsonl/.parquet traces
    python scripts/leakscan.py --list-patterns          # show what is checked (does not print denylist terms)

Exit codes (anything non-zero blocks the upload):
    0  CLEAN       every file was read and nothing matched
    1  LEAKS       at least one match (printed, with secrets masked)
    2  NOT GATED   zero files were scanned (wrong path?): never reported as CLEAN
    3  INCOMPLETE  no matches in what was read, but some shipped file could not be read (listed)

Design:
  * fail closed: a scan that read nothing, or skipped a shipped file, never prints CLEAN;
  * looks inside archives (zip, nested zip, tar, tar.gz, gz), because paths and names hide inside archives too;
  * scans file NAMES (relative to the scanned root) as well as contents;
  * stdout degrades unprintable characters instead of crashing (a crashing gate gets ignored);
  * no literal leak in this file: local identifiers (login, home folder, host, account e-mail and names) are read
    from the machine at run time, and your private names from scripts/leakscan_denylist.txt, which you write yourself
    (one term per line: projects, organisations, customers, machines). The denylist is git-ignored and must never be
    inside a bundle; the scanner flags the file by name if it finds it. If you truly have no private names, write the
    single line NONE: an empty or missing denylist refuses to scan, so a forgotten list cannot pass silently.
  * public names that are fine to publish (your public Hub account, for example) go in scripts/leakscan_allow.txt,
    one per line, with a reason in a # comment.

Self-test: python scripts/leakscan_selftest.py  (plants canaries, asserts every pattern fires, asserts clean is clean).
"""
from __future__ import annotations

import argparse
import getpass
import gzip
import io
import json
import os
import re
import socket
import sys
import tarfile
import zipfile
import zlib
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(errors="replace")

HERE = Path(__file__).resolve().parent
DENYLIST = HERE / "leakscan_denylist.txt"
ALLOWLIST = HERE / "leakscan_allow.txt"
# images, audio and video: scanned as metadata plus readable runs (Scanner.media_strings), not as raw bytes
MEDIA_EXT = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".avif", ".mp4", ".webm", ".mov", ".m4v", ".wav", ".mp3",
             ".m4a", ".ogg", ".flac")
MEDIA_MIN_RUN = 12  # shortest readable run reported from media; real paths, e-mails and XMP are longer
MAX_BYTES = 200 * 1024 * 1024  # a larger file is reported as unscanned, not silently passed
GENERIC_ACCOUNTS = {"admin", "administrator", "user", "root", "owner", "guest", "default", "public", "runner"}
# a dotted quad right after a version operator, a version key or a wheel's name- separator is a package version
# (nvidia-curand-cu12==10.3.9.90, version = "10.3.9.90", nvidia_curand_cu12-10.3.9.90-py3-none-...whl)
VERSION_CONTEXT = re.compile(r"""(?:[=<>~!]=|\bversions?\s*[:=]?\s*["']?|\bv|[A-Za-z0-9]_[A-Za-z0-9]+-)\s*$""", re.I)

# --- static patterns: (regex, kind, mask_secret) ---------------------------------------------------------------
STATIC = [
    # paths and accounts
    (r"(?<![A-Za-z])[A-Za-z]:[\\/][^\s\"'<>|]{2,}", "drive-letter path", False),
    (r"[\\/]Users[\\/][^\s\"'<>|\\/]+", "home-dir path", False),
    (r"/home/[a-z_][a-z0-9_-]*", "home-dir path", False),
    # a UNC share (two backslashes, server, share) at a boundary; not the tail of a JSON-escaped path in a trace
    (r"(?i)(?<![\w.~\\])\\\\[a-z0-9_.-]+\\[a-z0-9_$.-]+", "UNC path", False),
    # contact data
    (r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", "email address", False),
    # account-linked session links injected into Claude Code traces
    (r"claude\.ai/code/session_[A-Za-z0-9_-]{8,}", "Claude session link", False),
    # private / link-local IPv4 (public version strings like 12.8.4.1 are not flagged)
    (r"(?<![\d.])(?:10\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])|192\.168|169\.254)\.\d{1,3}\.\d{1,3}(?![\d.])",
     "private IP address", False),
    # credentials
    (r"\bhf_[A-Za-z0-9]{30,}\b", "Hugging Face token", True),
    (r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}\b|\bgithub_pat_[A-Za-z0-9_]{40,}\b", "GitHub token", True),
    (r"\bsk-ant-[A-Za-z0-9_-]{20,}", "Anthropic key", True),
    (r"\bsk-(?:proj-)?[A-Za-z0-9_-]{20,}", "OpenAI-style key", True),
    (r"\bAKIA[0-9A-Z]{16}\b", "AWS access key", True),
    (r"\bAIza[0-9A-Za-z_-]{35}\b", "Google API key", True),
    (r"\bxox[abprs]-[A-Za-z0-9-]{10,}", "Slack token", True),
    (r"-----BEGIN [A-Z ]*PRIVATE KEY-----", "private key", False),
    (r"(?i)\b(?:api[_-]?key|secret|access[_-]?token|auth[_-]?token|password|passwd)\b\s*[:=]\s*['\"]?[A-Za-z0-9/+_.-]{12,}",
     "credential assignment", True),
]


def _load_terms(path: Path) -> list[str]:
    if not path.is_file():
        return []
    data = path.read_bytes()
    # Windows tools often write a BOM (PowerShell 5.1 Out-File/Set-Content) or UTF-16 (`echo x > file` there). A BOM
    # glued to the first term would make that term never match while the scan still says CLEAN, so decode by BOM.
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        text = data.decode("utf-16")
    else:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError as e:
            raise NotGated(f"{path.name} is not UTF-8 or UTF-16 text ({e}); save it as plain UTF-8") from e
    out = []
    for raw in text.splitlines():
        t = raw.replace("﻿", "").split("#", 1)[0].strip()
        if t:
            out.append(t)
    return out


def _public_accounts() -> set[str]:
    """Allow-listed names (scripts/leakscan_allow.txt) are public on purpose, e.g. the Hub account that hosts the
    Spaces, so they are not treated as private account identity."""
    return {t.lower() for t in _load_terms(ALLOWLIST)}


def _phrase_covers(line: str, start: int, end: int, allow: list[str]) -> bool:
    """True when an allow entry LONGER than the match occurs in the line and spans [start, end)."""
    low = line.lower()
    span = end - start
    for a in allow:
        if len(a) <= span:
            continue
        for m in re.finditer(re.escape(a), low):
            if m.start() <= start and m.end() >= end:
                return True
    return False


def _account_identifiers() -> set[str]:
    """E-mail local parts and personal names of the logged-in Claude account and the git identity."""
    import json  # noqa: PLC0415
    import subprocess  # noqa: PLC0415
    raw: list[str] = []
    try:
        acct = json.loads((Path.home() / ".claude.json").read_text(encoding="utf-8")).get("oauthAccount") or {}
        raw += [acct.get("emailAddress", "").split("@")[0], acct.get("displayName", ""), acct.get("fullName", "")]
    except Exception:
        pass
    for key in ("user.email", "user.name"):
        try:
            v = subprocess.run(["git", "config", "--global", key], capture_output=True, text=True, timeout=10).stdout
            raw.append(v.strip().split("@")[0])
        except Exception:
            pass
    # also the letters-only stem of an e-mail local part (name42 -> name): a trace can contain the bare stem
    raw += [re.sub(r"[\d._-]+$", "", r) for r in list(raw) if r and " " not in r]
    out = set()
    for r in raw:
        r = r.strip()
        if len(r) >= 4 and r.lower() not in _public_accounts() and r.lower() not in GENERIC_ACCOUNTS:
            out.add(r)
    return out


def _account_uuids() -> dict[str, str]:
    """The logged-in Claude account's account and organization UUIDs -> their placeholders (read at run time)."""
    import json  # noqa: PLC0415
    try:
        acct = json.loads((Path.home() / ".claude.json").read_text(encoding="utf-8")).get("oauthAccount") or {}
    except Exception:
        return {}
    out = {}
    for key, ph in (("accountUuid", "<account-id>"), ("organizationUuid", "<org-id>")):
        v = str(acct.get(key) or "")
        if len(v) >= 32:
            out[v] = ph
    return out


def build_patterns() -> list[tuple[re.Pattern, str, bool]]:
    pats = [(re.compile(rx), kind, mask) for rx, kind, mask in STATIC]
    # local identifiers, read from this machine at run time (never written into this file). The login name and the
    # home-folder name can differ on Windows (a generic login with a personal home folder), so check every source.
    # Generic account names would flag ordinary prose; paths containing them are still caught by the path patterns.
    users = {getpass.getuser(), Path.home().name, os.environ.get("USERNAME", ""), os.environ.get("USER", "")}
    for user in sorted(u for u in users if u and len(u) >= 3 and u.lower() not in GENERIC_ACCOUNTS):
        pats.append((re.compile(r"(?i)(?<![A-Za-z0-9])" + re.escape(user) + r"(?![A-Za-z0-9])"), "local username", False))
    host = socket.gethostname()
    if host and len(host) >= 3 and host.lower() not in {"localhost"}:
        pats.append((re.compile(r"(?i)(?<![A-Za-z0-9-])" + re.escape(host) + r"(?![A-Za-z0-9-])"), "local hostname", False))
    # account identity, read at run time from Claude Code's local config and git (never written into this repo):
    # the e-mail local part and the person's names. A trace can contain the bare local part, which the
    # full-address pattern cannot see. Allow-listed public names are exempt.
    for ident in sorted(_account_identifiers()):
        # a multi-word name needs a separator, so an allow-listed handle that writes the same name without separators
        # stays allowed
        pats.append((re.compile(r"(?i)(?<![A-Za-z0-9])" + re.escape(ident).replace(r"\ ", r"[\s_.-]+")
                                + r"(?![A-Za-z0-9])"), "account identity", False))
    # the Claude account and organization ids (UUIDs): Claude Code writes them into every session file
    # ("session-owner" records, the "credential_org" attachment). The known values and any UUID under those keys fire.
    for u in sorted(_account_uuids()):
        pats.append((re.compile(re.escape(u), re.I), "account id", False))
    pats.append((re.compile(r'\\*"(?:accountUuid|organizationUuid|account_uuid|organization_uuid)\\*"\s*:\s*\\*"'
                            r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-"), "account id field", False))
    # private project, repo, file and customer names (your denylist; NONE means deliberately empty)
    for term in [t for t in _load_terms(DENYLIST) if t != "NONE"]:
        # a word start on the left (so a term inside a longer, unrelated word does not fire);
        # the right stays open so connector names such as <Term>-MCP-Server or <Term>Server are still caught
        pats.append((re.compile(r"(?i)(?<![A-Za-z0-9])" + re.escape(term).replace(r"\ ", r"[\s_-]?")),
                     "internal name", False))
    return pats


def mask(s: str) -> str:
    return s[:6] + "***" if len(s) > 6 else "***"


class NotGated(RuntimeError):
    """The scanner cannot do its job (e.g. the denylist is missing). Callers must fail, never report clean."""


class Scan:
    def __init__(self, allow: list[str]):
        # fail closed for EVERY caller (make_bundle, scrub_trace, verify_live_space, new_workspace), not only main():
        # without the denylist, private names would silently pass
        if not DENYLIST.is_file() or not _load_terms(DENYLIST):
            raise NotGated(f"denylist scripts/{DENYLIST.name} is missing or empty, so private names would not be "
                           "checked. Write your private names into it, one per line (or the single line NONE)")
        self.pats = build_patterns()
        self.allow = [a.lower() for a in allow]
        self.leaks: list[tuple[str, str, str]] = []
        self.unscanned: list[str] = []
        self.files = 0

    # -- matching ------------------------------------------------------------------------------------------------
    def text(self, txt: str, where: str) -> None:
        for lineno, line in enumerate(txt.splitlines(), 1):
            for rx, kind, secret in self.pats:
                for m in rx.finditer(line):
                    frag = m.group(0)
                    if kind == "private IP address" and VERSION_CONTEXT.search(line[max(0, m.start() - 24):m.start()]):
                        continue
                    # "\n@hydra.main" in a JSON trace: the "n" belongs to the escaped newline, so this is a Python
                    # decorator at the start of a line, not an address (an address needs a local part of its own)
                    if kind == "email address" and m.start() > 0 and line[m.start() - 1] == "\\" \
                            and frag[:1] in "nrtbfu" and frag[1:2] == "@":
                        continue
                    # An allow entry exempts a match only when it covers the WHOLE match: the entry equals it, or a
                    # longer allow phrase spans it in the line (public text that happens to contain a short term,
                    # e.g. a public title or proper noun). An entry that is only PART of a match never exempts it:
                    # an allowed public handle must not let an e-mail address or a path that contains it through.
                    if self.allow and not secret and (frag.lower() in self.allow
                                                      or _phrase_covers(line, m.start(), m.end(), self.allow)):
                        continue
                    self.leaks.append((kind, f"{where}:{lineno}", mask(frag) if secret else frag[:120]))

    def name(self, rel: str) -> None:
        if Path(rel).name == DENYLIST.name:
            self.leaks.append(("scanner denylist shipped", rel, rel))
        self.text(rel, f"{rel} [file name]")

    # -- decoding ------------------------------------------------------------------------------------------------
    @staticmethod
    def decode(data: bytes) -> str:
        if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
            return data.decode("utf-16", "replace")
        # raw bytes as text: catches strings inside binaries (pickles, EXIF, npy) too
        return data.decode("utf-8", "replace")

    def blob(self, data: bytes, where: str, depth: int = 0) -> None:
        self.files += 1
        low = where.lower()
        is_zip = low.endswith((".zip", ".whl", ".jar")) or data[:4] == b"PK\x03\x04"
        is_tar = low.endswith((".tar", ".tar.gz", ".tgz", ".tar.bz2", ".tar.xz"))
        if depth >= 5 and (is_zip or is_tar or data[:2] == b"\x1f\x8b"):
            self.unscanned.append(f"{where} (archive nested more than 5 deep; not opened)")
            return
        try:
            if is_zip:
                with zipfile.ZipFile(io.BytesIO(data)) as zf:
                    if zf.comment:
                        self.text(zf.comment.decode("utf-8", "replace"), f"{where} [zip comment]")
                    for info in zf.infolist():
                        n = info.filename
                        self.name(f"{where}::{n}")  # directory entries too: their names ship
                        if info.comment:
                            self.text(info.comment.decode("utf-8", "replace"), f"{where}::{n} [member comment]")
                        if info.extra:
                            self.text(info.extra.decode("utf-8", "replace"), f"{where}::{n} [extra field]")
                        if not n.endswith("/"):
                            self.blob(zf.read(n), f"{where}::{n}", depth + 1)
                return
            if is_tar:
                with tarfile.open(fileobj=io.BytesIO(data)) as tf:
                    for mem in tf.getmembers():
                        self.name(f"{where}::{mem.name}")  # every member's name, directories included
                        if mem.issym() or mem.islnk():
                            self.text(mem.linkname, f"{where}::{mem.name} [link target]")
                            continue
                        if mem.isdir():
                            continue
                        if not mem.isfile():
                            self.unscanned.append(f"{where}::{mem.name} (special tar member, type {mem.type!r})")
                            continue
                        f = tf.extractfile(mem)
                        if f is None:
                            self.unscanned.append(f"{where}::{mem.name} (unreadable tar member)")
                            continue
                        self.blob(f.read(), f"{where}::{mem.name}", depth + 1)
                return
            if depth < 5 and (low.endswith(".gz") or data[:2] == b"\x1f\x8b"):
                self.blob(gzip.decompress(data), where[:-3] if low.endswith(".gz") else where + "[gunzip]", depth + 1)
                return
            if low.endswith(".parquet"):
                self.parquet(data, where)
                return
            if low.endswith(MEDIA_EXT):
                # compressed pixels and audio are noise in which random bytes can match short patterns; text hides
                # in metadata, so scan the metadata decoded plus every readable run
                self.text(self.media_strings(data, low), f"{where} [media metadata and strings]")
                return
            if low.endswith((".7z", ".rar", ".zst", ".xz", ".bz2", ".safetensors", ".bin", ".pt", ".pth", ".onnx")):
                # compressed or tensor formats whose strings are not visible as text
                self.unscanned.append(f"{where} (opaque format; not readable as text)")
                return
        except Exception as exc:  # a corrupt archive is a shipped surface we did not read
            self.unscanned.append(f"{where} (could not open: {type(exc).__name__}: {exc})")
            return
        self.text(self.decode(data), where)

    @staticmethod
    def media_strings(data: bytes, low: str) -> str:
        """Text a media file can carry: PNG text chunks (zTXt/iTXt decompressed), then every run of at least
        MEDIA_MIN_RUN readable characters, as ASCII/UTF-8 and as UTF-16LE (EXIF XP tags). EXIF, XMP, JPEG comments,
        WebP and MP4 metadata are stored uncompressed, so the runs cover them."""
        out: list[str] = []
        if data[:8] == b"\x89PNG\r\n\x1a\n":
            i = 8
            while i + 8 <= len(data):
                n = int.from_bytes(data[i:i + 4], "big")
                kind, body = data[i + 4:i + 8], data[i + 8:i + 8 + n]
                i += 12 + n
                try:
                    if kind == b"tEXt":
                        out.append(body.decode("latin-1"))
                    elif kind == b"zTXt":
                        key, _, rest = body.partition(b"\x00")
                        out.append(key.decode("latin-1") + " " + zlib.decompress(rest[1:]).decode("latin-1"))
                    elif kind == b"iTXt":
                        key, _, rest = body.partition(b"\x00")
                        flag, rest = rest[0], rest[2:]
                        lang, _, rest = rest.partition(b"\x00")
                        tkey, _, txt = rest.partition(b"\x00")
                        txt = zlib.decompress(txt) if flag else txt
                        out.append(" ".join(x.decode("utf-8", "replace") for x in (key, lang, tkey, txt)))
                except Exception:
                    out.append(f"(unreadable {kind!r} chunk)")
        # audio and video: drop the sample data (WAV "data" chunk, FLAC audio frames, MP4 "mdat" box), whose raw
        # bytes can match short patterns by chance; every other chunk,
        # block or box (tags, comments, XMP, udta) is kept and read
        data = Scan._without_sample_data(data)
        run = MEDIA_MIN_RUN
        out += [m.decode("ascii") for m in re.findall(rb"[\x20-\x7e\t]{%d,}" % run, data)]
        out += [m.decode("utf-16-le") for m in re.findall(rb"(?:[\x20-\x7e]\x00){%d,}" % run, data)]
        # non-ASCII UTF-8 runs need twice the length: random bytes often form valid two-byte characters
        out += [m.decode("utf-8", "replace") for m in re.findall(rb"(?:[\x20-\x7e]|[\xc2-\xf4][\x80-\xbf]{1,3}){%d,}" % (2 * run), data)
                if re.search(rb"[\x80-\xff]", m)]
        return "\n".join(out)

    @staticmethod
    def _without_sample_data(data: bytes) -> bytes:
        """The file minus its sample data, for WAV (RIFF/RF64), FLAC and MP4/MOV; other files are returned whole.
        A container that does not parse cleanly is returned whole too (fail towards reading more, not less)."""
        try:
            if data[:8] == b"\x89PNG\r\n\x1a\n":
                keep, i = [data[:8]], 8
                while i + 8 <= len(data):
                    n, typ = int.from_bytes(data[i:i + 4], "big"), data[i + 4:i + 8]
                    end = i + 12 + n
                    keep.append(data[i:i + 8] if typ == b"IDAT" else data[i:end])
                    i = end
                return b"".join(keep)
            if data[:2] == b"\xff\xd8":
                # metadata segments come before the first start-of-scan (FFDA); keep them and anything after the
                # last end-of-image marker (appended data), drop the entropy-coded pixels in between
                sos, eoi = data.find(b"\xff\xda"), data.rfind(b"\xff\xd9")
                if sos > 0 and eoi > sos:
                    return data[:sos] + data[eoi:]
                return data
            if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
                keep, i = [data[:12]], 12
                while i + 8 <= len(data):
                    cid, n = data[i:i + 4], int.from_bytes(data[i + 4:i + 8], "little")
                    end = i + 8 + n + (n & 1)
                    pixels = cid in (b"VP8 ", b"VP8L", b"ALPH", b"ANMF")
                    keep.append(data[i:i + 8] if pixels else data[i:end])
                    i = end
                return b"".join(keep)
            if data[:4] in (b"RIFF", b"RF64") and data[8:12] == b"WAVE":
                keep, i = [data[:12]], 12
                while i + 8 <= len(data):
                    cid, n = data[i:i + 4], int.from_bytes(data[i + 4:i + 8], "little")
                    end = len(data) if n == 0xFFFFFFFF else i + 8 + n + (n & 1)
                    keep.append(data[i:i + 8] if cid == b"data" else data[i:end])
                    i = end
                return b"".join(keep)
            if data[:4] == b"fLaC":
                i = 4
                while i + 4 <= len(data):
                    last, n = data[i] & 0x80, int.from_bytes(data[i + 1:i + 4], "big")
                    i += 4 + n
                    if last:
                        return data[:i]  # every metadata block; the audio frames follow
                return data
            if data[4:8] in (b"ftyp", b"moov", b"mdat", b"free", b"wide", b"skip"):
                keep, i = [], 0
                while i + 8 <= len(data):
                    n, typ, hdr = int.from_bytes(data[i:i + 4], "big"), data[i + 4:i + 8], 8
                    if n == 1:
                        n, hdr = int.from_bytes(data[i + 8:i + 16], "big"), 16
                    elif n == 0:
                        n = len(data) - i
                    if n < hdr:
                        return data
                    keep.append(data[i:i + hdr] if typ == b"mdat" else data[i:i + n])
                    i += n
                return b"".join(keep)
        except (IndexError, ValueError):
            return data
        return data

    def parquet(self, data: bytes, where: str) -> None:
        try:
            import pyarrow.parquet as pq
        except Exception:
            self.unscanned.append(f"{where} (parquet, pyarrow not installed: run with the kit's python)")
            return
        table = pq.read_table(io.BytesIO(data))
        meta = table.schema.metadata or {}
        self.text("\n".join(k.decode("utf-8", "replace") + "=" + v.decode("utf-8", "replace")
                            for k, v in meta.items()), f"{where} [metadata]")
        for i, row in enumerate(table.to_pylist(), 1):
            self.text(json.dumps(row, ensure_ascii=False, default=str), f"{where} [row {i}]")

    # -- walking -------------------------------------------------------------------------------------------------
    def path(self, p: Path) -> None:
        if p.is_file():
            self.one(p, p.name)
            return
        if not p.is_dir():
            self.unscanned.append(f"{p.name} (does not exist)")
            return
        for f in sorted(p.rglob("*")):  # hidden files and folders included: they ship too
            if f.is_file():
                self.one(f, f"{p.name}/{f.relative_to(p).as_posix()}")

    def one(self, f: Path, rel: str) -> None:
        self.name(rel)
        size = f.stat().st_size
        if size > MAX_BYTES:
            self.files += 1
            self.unscanned.append(f"{rel} ({size / 1e6:.0f} MB, over the {MAX_BYTES // 2**20} MB limit; should it ship?)")
            return
        self.blob(f.read_bytes(), rel)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("paths", nargs="*", type=Path)
    ap.add_argument("--list-patterns", action="store_true")
    a = ap.parse_args()

    if a.list_patterns:
        for _, kind, _ in STATIC:
            print("static   ", kind)
        print("runtime   local username, local hostname (read from this machine)")
        print(f"denylist  {len(_load_terms(DENYLIST))} private term(s) from {DENYLIST.name}"
              + ("" if DENYLIST.is_file() else "  (FILE MISSING)"))
        print(f"allowlist {len(_load_terms(ALLOWLIST))} exempt substring(s) from {ALLOWLIST.name}")
        return 0
    if not a.paths:
        ap.error("give at least one file or folder to scan")
    try:
        s = Scan(_load_terms(ALLOWLIST))
    except NotGated as e:
        print(f"NOT GATED: {e}.")
        return 2
    for p in a.paths:
        s.path(p)

    if s.files == 0:
        print("NOT GATED: scanned 0 files under " + ", ".join(p.as_posix() for p in a.paths)
              + ". Wrong path? Refusing to report CLEAN.")
        return 2
    print(f"scanned {s.files} file(s) incl. archive members")
    if s.leaks:
        print(f"\n{len(s.leaks)} LEAK(S):")
        for kind, where, frag in s.leaks[:200]:
            print(f"  [{kind}] {where}: {frag}")
        if len(s.leaks) > 200:
            print(f"  ... and {len(s.leaks) - 200} more")
    if s.unscanned:
        print(f"\n{len(s.unscanned)} SHIPPED FILE(S) NOT SCANNED:")
        for u in s.unscanned:
            print(f"  - {u}")
    if s.leaks:
        print("\nLEAK SCAN: LEAKS FOUND")
        return 1
    if s.unscanned:
        print("\nLEAK SCAN: INCOMPLETE (nothing found in what was read, but the files above ship unread)")
        return 3
    print("\nLEAK SCAN: CLEAN")
    return 0


if __name__ == "__main__":
    sys.exit(main())
