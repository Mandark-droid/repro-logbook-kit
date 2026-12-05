"""Call a public Hugging Face Space and log the asset it returns.

    python gen.py <space_id> ?                      print the Space's API
    python gen.py <space_id> <api_name> <out_stem> <inputs.json>

Run it from the production folder. Outputs go to ./out/<out_stem>.<ext>, and one line per call is appended to
./assets_log.jsonl: date, Space id, the Space's commit sha, the endpoint, every input (prompt, seed, settings) and the
files saved. That log is the record a "how it was made" credit is written from.

The first argument must be a Space id (owner/name), never a URL. A returned file is kept only if its first bytes
are those of a known image, video or audio format. A file input must be inside the production folder and the output stem a plain name; anything else is refused.
In inputs.json, a file input is written as {"file": "out/keyframe.webp"} (path relative to the production folder).
The api name is given without its leading slash (Git Bash rewrites "/name" into a Windows path).
The logged-in Hugging Face token is never printed or logged here, but a call sends it to the Space, so log in with
a read-only token. A token that can write is refused unless you add --allow-write-token. `?` sends no token.
"""
import datetime
import json
import re
import shutil
import sys
from pathlib import Path

import huggingface_hub as hub
from gradio_client import Client, handle_file

WORK = Path.cwd()
OUT = WORK / "out"


def inside(rel):
    """A file input, resolved; refused unless it is inside the production folder. Returns (path, relative name)."""
    root = WORK.resolve()
    path = (root / rel).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise SystemExit(f"refused: input file '{rel}' is missing or outside the production folder")
    return path, path.relative_to(root).as_posix()


def plain_stem(stem):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", stem):
        raise SystemExit(f"refused: the output stem '{stem}' must be a plain name (letters, digits, dot, dash, underscore)")
    return stem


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


def saved_path(item, download_dir):
    """Return the downloaded file one returned item points to, or None.

    A Space's reply is untrusted. Only a file that gradio_client itself downloaded into its own output folder is
    accepted, so a reply naming some other local path (a key, a config file) is never copied into ./out/.
    """
    candidates = []
    if isinstance(item, str):
        candidates.append(item)
    elif isinstance(item, dict):
        for key in ("path", "video", "name"):
            value = item.get(key)
            if isinstance(value, dict):
                value = value.get("path")
            if isinstance(value, str):
                candidates.append(value)
    root = Path(download_dir).resolve()
    for value in candidates:
        try:
            path = Path(value).resolve()
        except (OSError, ValueError):
            continue
        if path.is_file() and path.is_relative_to(root):
            return str(path)
    return None


def prepared(value, where):
    """One input, ready to send, and the form of it that goes into the log.

    Only plain values, lists of them, and {"file": "<path inside the production folder>"} are accepted. Any other
    dict is refused: the client uploads the local file named by a dict that looks like one of its own file objects,
    so a nested "path" could send a file from anywhere on the machine.
    """
    if value is None or isinstance(value, (str, int, float, bool)):
        return value, value
    if isinstance(value, list):
        pairs = [prepared(v, where) for v in value]
        return [a for a, _ in pairs], [b for _, b in pairs]
    if isinstance(value, dict) and set(value) == {"file"} and isinstance(value["file"], str):
        path, rel = inside(value["file"])
        return handle_file(str(path)), {"file": rel}   # the log carries the relative name, never a local path
    raise SystemExit(f"refused: input '{where}' must be a plain value, a list of them, or {{\"file\": \"...\"}}")


def can_write(token):
    """True unless the Hub says this token is read-only. Anything unclear counts as able to write."""
    try:
        info = hub.whoami(token=token)["auth"]["accessToken"]
    except Exception:
        return True
    if info.get("role") == "read":
        return False
    if info.get("role") == "fineGrained":
        fine = info.get("fineGrained") or {}
        granted = list(fine.get("global") or [])
        for scope in fine.get("scoped") or []:
            granted += list(scope.get("permissions") or [])
        return any("write" in str(g).lower() or "manage" in str(g).lower() for g in granted)
    return True


def main() -> int:
    args = [a for a in sys.argv[1:] if a != "--allow-write-token"]
    allow_write = len(args) != len(sys.argv) - 1
    sys.argv[1:] = args
    if len(sys.argv) < 3:
        print(__doc__)
        return 2
    space, api = sys.argv[1], sys.argv[2]
    # The token is sent to whatever Client connects to, so only a Space id on the Hub is accepted, never a URL.
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*", space):
        raise SystemExit(f"refused: '{space}' is not a Space id of the form owner/name")
    sha = hub.HfApi().space_info(space).sha   # fails here if the Space does not exist
    # The client sends the saved token by default, so it is always given an explicit choice: a token that may be
    # sent, or False, which sends none.
    token = hub.get_token()
    sendable = token if token and (allow_write or not can_write(token)) else None
    if api == "?":   # reading a public Space's API needs no token; one that can write is never sent for it
        print(Client(space, token=sendable or False, verbose=False).view_api(return_format="str"))
        return 0
    if token and sendable is None:
        raise SystemExit("refused: the logged-in token can write to your account, and it would be sent to this Space. "
                         "Log in with a read-only token (or set HF_TOKEN to one), or add --allow-write-token to send it anyway.")
    client = Client(space, token=sendable or False, verbose=False)
    stem = plain_stem(sys.argv[3])
    inputs = json.loads(Path(sys.argv[4]).read_text(encoding="utf-8"))
    if not api.startswith("/"):
        api = "/" + api
    call = {}
    for key, value in list(inputs.items()):
        call[key], inputs[key] = prepared(value, key)
    result = client.predict(api_name=api, **call)
    items = result if isinstance(result, (list, tuple)) else [result]
    OUT.mkdir(exist_ok=True)
    saved = []
    for item in items:
        path = saved_path(item, client.output_dir)
        kind = media_kind(path) if path else None
        if path and kind is None:
            print("refused: the Space returned a file that is not a known image, video or audio format")
            continue
        if path:
            dst = OUT / f"{stem}.{'jpg' if kind == 'jpeg' else kind}"   # named by what the file is, not by its own suffix
            shutil.copy(path, dst)
            saved.append(dst.name)
    record = {"date": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"), "space": space,
              "space_sha": sha, "api": api, "inputs": inputs, "outputs": saved,
              "returned_numbers": [x for x in items if isinstance(x, (int, float))]}
    with open(WORK / "assets_log.jsonl", "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
    print("saved:", saved)
    return 0 if saved else 1


if __name__ == "__main__":
    raise SystemExit(main())
