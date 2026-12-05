r"""Scrub an agent session trace (Claude Code JSONL) before it is attached to a public logbook, then leak-scan the result.

    python scripts/scrub_trace.py <session.jsonl> --workspace <workspace-dir> --out <clean.jsonl>

Session files record personal and machine data by construction: the working directory on every line, the home
folder, the login and host names, the account e-mail in injected context, and the dashed project-folder form of
paths. This rewrites those to neutral placeholders:

    <workspace path, every spelling>  -> .            (so relative paths stay readable)
    <HF / trackio / uv cache folders> -> <hf-cache>   (from HF_HOME, HF_HUB_CACHE, ... at run time)
    <home folder, every spelling>     -> ~
    login / home-folder name          -> <user>
    host name                         -> <host>
    e-mail addresses                  -> <email>

Then every output line must still parse as JSON, and scripts/leakscan.py must find nothing in the output. Anything
left over blocks the trace (exit 1). Private names (your denylist), tokens or keys are NOT rewritten: a trace that
contains them came from a session that was not clean. Re-run that session in the clean workspace; do not patch it.
The input file is never modified.
"""
from __future__ import annotations

import argparse
import getpass
import json
import os
import re
import socket
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from leakscan import ALLOWLIST, GENERIC_ACCOUNTS, Scan, _account_identifiers, _account_uuids, _load_terms  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(errors="replace")

EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
CACHE_VARS = ("HF_HOME", "HF_HUB_CACHE", "HF_DATASETS_CACHE", "TRACKIO_DIR", "UV_CACHE_DIR", "XDG_CACHE_HOME")
# same shape as leakscan's drive-letter pattern: a letter, a colon, a slash or backslash, then path characters
LEFTOVER_DRIVE_PATH = re.compile(r"(?<![A-Za-z])[A-Za-z]:[\\/][^\s\"'<>|]*")
PIPE_PATH = re.compile(r"(?:uds:)?(?:\\+|/+)\.(?:\\+|/+)pipe(?:\\+|/+)[A-Za-z]+(?:\\+|/+)cc-msg-[0-9a-f]+")
SESSION_LINK = re.compile(r"(?:https?://)?claude\.ai/code/session_[A-Za-z0-9_-]+")
# letter + colon + a JSON escape \n, \r or \t (a real path's escaped double backslash does not match: the character
# after the first backslash is another backslash, not n/r/t)
JSON_ESCAPE_AFTER_COLON = re.compile(r"(?<![A-Za-z])([A-Za-z]):(\\[nrt])")


