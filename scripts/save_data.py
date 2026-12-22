#!/usr/bin/env python3
"""Save the pipeline's output files to git: only real changes, safely, never in a loop.

  python scripts/save_data.py             commit and push (what GitHub Actions runs)
  python scripts/save_data.py --dry-run   only show what WOULD be committed

Rules:
 * Only the files in PATTERNS are ever staged. Nothing else (ZIPs, code, notes) can be committed by this script.
 * A file whose only differences are timestamps is left alone. Otherwise every run would make a commit.
 * If the push is rejected because someone else pushed first, it syncs and tries again (up to 8 times).
   Retry only this run's real changes. A conflicting batch fails together, preserving the remote version.
 * The job list and matches (DERIVED) are worked out from the employers' files and sources.json. When any of those
   changed on GitHub during the run (a chat added an employer), they are worked out again on top of the newest version, so
   what this run read is kept (until 2026-12-21 the whole run was thrown away). That takes over a minute, and the merge
   queue publishes a build every two minutes: so it is done only when something the job list is made of really changed.
   An employer added without saved jobs changes nothing in it (on 2026-12-22 one run was lost in
   this race and the next one was saved on its last try). Two runs that read the same brand-new
   employer keep the copy saved first; two different versions of an employer that was already saved still stop the save.
 * The commit message contains [skip ci], and the workflow has no push trigger for data files."""
import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

PATTERNS = ["data/raw/*/postings.json", "data/raw/*/elsewhere.json", "data/raw/*/list.json",
            "data/normalized/jobs.json", "data/normalized/rejected.json", "data/matches.json", "data/firecrawl_usage.json", "data/labour.json"]
DERIVED = {"data/normalized/jobs.json", "data/normalized/rejected.json", "data/matches.json"}
# Fields that change on every run without meaning anything changed. (listing_sha256 is a hash of the whole
# web page, which can differ from visit to visit even when the job list is identical.)
VOLATILE = {"retrieved_at", "last_seen", "document_fetched_at", "generated_at", "evaluated_on", "listing_sha256"}
MESSAGE = "Update job data [skip ci]"
IDENT = ["-c", "user.name=github-actions[bot]", "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com"]
ATTEMPTS = 8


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
        # Some adapters store the refresh clock directly in document_fetched_at.
        # Keep it for list-based detail pages, even when the description did not change.
        keep_clock = "listing_row" in o and o.get("document_text")
        return {k: strip(v) for k, v in o.items()
                if k not in VOLATILE or (keep_clock and k == "document_fetched_at")}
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


def rebuild_derived(repo):
    """Works out the job list and the matches again from the files now in the project folder."""
    for args in (["pipeline.cli", "normalize", "--allow-rejected"], ["pipeline.filter_cli", "run"]):
        r = subprocess.run([sys.executable, "-m", *args], cwd=repo, text=True, capture_output=True)
        if r.returncode != 0:
            raise RuntimeError(f"{' '.join(args)} failed: {(r.stderr or r.stdout).strip()[-1500:]}")


def save(repo, dry_run=False, push=True, sleep=time.sleep, rebuild=rebuild_derived):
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
    git(repo, *IDENT, "commit", "--only", "-m", MESSAGE, "--", *real)
    print("Committed:\n" + "\n".join("  " + p for p in real))
    if not push:
        return 0
    branch = branch_name(repo)
    mine = git(repo, "rev-parse", "HEAD", capture=True).stdout.strip()
    base = git(repo, "rev-parse", mine + "^", capture=True).stdout.strip()
    built, built_on = mine, base                  # the commit with the newest job list, and the version it was worked out on
    for attempt in range(1, ATTEMPTS + 1):
        if git(repo, "push", "origin", f"HEAD:refs/heads/{branch}", check=False).returncode == 0:
            print("Pushed.")
            return 0
        if attempt == ATTEMPTS:
            break
        sleep(attempt)                            # never between working out the job list and the push: others push meanwhile
        git(repo, "fetch", "origin", branch)
        newest = git(repo, "rev-parse", "FETCH_HEAD", capture=True).stdout.strip()
        changed = set(git(repo, "diff", "--name-only", base, "FETCH_HEAD", capture=True).stdout.splitlines())
        pending, derived = [], [p for p in real if p in DERIVED]
        for path in real:
            if path not in changed:
                pending.append(path)
            elif path in DERIVED:
                continue                          # worked out again below
            elif path.startswith("data/raw/") and not _exists(repo, base, path):
                print(f"{path}: another run saved this new employer first. Its copy is kept.")
            elif not _same_data(repo, mine, path):
                print(f"Concurrent update to {path}. Skipping the entire batch.", file=sys.stderr)
                return 1
        # Derived files must not be published against another run's different inputs: work them out again.
        again = bool(derived) and _inputs_changed(repo, built_on, newest, pending)
        pending = [p for p in pending if p not in DERIVED]
        lists = [] if again or not derived else sorted(DERIVED & set(
            git(repo, "diff", "--name-only", built + "^", built, capture=True).stdout.splitlines()))
        if not pending and not lists and not again:
            print("The remote already has this data.")
            return 0
        # Detached retry leaves the original local commit available. Never reset the checkout.
        git(repo, "switch", "--detach", newest)
        for source, paths in ((mine, pending), (built, lists)):
            if paths:
                git(repo, "restore", "--source", source, "--staged", "--worktree", "--", *paths)
        pending += lists
        if again:
            print("The employer list or its data changed during this run: working out the job list again with it.")
            try:
                rebuild(repo)
            except RuntimeError as e:
                print(f"{e}\nThe data files were NOT saved to GitHub.", file=sys.stderr)
                return 1
            pending = stage(repo)
            if not pending:
                print("The remote already has this data.")
                return 0
        git(repo, *IDENT, "commit", "--only", "-m", MESSAGE, "--", *pending)
        if again:
            built, built_on = git(repo, "rev-parse", "HEAD", capture=True).stdout.strip(), newest
    print("Could not push after several attempts. The data files were NOT saved to GitHub.", file=sys.stderr)
    return 1


def _inputs_changed(repo, old, new, mine):
    """Did anything the job list is made of change between two versions? The employers' files, the filters, or, in
    sources.json, an employer with saved jobs (`mine`: this run's own files). The order of those employers counts too."""
    changed = git(repo, "diff", "--name-only", old, new, capture=True).stdout.splitlines()
    if any(p.startswith(("data/raw/", "data/normalized/")) or p in DERIVED or p == "filters.toml" for p in changed):
        return True
    if "sources.json" not in changed:
        return False
    files = git(repo, "ls-tree", "-r", "--name-only", new, "--", "data/raw", capture=True).stdout.splitlines() + list(mine)
    ids = {p.split("/")[2] for p in files if p.startswith("data/raw/") and p.endswith("/postings.json")}

    def with_jobs(ref):
        return [s for s in json.loads(git(repo, "show", f"{ref}:sources.json", capture=True).stdout)["sources"] if s["id"] in ids]
    try:
        return with_jobs(old) != with_jobs(new)
    except (ValueError, KeyError, TypeError, subprocess.CalledProcessError):
        return True


def _exists(repo, ref, path):
    return git(repo, "cat-file", "-e", f"{ref}:{path}", check=False, capture=True).returncode == 0


def _same_data(repo, mine, path):
    try:
        def data(ref):
            return strip(json.loads(git(repo, "show", f"{ref}:{path}", capture=True).stdout))
        return data(mine) == data("FETCH_HEAD")
    except (ValueError, subprocess.CalledProcessError):
        return False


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
