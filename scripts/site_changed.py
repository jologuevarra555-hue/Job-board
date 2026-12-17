"""Skip automatic deployment only when the current public site confirms a match."""
import hashlib
import json
import os
import time
from http.client import HTTPException
from pathlib import Path
from urllib.request import Request, urlopen

MARKER = "site-sha256.txt"


def fingerprint(root):
    files = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path == root / MARKER:
            continue
        data = path.read_bytes()
        if path == root / "board.json":
            board = json.loads(data)
            board.pop("made", None)  # Keep today, order, descriptions and all other fields.
            data = json.dumps(board, sort_keys=True, separators=(",", ":")).encode()
        files.append((path.relative_to(root).as_posix(), hashlib.sha256(data).hexdigest()))
    return hashlib.sha256(json.dumps(files).encode()).hexdigest()


def changed(root, url, force=False, fetch=urlopen):
    digest = fingerprint(root)
    (root / MARKER).write_text(digest + "\n", encoding="ascii")
    if force:
        return True
    try:
        request = Request(f"{url.rstrip('/')}/{MARKER}?run={time.time_ns()}", headers={"Cache-Control": "no-cache"})
        with fetch(request, timeout=8) as result:
            return result.read(128).strip() != digest.encode()
    except (HTTPException, OSError, ValueError):
        return True


if __name__ == "__main__":
    owner, name = os.environ["GITHUB_REPOSITORY"].split("/")
    publish = changed(Path("_site"), f"https://{owner}.github.io/{name}",
                      force=os.environ["GITHUB_EVENT_NAME"] == "workflow_dispatch")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
        print(f"publish={str(publish).lower()}", file=out)
    print("Publishing site." if publish else "Published site matches. Skipping upload and deployment.")
