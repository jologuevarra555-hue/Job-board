#!/usr/bin/env python3
"""Save the pipeline's output files to git: only real changes, safely, while others keep changing the project.

  python scripts/save_data.py             commit and push (what GitHub Actions runs)
  python scripts/save_data.py --dry-run   only show what WOULD be committed

Rules:
 * Only the files in PATTERNS are ever staged. Nothing else (ZIPs, code, notes) can be committed by this script.
 * A file whose only differences are timestamps is left alone. Otherwise every run would make a commit.
 * What was collected goes first, by itself, in a few seconds: each time it is put on top of the newest version on GitHub,
   whatever was merged there meanwhile. If someone else gets in at that very moment, it is put on top of theirs again.
 * An employer that someone else saved a different version of during the run keeps THEIR version; everything else is saved
   (until 2026-12-22 one such employer threw the whole run away). It is simply read again by the next run.
 * The job list and matches (DERIVED) are worked out from the employers' files, sources.json and filters.toml. They go second.
   If any of those are different on GitHub by then, the lists are worked out again there, in a separate folder: once. After
   that only another run's newer lists are a reason to do it again, so a busy day of merges cannot keep them from being saved.
   An employer added without saved jobs changes nothing in the lists, so it is no reason either.
 * While a collection is still reading, SaveAsYouGo saves the employers that are finished every ten minutes, so a run that
   is stopped has lost almost nothing.
 * The commit message contains [skip ci], and the workflow has no push trigger for data files. Auto merge knows these
   saves: they only touch data/, so it does not test a chat's work again because of one (scripts/auto-merge.sh)."""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

PATTERNS = ["data/raw/*/postings.json", "data/raw/*/elsewhere.json", "data/raw/*/list.json",
            "data/normalized/jobs.json", "data/normalized/jobs-*.json", "data/normalized/rejected.json", "data/matches.json",
            "data/matches-*.json", "data/firecrawl_usage.json", "data/labour.json", "data/unsafe_sites.json",
            "data/last_tried.json", "data/delivery.json", "data/empty_lists.json"]
DERIVED = re.compile(r"data/(normalized/(jobs(-\d+)?|rejected)|matches(-\d+)?)\.json").fullmatch    # (parts: pipeline/storage.py)
INPUTS = ("data/raw/", "data/normalized/", "data/matches", "sources.json", "filters.toml")   # of DERIVED
USAGE = "data/firecrawl_usage.json"
# Fields that change on every run without meaning anything changed. (listing_sha256 is a hash of the whole
# web page, which can differ from visit to visit even when the job list is identical.)
VOLATILE = {"retrieved_at", "last_seen", "document_fetched_at", "generated_at", "evaluated_on", "listing_sha256"}
MESSAGE = "Update job data [skip ci]"
IDENT = ["-c", "user.name=github-actions[bot]", "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com"]
TIME_LIMIT = 8 * 60      # seconds one save keeps trying while others get in first (New employers has about this left)
STUCK = 4                # refused this many times although nobody else got in: something else is wrong


def git(repo, *args, check=True, capture=False, **kw):
    r = subprocess.run(["git", *args], cwd=repo, text=True, capture_output=capture, **kw)
    if check and r.returncode != 0:
        raise subprocess.CalledProcessError(r.returncode, ["git", *args], r.stdout, r.stderr)
    return r


def ask(repo, *args, **kw):
    return git(repo, *args, capture=True, **kw).stdout.strip()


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


def files_in(repo, commit):
    """{path: blob} of everything in that commit."""
    rows = git(repo, "ls-tree", "-r", "-z", commit, capture=True).stdout.split("\0")
    return {path: meta.split()[2] for meta, _, path in (r.partition("\t") for r in rows if r)}


def content(repo, blob):
    return git(repo, "cat-file", "blob", blob, capture=True, encoding="utf-8").stdout


def same_data(repo, a, b):
    """True when two versions of a file differ in timestamps only."""
    try:
        return a == b or strip(json.loads(content(repo, a))) == strip(json.loads(content(repo, b)))
    except ValueError:
        return False


