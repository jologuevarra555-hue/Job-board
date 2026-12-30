#!/usr/bin/env python3
"""Takes in the jobs that the owner's own computer collected (docs/SCRAPER_PLAN.md, step 5; workflow "Take in jobs").

  python scripts/take_in.py --look      is there a delivery that was not taken in yet? (writes found=true/false for the workflow)
  python scripts/take_in.py             puts it into data/; scripts/save_data.py then saves it as after any collection

The computer leaves its jobs in a small public project of their own, job-inbox. Its key opens that project only, so whoever has the
key can leave jobs there and nothing more. That is why nothing in a delivery is believed until it was checked here:
 * only the known files of employers that are in sources.json, switched on and not paused by the owner; ordinary JSON files, nothing else;
 * every file goes through storage.write_json_atomic, as a reader's own would (pages written to steer an AI are withheld);
 * an employer whose jobs somebody else saved meanwhile keeps THEIR version; the computer gets it back before its next round;
 * a delivery in which most jobs have disappeared is not taken in at all.
data/delivery.json says which delivery was taken in last. The computer waits for it before it begins afresh, and reads there which
employers the owner paused (JF_SOURCE_HOLDS). Its "versions" are for a delivery that was taken in late: by then the computer had begun
its next round from the version before it, so what is saved here is its own earlier work, and not somebody else's."""
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pipeline import cli, labour  # noqa: E402
from pipeline.fetch import utcnow  # noqa: E402
from pipeline.storage import read_json, write_json_atomic  # noqa: E402
from scripts import save_data  # noqa: E402

INBOX = "https://github.com/jologuevarra555-hue/job-inbox.git"
NOTE = "https://raw.githubusercontent.com/jologuevarra555-hue/job-inbox/main/delivery.json"
TAKEN = Path("data") / "delivery.json"
FILE = re.compile(r"data/raw/([a-z0-9][a-z0-9-]{0,39})/(postings|elsewhere|list)\.json")
TRIED, UNSAFE, EMPTY = "data/last_tried.json", "data/unsafe_sites.json", "data/empty_lists.json"
ID = re.compile(r"\d{8}T\d{6}")
DAY = re.compile(r"20\d\d-\d\d-\d\d[0-9T:+.Z-]{0,24}")
LARGEST = 95_000_000
MANY = 2_000              # from this many jobs on, losing more than half of them at once is taken for a fault


class NotTaken(Exception):
    pass


def output(**values):
    if path := os.environ.get("GITHUB_OUTPUT"):
        with open(path, "a") as f:
            f.writelines(f"{k}={v}\n" for k, v in values.items())


def number(note) -> str:
    n = note.get("id") if isinstance(note, dict) else None
    if not isinstance(n, str) or not ID.fullmatch(n):
        raise NotTaken("the delivery has no proper number")
    return n


def look(root=ROOT, ask=None) -> bool:
    try:
        note = json.loads(ask() if ask else urlopen(NOTE, timeout=30).read(50_000_000))
    except HTTPError as e:
        if e.code != 404:
            raise
        print("Nothing was delivered yet.")
        return False
    new = number(note) != (read_json(Path(root) / TAKEN, default=None) or {}).get("id")
    print(f"Delivery {number(note)}: {'not taken in yet' if new else 'already taken in'}.")
    return new


def listed(doc) -> int:
    return sum(1 for p in (doc or {}).get("postings", []) if isinstance(p, dict) and p.get("listed_now", True))


def wait(note):
    """One employer's line of data/empty_lists.json (pipeline/emptied.py), or None when it has another form."""
    if not isinstance(note, dict) or not DAY.fullmatch(str(note.get("since"))) or type(note.get("readings")) is not int:
        return None
    kept = {"since": note["since"], "readings": note["readings"]}
    if "closed" in note:
        if not DAY.fullmatch(str(note["closed"])) or type(note.get("jobs")) is not int:
            return None
        kept.update(closed=note["closed"], jobs=note["jobs"], sure=note.get("sure") is True)
    return kept


def short(blob) -> str:
    return (blob or "")[:12]


def blob_of(path: Path) -> str:
    """The name git gives to this file's content."""
    body = path.read_bytes()
    return hashlib.sha1(b"blob %d\0" % len(body) + body, usedforsecurity=False).hexdigest()


def files_of(box) -> dict:
    """{name: blob} of the plain files in the delivery. A link, a program or a file that is too large ends it."""
    found = {}
    for row in save_data.git(box, "ls-tree", "-r", "-l", "-z", "FETCH_HEAD", capture=True).stdout.split("\0"):
        if row:
            meta, _, name = row.partition("\t")
            mode, kind, blob, size = meta.split()
            if mode != "100644" or kind != "blob" or int(size) > LARGEST:
                raise NotTaken(f"{name[:80]!r} is not an ordinary file")
            found[name] = blob
    return found


