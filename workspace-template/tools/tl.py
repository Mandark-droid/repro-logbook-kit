"""trackio CLI with LF line endings on Windows. Use this instead of calling trackio directly:

    tools/logbook-env/.venv/bin/python tools/tl.py logbook cell markdown "..." --page "..."        (Linux, macOS)
    tools\\logbook-env\\.venv\\Scripts\\python tools\\tl.py logbook cell markdown "..." --page "..."   (Windows)

It takes the same arguments as the `trackio` command.

Why: trackio's renderer splits cells with an LF-only regex, but trackio writes pages with Path.write_text() and
appends cells with Path.open("a"), and both emit CRLF on Windows. Then no cell parses and the page falls back to raw
markdown (figures dump their HTML). `publish` and `pin` rewrite pages right before uploading, so fixing the files
afterwards is too late. This makes every text-mode write in the trackio process use LF unless the caller chose a
newline itself. `install()` is also imported by other tools that call trackio's Python API.
"""
import pathlib
import sys

_orig_write_text = pathlib.Path.write_text
_orig_open = pathlib.Path.open


def _write_text_lf(self, data, encoding=None, errors=None, newline=None):
    return _orig_write_text(self, data, encoding=encoding, errors=errors, newline="\n" if newline is None else newline)


def _open_lf(self, mode="r", buffering=-1, encoding=None, errors=None, newline=None):
    if newline is None and "b" not in mode and any(c in mode for c in "wax+"):
        newline = "\n"
    return _orig_open(self, mode, buffering, encoding, errors, newline)


def install() -> None:
    pathlib.Path.write_text = _write_text_lf
    pathlib.Path.open = _open_lf


if __name__ == "__main__":
    install()
    from trackio.cli import main  # import after the patch

    sys.argv[0] = "trackio"
    sys.exit(main())