def spellings(p: Path) -> list[str]:
    """Every way a path shows up in a session file, longest first."""
    win = str(p.resolve())                        # native form (backslashes on Windows)
    fwd = win.replace("\\", "/")                  # forward slashes
    out = {win, fwd, win.replace("\\", "\\\\")}   # + JSON-escaped (doubled backslashes)
    if len(win) > 1 and win[1] == ":":
        drive, rest = win[0], fwd[2:]
        out |= {f"/{drive.lower()}{rest}", f"/{drive.upper()}{rest}",          # Git Bash: /<drive>/a/b
                f"/mnt/{drive.lower()}{rest}"}                                 # WSL
        out |= {drive.lower() + s[1:] for s in list(out) if s[1:2] == ":"}     # lower-case drive letter
    out.add(re.sub(r"[^A-Za-z0-9]", "-", win))     # Claude Code project-folder form: every non-alphanumeric -> -
    return sorted(out, key=len, reverse=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("trace", type=Path)
    ap.add_argument("--workspace", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--relabel-sender", metavar="OLD=NEW", action="append", default=[],
                    help="rename the sender label of messages another agent session sent into this one: "
                         'from-name="OLD" becomes from-name="NEW". Only that label is rewritten; any other '
                         "occurrence of OLD in the trace still blocks.")
    a = ap.parse_args()

    if a.out.resolve() == a.trace.resolve():
        print("refusing to overwrite the input trace")
        return 2
    raw = a.trace.read_text(encoding="utf-8", errors="replace")
    if not raw.strip():
        print("NOT GATED: the trace is empty")
        return 2

    reps: list[tuple[str, str]] = [(s, ".") for s in spellings(a.workspace)]
    # local cache folders (trackio stores artifacts under HF_HOME, and sessions print those paths)
    caches = {os.environ.get(v, "") for v in CACHE_VARS}
    for c in sorted((c for c in caches if len(c) > 3), key=len, reverse=True):
        reps += [(s, "<hf-cache>") for s in spellings(Path(c))]
    reps += [(s, "~") for s in spellings(Path.home())]
    text = raw
    counts: dict[str, int] = {}
    for old, new in reps:
        n = text.count(old)
        if n:
            text = text.replace(old, new)
            counts[new] = counts.get(new, 0) + n
    # case-insensitive leftovers (drive letters and folders differ in case between tools)
    for old, new in reps:
        rx = re.compile(re.escape(old), re.I)
        text, n = rx.subn(new, text)
        if n:
            counts[new] = counts.get(new, 0) + n
    users = {getpass.getuser(), Path.home().name, os.environ.get("USERNAME", ""), os.environ.get("USER", "")}
    for u in sorted((u for u in users if u and len(u) >= 3 and u.lower() not in GENERIC_ACCOUNTS), key=len, reverse=True):
        text, n = re.subn(r"(?i)(?<![A-Za-z0-9])" + re.escape(u) + r"(?![A-Za-z0-9])", "<user>", text)
        counts["<user>"] = counts.get("<user>", 0) + n
    for ident in sorted(_account_identifiers(), key=len, reverse=True):
        text, n = re.subn(r"(?i)(?<![A-Za-z0-9])" + re.escape(ident).replace(r"\ ", r"[\s_.-]+") + r"(?![A-Za-z0-9])",
                          "<account>", text)
        counts["<account>"] = counts.get("<account>", 0) + n
    # the Claude account and organization UUIDs ("session-owner" records, the "credential_org" attachment): the known
    # values anywhere, then any UUID still under those keys (a session run under a different account)
    for u, ph in _account_uuids().items():
        text, n = re.subn(re.escape(u), ph, text, flags=re.I)
        counts[ph] = counts.get(ph, 0) + n
    for key, ph in (("accountUuid|account_uuid", "<account-id>"), ("organizationUuid|organization_uuid", "<org-id>")):
        text, n = re.subn(r'(\\*"(?:' + key + r')\\*"\s*:\s*\\*")[0-9a-fA-F]{8}-[0-9a-fA-F-]{27}',
                          lambda m: m.group(1) + ph, text)
        counts[ph] = counts.get(ph, 0) + n
    # account org memberships, printed by `hf auth whoami` (orgs=a,b,c) or by whoami() ("orgs": [...]): account data,
    # like the e-mail, not private context loaded into the session
    text, n1 = re.subn(r"orgs=[^\s\"\\]+", "orgs=<orgs>", text)
    text, n2 = re.subn(r'(\\*"orgs\\*"\s*:\s*)\[[^\]]*\]', lambda m: m.group(1) + "[]", text)
    counts["orgs=<orgs>"] = n1 + n2
    # an address whose local part was just rewritten: <account>@domain -> <email>
    text, n = re.subn(r"<account>@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", "<email>", text)
    counts["<email>"] = counts.get("<email>", 0) + n
    # distinctive folder names from the local paths (with _ or - in them, e.g. a drive's top folder or the HF cache
    # folder), which survive in a session's own leak-check grep patterns after the full paths are rewritten
    folders = set()
    for base in [a.workspace.resolve(), *(Path(os.environ[v]) for v in CACHE_VARS if os.environ.get(v))]:
        for part in [base, *base.parents]:
            nm = part.name
            if len(nm) >= 6 and re.search(r"[_-]", nm) and nm.lower() != a.workspace.resolve().name.lower():
                folders.add(nm)
    for nm in sorted(folders, key=len, reverse=True):
        # also right after a JSON escape (\n, \r, \t), whose letter would otherwise block the word boundary
        text, n = re.subn(r"(?i)(?:(?<![A-Za-z0-9])|(?<=\\[nrt]))" + re.escape(nm) + r"(?![A-Za-z0-9])", "<dir>", text)
        if n:
            counts["<dir>"] = counts.get("<dir>", 0) + n
    host = socket.gethostname()
    if host and len(host) >= 3:
        text, n = re.subn(r"(?i)(?<![A-Za-z0-9-])" + re.escape(host) + r"(?![A-Za-z0-9-])", "<host>", text)
        counts["<host>"] = counts.get("<host>", 0) + n
    allow = [x.lower() for x in _load_terms(ALLOWLIST)]
    def _email(m: re.Match) -> str:
        s = m.group(0)
        if s.lower() in allow:  # only a full address that is allow-listed on purpose; a handle inside one is not
            return s
        # a match that starts on the letter of a JSON escape (\n, \t ...) must keep that letter, or the escape breaks;
        # if nothing is left before the @ it was a decorator after a newline (\n@torch.no_grad), not an address
        if m.start() > 0 and m.string[m.start() - 1] == "\\" and s[0] in "nrtbfu":
            return s if s[1:2] == "@" else s[0] + "<email>"
        return "<email>"
    text, n = EMAIL.subn(_email, text)
    counts["<email>"] = n
    text, n = SESSION_LINK.subn("<session-link>", text)
    counts["<session-link>"] = n
    # cross-session message headers carry a local named-pipe path (ending in cc-msg-<hex>), with any escaping
    text, n = PIPE_PATH.subn("<pipe>", text)
    counts["<pipe>"] = n
    for pair in a.relabel_sender:
        old, _, new = pair.partition("=")
        if not old or not new:
            print(f"REFUSED: --relabel-sender needs OLD=NEW, got {pair!r}")
            return 2
        # the header is JSON-escaped inside the trace: from-name=\"OLD\"
        rx = re.compile(r'(from-name=\\*")' + re.escape(old) + r'(\\*")')
        text, n = rx.subn(lambda m: m.group(1) + new + m.group(2), text)
        # and the same label in the message's structured origin: "origin":{"kind":"peer",...,"name":"OLD"
        rx2 = re.compile(r'("kind":"peer"[^{}]*?"name":")' + re.escape(old) + r'(")')
        text, n2 = rx2.subn(lambda m: m.group(1) + new + m.group(2), text)
        counts[f"sender relabelled -> {new}"] = n + n2
    # A letter, a colon and a JSON newline/tab escape ("Section 3:" + newline, for example) looks like a drive
    # path in the raw JSONL. In valid JSON a single backslash before n/r/t is always an escape, never a path
    # separator (a real path has a doubled backslash there), so a space after the colon changes no meaning and keeps
    # real paths flagged.
    text, n = JSON_ESCAPE_AFTER_COLON.subn(lambda m: m.group(1) + ": " + m.group(2), text)
    counts["X: before a JSON escape"] = n
    # Any drive-letter path still left after the known-path rewrites above (fragments in a session's own leak-check
    # grep patterns, such as a drive letter plus the start of a folder name, or paths of unknown folders) is machine
    # data: redact it whole. Keep an odd trailing backslash, since it starts a JSON escape (\" or \n) that the next character ends.
    def _drive(m: re.Match) -> str:
        s = m.group(0)
        k = len(s) - len(s.rstrip("\\"))
        return "<path>" + ("\\" if k % 2 else "")
    text, n = LEFTOVER_DRIVE_PATH.subn(_drive, text)
    counts["<path>"] = n
    text = text.replace("<hf-cache>\\\\", "<hf-cache>/").replace("<hf-cache>\\", "<hf-cache>/")
    # a redacted path followed by more path segments (a truncated traceback path: <path><dir>\\src\\<dir>\\mo)
    # collapses into one <path>; segments are words or placeholders, joined by (escaped) slashes or backslashes.
    # A segment never starts with a single backslash plus n/r/t/" (a JSON escape, which ends the path).
    seg = r"(?:<dir>|<path>|<user>|~|[A-Za-z0-9_.-]+)"
    sep = r"(?:\\\\|/)+"
    text, n = re.subn(r"<path>(?:" + seg + r")?(?:" + sep + seg + r")*(?:" + sep + r")?", "<path>", text)
    counts["<path> tails"] = n

    # every line must still be valid JSON (replacements must not have broken an escape sequence)
    broken = []
    for i, line in enumerate(text.splitlines(), 1):
        if line.strip():
            try:
                json.loads(line)
            except json.JSONDecodeError as e:
                # local console only (this file is never published): show the scrubbed text around the break
                broken.append(f"line {i}: {e.msg} near {line[max(0, e.pos - 70):e.pos + 20]!r}")
    if broken:
        print(f"REFUSED: {len(broken)} line(s) no longer parse as JSON after scrubbing: {broken[:5]}")
        return 1

    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(text, encoding="utf-8", newline="\n")
    print("replaced: " + ", ".join(f"{k} x{v}" for k, v in counts.items() if v) or "replaced: nothing")

    s = Scan(_load_terms(ALLOWLIST))  # raises NotGated (non-zero exit) if the denylist is missing
    s.path(a.out)
    if s.files == 0 or s.unscanned:
        for u in s.unscanned:
            print(f"  NOT SCANNED: {u}")
        print("\nTRACE SCRUB: NOT GATED (the scrubbed trace was not fully read; do not attach it)")
        return 3
    if s.leaks:
        print(f"\n{len(s.leaks)} LEAK(S) LEFT AFTER SCRUBBING (the trace must not be attached):")
        for kind, where, frag in s.leaks[:60]:
            print(f"  [{kind}] {where}: {frag}")
        if any(k in ("internal name", "scanner denylist shipped") for k, _, _ in s.leaks):
            print("\nInternal names in the trace mean the session was not clean. Re-run it in the clean workspace.")
        print("\nTRACE SCRUB: BLOCKED")
        return 1
    print(f"\nTRACE SCRUB: CLEAN -> {a.out.name}  (attach this file, never the original)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
