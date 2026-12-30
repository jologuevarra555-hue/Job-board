"""Reuse only generated public data. Always render pages and scripts from this checkout."""
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pipeline.board import get_today  # noqa: E402
from scripts.build_site import write_interface  # noqa: E402


def key(root=ROOT):
    # Git knows the data tree ID even when sparse checkout hasn't downloaded the files.
    inputs = subprocess.check_output([
        "git", "ls-tree", "HEAD", "--", "data", "pipeline", "sources.json", "filters.toml",
        "scripts/build_site.py", "scripts/site_cache.py", ".github/workflows/publish-site.yml",
    ], cwd=root)
    choices = os.environ.get("EMPLOYER_CHOICES", "").strip().encode()     # other employers hidden: other files
    return f"jobs-{get_today(root=root)}-{hashlib.sha256(inputs + choices).hexdigest()}"


def digest(site):
    result = hashlib.sha256()
    for path in sorted(site.rglob("*")):
        name = path.relative_to(site)
        if name.parts[0] in ("ui", "employers") or name.suffix != ".json":
            continue
        result.update(name.as_posix().encode() + b"\0")
        result.update(hashlib.sha256(path.read_bytes()).digest())
    return result.hexdigest()


def restore(site, marker, expected):
    try:
        board = json.loads((site / "board.json").read_bytes())
        if board.get("paused"):           # built while the owner hid every job: never a stand-in for the jobs
            return False
        if board["today"] != get_today().isoformat() or not (site / "newest.json").is_file():
            return False
        if marker.read_text() != expected + " " + digest(site):
            return False
    except (OSError, KeyError, TypeError, ValueError):
        return False
    write_interface(site)
    return True


if __name__ == "__main__":
    site, marker = Path("_site"), Path("jobs.digest")
    if sys.argv[1] == "key":
        print("key=" + key())
    elif sys.argv[1] == "save":
        marker.write_text(key() + " " + digest(site))
    elif sys.argv[1] == "restore":
        print("reused=" + str(restore(site, marker, key())).lower())