def changes(repo, before, only=None):
    """What this run changed: ({path: blob} of the real changes, [files with only new timestamps]). before is {path: blob} as
    this run found or last saved them; only, if given, is the employers to look at."""
    touched = set(git(repo, "diff", "--name-only", "-z", "HEAD", capture=True).stdout.split("\0"))
    touched |= set(git(repo, "ls-files", "-z", "--others", capture=True).stdout.split("\0"))
    paths = [p for p in output_files(repo) if p in touched and (only is None or employer(p) in only)]
    real, cosmetic = {}, []
    blobs = ask(repo, "hash-object", "-w", "--stdin-paths", input="\n".join(paths) + "\n").split() if paths else []
    for path, blob in zip(paths, blobs):
        old = before.get(path)
        if old is None or not same_data(repo, old, blob):
            real[path] = blob
        elif old != blob:
            cosmetic.append(path)
    return real, cosmetic


def employer(path):
    """The employer a file belongs to, or None for the files that are not one employer's."""
    return path.split("/")[2] if path.startswith("data/raw/") else None


def branch_name(repo):
    return os.environ.get("GITHUB_REF_NAME") or ask(repo, "rev-parse", "--abbrev-ref", "HEAD")


def rebuild_derived(repo):
    """Works out the job list and the matches again from the files now in the project folder."""
    for args in (["pipeline.cli", "normalize", "--allow-rejected"], ["pipeline.filter_cli", "run"]):
        r = subprocess.run([sys.executable, "-m", *args], cwd=repo, text=True, capture_output=True)
        if r.returncode != 0:
            raise RuntimeError(f"{' '.join(args)} failed: {(r.stderr or r.stdout).strip()[-1500:]}")


class Memory:
    """What this run already saved ({path: blob}), kept inside .git: the checkout itself stays as the run found it, so a
    later step of the run would otherwise take its own earlier saves for someone else's."""

    def __init__(self, repo):
        self.repo, self.head = repo, ask(repo, "rev-parse", "HEAD")
        self.file = Path(repo) / ask(repo, "rev-parse", "--git-path", "job-data-saved.json")
        try:
            doc = json.loads(self.file.read_text())
            self.saved = doc["saved"] if doc["head"] == self.head else {}
        except (OSError, ValueError, KeyError, TypeError):
            self.saved = {}

    def before(self):
        return {**files_in(self.repo, "HEAD"), **self.saved}

    def add(self, files):
        self.saved.update(files)
        self.file.write_text(json.dumps({"head": self.head, "saved": self.saved}))


def newest(repo, branch, sleep):
    """Fetches the branch as it is on GitHub now. A hiccup of the connection gets two more tries."""
    shallow = ["--depth=1"] if ask(repo, "rev-parse", "--is-shallow-repository") == "true" else []
    for wait in (3, 10, None):
        try:
            git(repo, "fetch", "-q", "--no-tags", *shallow, "origin", branch, capture=True)
            return ask(repo, "rev-parse", "FETCH_HEAD")
        except subprocess.CalledProcessError:
            if wait is None:
                raise
            sleep(wait)


def commit_on(repo, tip, files):
    """A commit with these files on top of tip. Made without touching the checkout, which may be in use."""
    with tempfile.TemporaryDirectory() as tmp:
        env = {**os.environ, "GIT_INDEX_FILE": str(Path(tmp) / "index")}
        git(repo, "read-tree", tip, env=env)
        git(repo, "update-index", "--add", "--index-info", env=env,
            input="".join(f"100644 {blob}\t{path}\n" for path, blob in files.items()))
        tree = ask(repo, "write-tree", env=env)
    return ask(repo, *IDENT, "commit-tree", tree, "-p", tip, "-m", MESSAGE)