def take(root=ROOT, inbox=INBOX, say=print) -> list:
    """Puts the delivery into data/. Returns the employers taken in."""
    root = Path(root)
    with tempfile.TemporaryDirectory() as box:
        save_data.git(box, "init", "-q", ".")
        save_data.git(box, "fetch", "-q", "--depth=1", "--no-tags", inbox, "main")
        there = files_of(box)

        def doc(name):
            try:
                value = json.loads(save_data.content(box, there[name]))
            except (KeyError, ValueError) as e:
                raise NotTaken(f"{name[:80]!r} cannot be read") from e
            if not isinstance(value, dict):
                raise NotTaken(f"{name[:80]!r} has another form than expected")
            return value

        note = doc("delivery.json")
        n, made_from = number(note), note.get("files")
        if not isinstance(made_from, dict) or set(made_from) != set(there) - {"delivery.json"}:
            raise NotTaken("its list of files does not fit the files")
        strange = [f for f in made_from if f not in (TRIED, UNSAFE, EMPTY) and not FILE.fullmatch(f)]
        if strange:
            raise NotTaken(f"unexpected file {strange[0][:80]!r}")

        ours = save_data.files_in(root, "HEAD")
        earlier = (read_json(root / TAKEN, default=None) or {}).get("versions") or {}

        def its_own(name) -> bool:
            """What is saved here is the version the computer began from, or what its deliveries since then made of that version."""
            line = earlier.get(name) or [None]
            return ours.get(name) == made_from[name] or (line[0] == short(made_from[name]) and short(ours.get(name)) in line)

        sources = cli.collection_sources(root)
        employers = {}
        for name in made_from:
            if m := FILE.fullmatch(name):
                employers.setdefault(m[1], []).append(name)
        ready, before, after = {}, 0, 0
        for sid, names in sorted(employers.items()):
            if sources.get(sid, {}).get("enabled", sid in sources) is False or sid not in sources:
                say(f"{sid}: left out (not in sources.json, switched off or paused)")
                continue
            if not all(its_own(f) for f in names):
                say(f"{sid}: somebody else saved a newer version meanwhile. Theirs is kept.")
                continue
            docs = {f: doc(f) for f in names}
            main = docs.get(f"data/raw/{sid}/postings.json")
            if main is not None:
                if main.get("source_id") != sid or not isinstance(main.get("postings"), list):
                    raise NotTaken(f"the jobs of {sid} have another form than expected")
                before += listed(read_json(root / f"data/raw/{sid}/postings.json", default=None))
                after += listed(main)
            ready[sid] = docs
        if before >= MANY and after < before / 2:
            raise NotTaken(f"it would leave {after} of {before} jobs: that looks like a fault of the collection")
        versions = {}

        def put(name, value):
            write_json_atomic(root / name, value)
            line = [short(made_from[name]), short(ours.get(name)), short(blob_of(root / name))]
            versions[name] = list(dict.fromkeys(line))

        for docs in ready.values():
            for name, value in docs.items():
                put(name, value)

        if TRIED in there:
            tried = {**cli.last_tried(root)}
            for sid, when in doc(TRIED).items():
                if sid in sources and isinstance(when, str) and DAY.fullmatch(when):
                    tried[sid] = max(when, tried.get(sid, ""))
            write_json_atomic(root / TRIED, dict(sorted(tried.items())))
        if UNSAFE in there:
            write_json_atomic(root / UNSAFE, {
                sid: {"why": " ".join(str(row.get("why")).split())[:300], "since": str(row.get("since"))[:10]}
                for sid, row in sorted(doc(UNSAFE).items()) if sid in sources and isinstance(row, dict)})
        if EMPTY in there and its_own(EMPTY):      # else a collection on GitHub counted meanwhile: its count stays
            lines = {sid: wait(line) for sid, line in sorted(doc(EMPTY).items()) if sid in sources}
            put(EMPTY, {sid: line for sid, line in lines.items() if line})
        holds = json.loads(os.environ.get("JF_SOURCE_HOLDS") or "[]")
        write_json_atomic(root / TAKEN, {"id": n, "made": str(note.get("made"))[:25], "taken": utcnow(), "holds": holds,
                                         "versions": versions})
    say(f"Delivery {n}: {len(ready)} employers taken in, {len(employers) - len(ready)} left out.")
    return sorted(ready)


def main(argv=None) -> int:
    try:
        if "--look" in (argv or sys.argv[1:]):
            output(found="true" if look() else "false")
            return 0
        take()
    except NotTaken as e:
        print(f"::error title=Delivery not taken in::{e}. The saved jobs stay as they are.")
        return 1
    print(f"Statistics Canada figures: {labour.update(if_due=True)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
