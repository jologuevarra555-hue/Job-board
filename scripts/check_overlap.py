"""Stop a stale save before two sessions silently change the same file.

One file is compared more finely: sources.json, the list of employers, which every chat adds to. Two saves may both
change it as long as they changed different employers; combine() then puts both together. It refuses (and the save is
held, as before) when both changed the same employer, when both added what looks like the same employer, or when a
version cannot be read. The full test suite still runs on the combined result.

    python3 scripts/check_overlap.py LEFT RIGHT          exit 1 when the two commits changed the same thing
    python3 scripts/check_overlap.py merge BASE OURS THEIRS    git's merge driver for sources.json (see safe-push.sh)
"""
import json
import re
import subprocess
import sys

EMPLOYERS = b"sources.json"


class Clash(Exception):
    pass


def git(*args):
    return subprocess.check_output(["git", *args])


def changed(base, tip):
    return set(git("diff", "--no-renames", "--name-only", "-z", base, tip).split(b"\0")) - {b""}


def _read(text):
    """(everything but the employers, {id: employer}) of one version of sources.json."""
    try:
        doc = json.loads(text)
        rows = doc.pop("sources")
        by_id = {r["id"]: r for r in rows}
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        raise Clash(f"a version of the employer list cannot be read ({e.__class__.__name__}: {e})")
    if len(by_id) != len(rows):
        raise Clash("a version of the employer list has the same id twice")
    return doc, by_id


def _pick(name, base, ours, theirs):
    """The side that changed; a Clash when both did, differently. None means "not there"."""
    if ours == theirs or theirs == base:
        return ours
    if ours == base:
        return theirs
    raise Clash(f"both changed {name}")


def combine(base, ours, theirs):
    """sources.json with the changes of both sides, as text. Raises Clash when they are not about different employers."""
    (b_doc, b), (o_doc, o), (t_doc, t) = _read(base), _read(ours), _read(theirs)
    doc = {}
    for k in [*o_doc, *(k for k in t_doc if k not in o_doc)]:
        value = _pick(f'"{k}"', b_doc.get(k), o_doc.get(k), t_doc.get(k))
        if value is not None:
            doc[k] = value
    order, before = list(o), None          # an employer only theirs has goes where they put it: after the same neighbour
    for i in t:
        if i not in o:
            order.insert(order.index(before) + 1 if before in order else len(order), i)
        before = i
    rows = [_pick(i, b.get(i), o.get(i), t.get(i)) for i in order]
    # the same employer added by two chats under two ids would be shown twice
    for field in ("company", "official_domain"):
        name = lambda r: str(r.get(field) or "").casefold().strip()
        new = {name(r): i for i, r in o.items() if i not in b and i not in t and name(r)}
        for i, r in t.items():
            if i not in b and i not in o and name(r) in new:
                raise Clash(f"both added {r.get(field)} ({new[name(r)]} and {i})")
    return json.dumps({**doc, "sources": [r for r in rows if r is not None]}, indent=2, ensure_ascii=False) + "\n"


def check(left, right):
    base = git("merge-base", left, right).decode().strip()
    shared = changed(base, left) & changed(base, right) & changed(left, right)
    # The build counter changes even when a save did not touch the app.
    if b"index.html" in shared and all(git("ls-tree", ref, "--", "index.html") for ref in (base, left)):
        def page(ref):
            data = git("show", ref + ":index.html")
            return re.sub(rb"(const APP_BUILD=|>Build )[0-9]+(?=;|</div>)", rb"\1#", data)
        if page(base) == page(left):
            shared.remove(b"index.html")
    why = {}
    if EMPLOYERS in shared:
        try:
            combine(*(git("show", f"{ref}:sources.json").decode("utf-8") for ref in (base, left, right)))
            shared.remove(EMPLOYERS)
        except (Clash, UnicodeDecodeError, subprocess.CalledProcessError) as e:
            why[EMPLOYERS] = f"  ({e})"
    if shared:
        print("STOP. Review concurrent edits before merging:", file=sys.stderr)
        for path in sorted(shared):
            print(" ", repr(path.decode(errors="replace")) + why.get(path, ""), file=sys.stderr)
        return 1
    return 0


def merge_driver(base, ours, theirs):
    """Called by git with three files: writes the combined list to `ours`. When it cannot, git's own merge marks the
    lines both changed, as for any other file."""
    try:
        text = combine(*(open(p, encoding="utf-8").read() for p in (base, ours, theirs)))
    except (Clash, UnicodeDecodeError) as e:
        print(f"sources.json: {e}", file=sys.stderr)
        return 1 if subprocess.call(["git", "merge-file", "-L", "ours", "-L", "base", "-L", "theirs",
                                     ours, base, theirs]) else 0
    with open(ours, "w", encoding="utf-8") as f:
        f.write(text)
    return 0


if __name__ == "__main__":
    if sys.argv[1:2] == ["merge"]:
        sys.exit(merge_driver(*sys.argv[2:]))
    sys.exit(check(*sys.argv[1:]))