def publish(repo, choose, *, sleep, until, clock):
    """Puts choose(tip) = {path: blob} on top of the newest version on GitHub, again and again until nobody got in between.
    Returns (True when saved or nothing was left to save, the commit now on GitHub)."""
    branch, stuck, last, tries = branch_name(repo), 0, None, 0
    while True:
        tip = newest(repo, branch, sleep)
        files = choose(tip)
        if not files:
            return True, tip
        commit = commit_on(repo, tip, files)
        r = git(repo, "push", "-q", "origin", f"{commit}:refs/heads/{branch}", check=False, capture=True)
        if r.returncode == 0:
            print("Saved to GitHub:\n" + "\n".join("  " + p for p in files), flush=True)
            return True, commit
        stuck = stuck + 1 if tip == last else 0
        if stuck == STUCK or clock() > until:
            print(r.stderr, file=sys.stderr)
            return False, tip
        last, tries = tip, tries + 1
        print("Someone else saved at the same moment. Putting this on top of theirs.", flush=True)
        sleep(min(tries, 5))


def collected(repo, mine, before, told):
    """choose() for what was read: every file that nobody else changed. An employer with a clash is left as it is on GitHub."""
    def choose(tip):
        there = files_in(repo, tip)
        files, clash = {}, set()
        for path, blob in mine.items():
            theirs = there.get(path)
            if theirs in (before.get(path), blob):    # blob: this run's own push did arrive, although git reported a problem
                files[path] = blob
            elif path == USAGE:                       # a count of paid page reads: both sides' reads happened
                files[path] = add_usage(repo, blob, before.get(path), theirs)
            elif theirs is None or not same_data(repo, theirs, blob):
                clash.add(employer(path) or path)
        for name in sorted(clash - told):
            print(f"{name}: someone else saved a different version during this run. Theirs is kept; the rest is saved.",
                  flush=True)
        told.update(clash)
        return {p: b for p, b in files.items() if employer(p) not in clash and there.get(p) != b}
    return choose


def add_usage(repo, mine, before, theirs):
    now, was, other = (json.loads(content(repo, b)) if b else {} for b in (mine, before, theirs))
    total = {m: other.get(m, 0) + now.get(m, 0) - was.get(m, 0) for m in {**other, **now}}
    return ask(repo, "hash-object", "-w", "--stdin", input=json.dumps(total, indent=1) + "\n")


class Lists:
    """choose() for the job list and the matches: this run's own when they still fit what is on GitHub, else worked out again
    from exactly what is there, in a separate folder.

    That takes 15 seconds, in which a chat's work may be merged. The new lists are then still newer than the ones on GitHub
    (a merge does not work them out), so they are saved all the same. Only when another run saved ITS lists meanwhile are
    they worked out once more: they could hold employers that are not in these."""

    def __init__(self, repo, mine, own_inputs, rebuild):
        self.repo, self.rebuild, self.folder = repo, rebuild, None
        self.files, self.made_from, self.replaces = mine, self.inputs(own_inputs), None

    def inputs(self, files):
        """What the lists are made of. In sources.json only the employers with saved jobs count, and their order."""
        made_of = {p: b for p, b in files.items() if p.startswith(INPUTS)}
        with_jobs = {employer(p) for p in files if p.startswith("data/raw/") and p.endswith("/postings.json")}
        try:
            rows = json.loads(content(self.repo, files["sources.json"]))["sources"]
            made_of["sources.json"] = [r for r in rows if r["id"] in with_jobs]
        except (KeyError, ValueError, TypeError):
            pass                                      # no list, or one that cannot be read: any difference counts
        return made_of

    @staticmethod
    def lists(files):
        return {p: b for p, b in files.items() if DERIVED(p)}

    def __call__(self, tip):
        there = files_in(self.repo, tip)
        if self.inputs(there) != self.made_from if self.folder is None else self.lists(there) != self.replaces:
            print("The employers or their data changed during this run: working out the job list again.", flush=True)
            if self.folder is None:
                self.folder = tempfile.mkdtemp(prefix="job-lists-")
                git(self.repo, "worktree", "add", "-q", "--force", "--detach", self.folder, tip)
            else:
                git(self.folder, "checkout", "-q", "--force", "--detach", tip)
            self.rebuild(self.folder)
            self.files = {p: b for p, b in changes(self.folder, there)[0].items() if DERIVED(p)}
            self.replaces = self.lists(there)
        return {p: b for p, b in self.files.items() if there.get(p) != b}

    def close(self):
        if self.folder:
            git(self.repo, "worktree", "remove", "--force", self.folder, check=False, capture=True)
            shutil.rmtree(self.folder, ignore_errors=True)


