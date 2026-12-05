"""Transcribe audio files with a public Whisper Space, to check what a voice line or a finished mix actually says.

    python asr.py line1.wav line2.wav ...

Review only: it produces no asset, so it is not written to assets_log.jsonl. Compare each printed transcript with the
script. Homophones are fine ("two" may print as "too"); a different word is a retake.
The logged-in Hugging Face token is sent to the Space, so log in with a read-only token. A token that can write
is refused unless you add --allow-write-token. With no token saved, none is sent.
A long file can come back with a repeated tail; check the timing with qc_video.py before treating that as a fault.
"""
import sys

import huggingface_hub as hub
from gradio_client import Client, handle_file

SPACE = "hf-audio/whisper-large-v3"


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
    files = [a for a in sys.argv[1:] if a != "--allow-write-token"]
    allow_write = len(files) != len(sys.argv) - 1
    if not files:
        print(__doc__)
        return 2
    # The client sends the saved token by default, so it is always given an explicit choice: a token that may be
    # sent, or False, which sends none.
    token = hub.get_token()
    if token and not allow_write and can_write(token):
        raise SystemExit("refused: the logged-in token can write to your account, and it would be sent to this Space. "
                         "Log in with a read-only token (or set HF_TOKEN to one), or add --allow-write-token to send it anyway.")
    client = Client(SPACE, token=token or False, verbose=False)
    bad = 0
    for path in files:
        try:
            print(path, "=>", client.predict(handle_file(path), "transcribe", api_name="/transcribe"))
        except Exception as err:  # a busy GPU queue aborts now and then: report it, the caller retries that file
            bad += 1
            print(path, "ERR", str(err)[:200])
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
