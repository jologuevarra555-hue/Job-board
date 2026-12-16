#!/usr/bin/env python3
"""Save the pipeline's output files to git: only real changes, safely, never in a loop.

  python scripts/save_data.py             commit and push (what GitHub Actions runs)
  python scripts/save_data.py --dry-run   only show what WOULD be committed

Rules:
 * Only the files in PATTERNS are ever staged. Nothing else (ZIPs, code, notes) can be committed by this script.
 * A file whose only differences are timestamps is left alone. Otherwise every run would make a commit.
 * If the push is rejected because someone else pushed first, it syncs and tries again (up to 4 times).
   On a clash in these data files, this run's newer files win; everyone else's other changes are kept.
 * The commit message contains [skip ci], and the workflow has no push trigger for data files."""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

PATTERNS = ["data/raw/*/postings.json", "data/normalized/jobs.json", "data/normalized/rejected.json",
            "data/matches.json", "data/firecrawl_usage.json"]
# Fields that change on every run without meaning anything changed. (listing_sha256 is a hash of the whole
# web page, which can differ from visit to visit even when the job list is identical.)
VOLATILE = {"retrieved_at", "last_seen", "document_fetched_at", "generated_at", "evaluated_on", "listing_sha256"}
MESSAGE = "Update job data [skip ci]"
IDENT = ["-c", "user.name=github-actions[bot]", "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com"]
ATTEMPTS = 4


def git(repo, *args, check=True, capture=False):
    r = subprocess.run(["git", *args], cwd=repo, text=True, capture_output=capture)
    if check and r.returncode != 0:
        raise subprocess.CalledProcessError(r.returncode, ["git", *args], r.stdout, r.stderr)
    return r


def output_files(repo):
    repo = Path(repo)
    found = []
    for pat in PATTERNS:
        found += sorted(p.relative_to(repo).as_posix() for p in repo.glob(pat) if p.is_file())
    return found


def strip(o):
    if isinstance(o, dict):
        return {k: strip(v) for k, v in o.items() if k not in VOLATILE}
    if isinstance(o, list):
        return [strip(x) for x in o]
    return o


def classify(repo, path):
    """new | same | cosmetic (timestamps only) | changed, compared with the last commit."""
    old = git(repo, "show", f"HEAD:{path}", check=False, capture=True)
    if old.returncode != 0:
        return "new"
    cur = (Path(repo) / path).read_text(encoding="utf-8")
    if cur == old.stdout:
        return "same"
    try:
        if strip(json.loads(old.stdout)) == strip(json.loads(cur)):
            return "cosmetic"
    except ValueError:
        pass
    return "changed"


def stage(repo, dry_run=False):
    """Stages real changes, restores timestamp-only files. Returns the list of files with real changes."""
    real = []
    for path in output_files(repo):
        kind = classify(repo, path)
        if kind in ("new", "changed"):
            real.append(path)
            if not dry_run:
                git(repo, "add", "--", path)
        elif kind == "cosmetic" and not dry_run:
            git(repo, "checkout", "HEAD", "--", path)
    return real


def branch_name(repo):
    return os.environ.get("GITHUB_REF_NAME") or git(repo, "rev-parse", "--abbrev-ref", "HEAD", capture=True).stdout.strip()


def save(repo, dry_run=False, push=True, sleep=time.sleep):
    repo = Path(repo)
    real = stage(repo, dry_run)
    if dry_run:
        print("Would commit:" if real else "Nothing to commit: no real changes.")
        for p in real:
            print("  " + p)
        return 0
    if not real:
        print("No real data changes, nothing to commit.")
        return 0
    git(repo, *IDENT, "commit", "-m", MESSAGE)
    print("Committed:\n" + "\n".join("  " + p for p in real))
    if not push:
        return 0
    branch = branch_name(repo)
    for attempt in range(1, ATTEMPTS + 1):
        if git(repo, "push", "origin", f"HEAD:refs/heads/{branch}", check=False).returncode == 0:
            print("Pushed.")
            return 0
        print(f"Push rejected (attempt {attempt} of {ATTEMPTS}). Syncing with {branch} and trying again.")
        ours = output_files(repo)
        with tempfile.TemporaryDirectory() as tmp:
            for p in ours:                                    # keep this run's files
                (Path(tmp) / p).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(repo / p, Path(tmp) / p)
            git(repo, "fetch", "origin", branch)
            git(repo, "reset", "--hard", "FETCH_HEAD")        # everyone else's work, exactly as pushed
            for p in ours:
                (repo / p).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(Path(tmp) / p, repo / p)
        real = stage(repo)
        if not real:
            print("The remote already has this data. Nothing more to push.")
            return 0
        git(repo, *IDENT, "commit", "-m", MESSAGE)
        sleep(attempt * 3)
    print("Could not push after several attempts. The data files were NOT saved to GitHub.", file=sys.stderr)
    return 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true", help="show what would be committed; change nothing")
    args = ap.parse_args(argv)
    try:
        return save(Path.cwd(), dry_run=args.dry_run)
    except subprocess.CalledProcessError as e:
        print(f"git failed: {' '.join(e.cmd)}\n{e.stderr or ''}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