def catch_up(repo, commit, files):
    """Brings the checkout to what is now on GitHub, so that nothing looks unsaved. Left as it is when that is not simply
    the next version of it (own commits, or an employer whose version on GitHub is someone else's)."""
    there = files_in(repo, commit)
    if git(repo, "merge-base", "--is-ancestor", "HEAD", commit, check=False, capture=True).returncode != 0 or \
            any(there.get(p) != b for p, b in files.items() if not DERIVED(p)):
        return
    for path in {**files, **Lists.lists(there)}:       # the lists may have been worked out again: take the saved ones
        if path in there:
            (Path(repo) / path).write_text(content(repo, there[path]), encoding="utf-8")
            git(repo, "add", "--", path)
    if git(repo, "read-tree", "-m", "-u", "HEAD", commit, check=False, capture=True).returncode == 0:
        git(repo, "update-ref", "HEAD", commit)


def save(repo, dry_run=False, sleep=time.sleep, rebuild=rebuild_derived, clock=time.monotonic, only=None, limit=TIME_LIMIT):
    """only: just these employers, while the run is still reading the others. The lists are left for the end, and the
    checkout is not touched."""
    repo, until = Path(repo), clock() + limit
    memory = Memory(repo)
    before = memory.before()
    real, cosmetic = changes(repo, before, only)
    if dry_run:
        print("Would commit:" if real else "Nothing to commit: no real changes.")
        for p in real:
            print("  " + p)
        return 0
    if only is None and cosmetic:
        git(repo, "checkout", "-q", "HEAD", "--", *cosmetic)
    mine = {p: b for p, b in real.items() if not DERIVED(p)}
    lists = {p: b for p, b in real.items() if DERIVED(p)}
    if not real:
        print("No real data changes, nothing to commit.")
        return 0
    ok, tip = publish(repo, collected(repo, mine, before, set()), sleep=sleep, until=until, clock=clock)
    if not ok:
        print("Could not save what was collected. The data files were NOT saved to GitHub.", file=sys.stderr)
        return 1
    there = files_in(repo, tip)
    memory.add({p: b for p, b in mine.items() if there.get(p) == b})
    if lists:
        work = Lists(repo, lists, {**before, **mine}, rebuild)
        try:
            ok, tip = publish(repo, work, sleep=sleep, until=until, clock=clock)
        except RuntimeError as e:
            print(e, file=sys.stderr)
            ok = False
        finally:
            work.close()
        if not ok:
            print("What was collected is saved, but NOT the job list. The next collection works it out again.", file=sys.stderr)
            return 1
    if only is None:
        catch_up(repo, tip, real)
    return 0


class SaveAsYouGo:
    """Saves the finished employers in the background while a collection reads the next ones:

      with SaveAsYouGo(root) as on_read: ... on_read(source_id) after each employer

    A problem here never stops the reading: what could not be saved now is saved at the end of the run."""

    def __init__(self, repo, every=600, save=save):
        self.repo, self.every, self.save = repo, every, save
        self.waiting, self.lock, self.stop = set(), threading.Lock(), threading.Event()
        self.thread = threading.Thread(target=self.work, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self.done

    def __exit__(self, *_):
        self.stop.set()
        self.thread.join()

    def done(self, source_id):
        with self.lock:
            self.waiting.add(source_id)

    def work(self):
        while not self.stop.wait(self.every):
            with self.lock:
                now, self.waiting = self.waiting, set()
            try:
                ok = not now or self.save(self.repo, only=now, limit=60) == 0
            except Exception as e:                                        # git or the connection: try again next time
                print(f"Saving on the way did not work ({e.__class__.__name__}). Trying again later.", flush=True)
                ok = False
            if not ok:
                with self.lock:
                    self.waiting |= now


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
