"""What the Improvement Manager remembers (docs/DEPARTMENTS.md, level 1). An ordinary program that counts; no AI is in it.

Everything is in one folder of the owner's computer (/work/learned; $JF_LEARNED for a test). Nowhere else does any of this do anything.
  attempts-<who>-2027-01.jsonl   one line for each try to read an employer. Each program writes only the files with its own name.
  learned-0007.json              one version of what follows from the tries: which method works where, how often an employer posts, what the
                                 owner approves. A version is never changed again. Only the searcher makes them.
  moves.jsonl                    which version is in force, and since when. Its last line counts, so going back is one new line.

A damaged file or a full disk never stops a collection: a broken line is skipped, a broken version makes room for the one before it, and
what cannot be written is not remembered. Never any text of a page: only our own words, names, addresses of sites and numbers."""
import json
import math
import os
import re
import threading
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

from . import failures, own_scraper
from .storage import write_bytes_atomic

WORK = Path("/work")                 # the only place of the scraper's box that can be written to
USUAL = "usual"
METHOD = re.compile(r"usual|usual address|sitemap|browser|slow|other hour|reader:[a-z0-9_]{1,40}")
RESULTS = ("good", "nothing", "failed")
WORDS = ("at", "who", "key", "site", "system", "method", "result", "cause")     # the text fields of an attempt
MONTHS = 6                           # attempts are kept this long
LARGEST = 30_000_000                 # bytes of one month of one program; then _shorten()
HALF = 30                            # days after which an attempt counts half
ENOUGH = {"site": 2, "system": 10, "cause": 10}       # tries of one method before it is judged
LEAD = 0.1                           # another method goes before the usual way only when it is more than this better
WEEKS = 8                            # how far back the rhythm looks
RHYTHM_DAYS = 7                      # it is counted again after so many days
FILLING = 14                         # days that a long list may take us to read for the first time (Shoppers Drug Mart: 3,400 jobs in four days)
NEVER = 10_000                       # days: "too long ago to count", also for a day that is still to come
CHOICES = 3                          # choices of the owner before they say something
KINDS = {"another name on the board": "job boards with another employer's name", "title": "finds with titles that do not look like jobs",
         "address": "pages whose address is not about work", "places": "finds with places that are not known in Canada",
         "person": "pages that describe a person", "its website moved": "employers whose website moved to another address"}
SAYS = {USUAL: "the usual way", "usual address": "more addresses to guess", "sitemap": "the sitemap", "browser": "the browser", "slow": "a slower pace",
        "other hour": "another time of day"}
_lock = threading.Lock()
_counted: dict = {}                  # file: (size, attempts in it)
_FILE = re.compile(r"attempts-([a-z]{1,20})-(\d{4})-(\d\d)\.jsonl")
_DAY = re.compile(r"\d{4}-\d\d-\d\dT")
_FIRST_SEEN = re.compile(rb'"first_seen": ?"(\d{4}-\d\d-\d\d)')      # inside a posting's text the quotes would be \", so this is the field itself


def folder() -> "Path | None":
    if said := os.environ.get("JF_LEARNED"):
        return Path(said)
    return WORK / "learned" if own_scraper.on() and WORK.is_dir() else None


def _place(where) -> "Path | None":
    return Path(where) if where else folder()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _when(at) -> str:
    """A time as we write it (in UTC, so that two can be compared as text). A day stays a day."""
    if at is None:
        return _now()
    if isinstance(at, date) and not isinstance(at, datetime):
        return at.isoformat()
    at = datetime.fromisoformat(at) if isinstance(at, str) else at
    return (at.astimezone(timezone.utc) if at.tzinfo else at.replace(tzinfo=timezone.utc)).isoformat(timespec="seconds")


def _line(text, most=300) -> str:
    return " ".join(str(text or "").split())[:most]


# ------------------------------------------------------------------ attempts
def note(who, key, site, system, method, result, cause="", jobs=0, seconds=0, at=None, where=None) -> bool:
    """Writes down one try. False when it was not written: no folder, no room, or a word that docs/DEPARTMENTS.md does not know."""
    where = _place(where)
    if where is None or not METHOD.fullmatch(str(method)) or result not in RESULTS:
        return False
    try:
        at = _when(at)
        row = {"at": at, "who": str(who), **{k: _line(v, 120) for k, v in (("key", key), ("site", site), ("system", system))}, "method": method, "result": result,
               "cause": _line(cause, 80), "jobs": int(jobs or 0), "seconds": round(float(seconds or 0), 1)}
        file = where / f"attempts-{who}-{at[:7]}.jsonl"
        if not _FILE.fullmatch(file.name):
            return False
        with _lock:
            if not file.exists():
                where.mkdir(parents=True, exist_ok=True)
                _forget(where, str(who), at[:7])
            elif file.stat().st_size > LARGEST:
                _shorten(file)
            _append(file, row)
        return True
    except (OSError, ValueError, TypeError, OverflowError):
        return False


def _append(file: Path, row: dict, sure=False) -> None:
    """One line, in one step. A line that was cut off earlier (no power, no room) does not spoil this one."""
    line = json.dumps(row, separators=(",", ":")).encode() + b"\n"
    with open(file, "a+b", buffering=0) as f:
        if f.seek(0, os.SEEK_END):
            f.seek(-1, os.SEEK_END)
            if f.read(1) != b"\n":
                line = b"\n" + line
        if f.write(line) != len(line):
            raise OSError("no room")
        if sure:
            os.fsync(f.fileno())


def _forget(where: Path, who: str, month: str) -> None:
    """A new month begins: this program's attempts of more than MONTHS months ago go. It is at most the month after the newest file, so that a computer whose
    clock is wrong for a moment does not forget everything."""
    mine = [(int(m[:4]) * 12 + int(m[5:]), file) for m, name, file in _files(where) if name == who]
    now = min([int(month[:4]) * 12 + int(month[5:]), *([max(n for n, _ in mine) + 1] if mine else [])])
    for n, file in mine:
        if n <= now - MONTHS:
            file.unlink(missing_ok=True)


def _shorten(file: Path) -> None:
    """The collector reads some employers 50 times a day. In a file that grew too large, the same outcome of the same method on one day becomes one line
    with "times": n. When that is not enough, the oldest lines go."""
    rows = {}
    for row in _lines(file):
        what = (row["at"][:10], *(row[k] for k in WORDS[2:]))
        times = _times(row) + (_times(rows.pop(what)) if what in rows else 0)
        rows[what] = {**row, "times": times}
    lines, size = [], 0
    for row in reversed(rows.values()):
        line = json.dumps(row, separators=(",", ":")).encode() + b"\n"
        size += len(line)
        if size > LARGEST * 2 / 3:
            break
        lines.append(line)
    write_bytes_atomic(file, b"".join(reversed(lines)))


def _times(row) -> int:
    n = row.get("times", 1)
    return n if isinstance(n, int) and not isinstance(n, bool) and n > 0 else 1


def _lines(file: Path):
    try:
        with open(file, "rb") as f:
            for raw in f:
                try:
                    row = json.loads(raw)
                except (ValueError, RecursionError):
                    continue
                if isinstance(row, dict) and all(isinstance(row.get(k), str) for k in WORDS) and _DAY.match(row["at"]) and row["result"] in RESULTS:
                    yield row
    except OSError:
        return


def _files(where: Path) -> list:
    """[(month, who, file)], the oldest month first."""
    try:
        return sorted((f"{m[2]}-{m[3]}", m[1], f) for f in where.iterdir() if (m := _FILE.fullmatch(f.name)))
    except OSError:
        return []


def attempts(where=None, since=None, who=None):
    """The saved attempts, month by month, each program's in the order they were made. since: a day or a time. who: only this program's.
    A line with "times": n stands for n tries."""
    where = _place(where)
    if where is None:
        return
    since = _when(since) if since else ""
    for month, name, file in _files(where):
        if (who is None or name == who) and month >= since[:7]:
            yield from (row for row in _lines(file) if row["at"] >= since)


def note_run(source, result, seconds) -> None:
    """One reading of a current employer, noted by pipeline/run.py. Only when the program says that it is the collector (JF_WHO=collector, set by
    jobs/collect.py of the scraper): the searcher's trials, a practice run and a chat read with the same function and are not counted here."""
    if os.environ.get("JF_WHO") != "collector" or folder() is None:
        return
    try:
        said = getattr(result, "status", "crashed")
        kind = {"ok": "good", "no_postings_found": "nothing"}.get(said, "failed")
        site = source.get("official_domain") or urlsplit(source.get("url") or "").hostname or ""
        note("collector", source["id"], site.lower().removeprefix("www."), source["adapter"], USUAL, kind,
             failures.cause(getattr(result, "message", "")) if kind == "failed" else "",
             sum(bool(p.get("listed_now", True)) for p in getattr(result, "postings", [])) if kind == "good" else 0, seconds)
    except Exception:                            # noqa: BLE001 - remembering never stops a collection
        pass


# ------------------------------------------------------------------ versions of what was learned
def _dict(x) -> dict:
    return x if isinstance(x, dict) else {}


def _number(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _whole(doc) -> dict:
    """What is usable of a version, always complete. Fields of other programs stay as they are."""
    doc = _dict(doc)
    choices = _dict(doc.get("choices"))
    return {**deepcopy(doc),
            **{k: doc[k] if isinstance(doc.get(k), int) and not isinstance(doc[k], bool) and doc[k] > 0 else 0 for k in ("version", "from")},
            **{k: doc[k] if isinstance(doc.get(k), str) else "" for k in ("day", "why", "rhythm_day")},
            "methods": {str(k): [m for m in v if isinstance(m, str) and METHOD.fullmatch(m)] for k, v in _dict(doc.get("methods")).items() if isinstance(v, list)},
            "kept": [deepcopy(k) for k in doc.get("kept") or [] if isinstance(k, dict) and METHOD.fullmatch(str(k.get("method")))] if isinstance(doc.get("kept"), list) else [],
            "rhythm": {str(k): v for k, v in _dict(doc.get("rhythm")).items() if _number(v) and v > 0},
            "choices": {part: {str(k): list(v) for k, v in _dict(choices.get(part)).items() if isinstance(v, (list, tuple)) and len(v) == 2 and all(map(_number, v))}
                        for part in ("flags", "systems")}}


def _version(where: Path, n: int) -> "dict | None":
    try:
        doc = json.loads((where / f"learned-{n:04d}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return None
    return {**_whole(doc), "version": n} if isinstance(doc, dict) else None


def _numbers(where: Path) -> list:
    try:
        return sorted(int(m[1]) for f in where.iterdir() if (m := re.fullmatch(r"learned-(\d{4,9})\.json", f.name)))
    except OSError:
        return []


def _moves(where: Path) -> list:
    """[{"at", "kind": "saved" | "undone" | "good", "version", "why"}], the oldest first."""
    out = []
    try:
        lines = (where / "moves.jsonl").read_bytes().splitlines()
    except OSError:
        return out
    for raw in lines:
        try:
            row = json.loads(raw)
        except (ValueError, RecursionError):
            continue
        if isinstance(row, dict) and row.get("kind") in ("saved", "undone", "good") and isinstance(row.get("version"), int) and isinstance(row.get("at"), str):
            out.append(row)
    return out


def versions(where=None) -> list:
    """Every version that can be read, the oldest first."""
    where = _place(where)
    return [] if where is None else [doc for n in _numbers(where) if (doc := _version(where, n))]


def load(where=None) -> dict:
    """What is learned now: {"version", "day", "why", "methods": {system, "site:<domain>" or "cause:<cause>": [method, the best first]}, "kept": [methods that won
    an experiment: {"cause", "system", "method", "since"}], "rhythm": {source id: new jobs a week}, "choices": {"flags": {kind: [approved, rejected]}, "systems": {..}}}.
    Version 0 is "nothing learned": everything goes the usual way."""
    where = _place(where)
    if where is None:
        return _whole({})
    numbers = _numbers(where)
    now = next((m["version"] for m in reversed(_moves(where)) if m["kind"] != "good"), numbers[-1] if numbers else 0)
    for n in reversed([n for n in numbers if n <= now]):           # the one in force, or the nearest before it that can be read
        if doc := _version(where, n):
            return doc
    return _whole({})


def _content(doc) -> dict:
    return {k: v for k, v in doc.items() if k not in ("version", "from", "day", "why", "rhythm_day")}


def save(new, why, where=None) -> int:
    """Puts what was learned in force as a new version and returns its number. Without a change, or when it cannot be written, the number in force stays.
    What was built on a version that the owner has undone in the meantime is not saved either: begin again from load()."""
    where = _place(where)
    if where is None:
        return 0
    with _lock:
        now, new = load(where), _whole(new)
        if _content(new) == _content(now) or new["version"] > now["version"]:
            return now["version"]
        n = max([now["version"], *_numbers(where), *(m["version"] for m in _moves(where))]) + 1      # never the number of one whose file was lost
        file = where / f"learned-{n:04d}.json"
        try:
            doc = {**new, "version": n, "from": now["version"], "day": _now()[:10], "why": _line(why)}
            text = json.dumps(doc, indent=1, ensure_ascii=True, sort_keys=True) + "\n"
            where.mkdir(parents=True, exist_ok=True)
            f = open(file, "x", encoding="utf-8")                  # "x": an older version is never written over
        except (OSError, ValueError, TypeError, RecursionError):
            return now["version"]
        try:
            with f:
                f.write(text)
                f.flush()
                os.fsync(f.fileno())
            _append(where / "moves.jsonl", {"at": _now(), "kind": "saved", "version": n, "why": doc["why"]}, sure=True)      # only now it counts
            return n
        except OSError:                                            # no room: as if it was never there
            try:
                file.unlink(missing_ok=True)
            except OSError:
                pass
            return now["version"]


def undo(where=None, to=None) -> int:
    """Back to the version that was in force before this one was made, or to number "to" (0: nothing learned). Returns the number in force now.
    All versions stay, so "to" can also go forward again. What was undone is not learned again from the same attempts (study)."""
    where = _place(where)
    if where is None:
        return 0
    with _lock:
        now = load(where)
        if to is None:
            to = now["from"]
            while to > 0 and not _version(where, to):              # damaged: the one before it
                to -= 1
        if to == now["version"] or to < 0 or (to and not _version(where, to)):
            return now["version"]
        try:
            _append(where / "moves.jsonl", {"at": _now(), "kind": "undone", "version": to, "why": f"went back from version {now['version']}"}, sure=True)
            return to
        except OSError:
            return now["version"]


def mark_good(where=None) -> int:
    """Notes that the version in force works well, so that there is something to go back to."""
    where = _place(where)
    if where is None:
        return 0
    with _lock:
        n = load(where)["version"]
        if n != last_good(where):
            try:
                _append(where / "moves.jsonl", {"at": _now(), "kind": "good", "version": n, "why": "results are good"}, sure=True)
            except OSError:
                pass
        return n


def last_good(where=None) -> int:
    """The version that was marked as good last and can still be read. 0, the usual way, when there is none."""
    where = _place(where)
    return 0 if where is None else next((m["version"] for m in reversed(_moves(where)) if m["kind"] == "good" and (not m["version"] or _version(where, m["version"]))), 0)


# ------------------------------------------------------------------ using it
def best_methods(learned, system="", site="", cause="") -> list:
    """Which methods to try, in this order: the site's own, then what won an experiment for this cause and hiring system, then the system's, then the
    cause's, then "usual". A system or cause of which only "usual" is known says nothing and is passed over."""
    learned = _dict(learned)
    methods = _dict(learned.get("methods"))
    won = [k["method"] for k in learned.get("kept") or [] if (k.get("cause") or "") in ("", cause) and (k.get("system") or "") in ("", system)]
    shared = [m for name in (system, f"cause:{cause}") if methods.get(name) != [USUAL] for m in methods.get(name) or []]
    return list(dict.fromkeys([*(methods.get(f"site:{site}") or []), *won, *shared, USUAL]))


def study(where=None, root=None, today=None) -> dict:
    """What follows from the attempts, the jobs' dates and the owner's choices: a new "learned" for save(new, new["why"]). Nothing is written here.

    Methods. Three kinds of groups: a hiring system, a site ("site:<domain>"), and a cause ("cause:<cause>": the tries right after a failure for that cause).
      * An attempt counts 1 today, a half after HALF (30) days, a quarter after 60. share = the good ones / all of them.
      * A method is judged after 2 tries at one site, 10 in a system or after a cause. One that was never good there is left out.
      * The best share goes first (to the nearest 5%), but another method goes before "usual" only when it is more than 10% better.
      * A group without a method that can be judged keeps the list it had. After an undo only attempts made since then count.
      * A site whose list is just "usual" is only kept when its system would begin with something else.
    Rhythm. New jobs a week of each employer: those first seen in the last 8 weeks, but not in the first FILLING (14) days after we began to read it: what was
      there already is no news. Counted once a week (not in the week after an undo), from root's data/raw or, in the scraper's box, from the collector's copy.
    Choices. How often the owner approved and rejected finds with each kind of flag and each hiring system (root's discover/owner_choices.json). Always read afresh.
    "kept" belongs to the experiments and stays as it is."""
    where = _place(where)
    old = load(where)
    if where is None:
        return old
    today = today or datetime.now(timezone.utc).date()
    new = deepcopy(old)
    undone = last = ""
    for m in _moves(where):                      # an undo that was written while the clock was wrong counts from the move before it
        last = max(last, m["at"]) if _DAY.match(m["at"]) and _age(m["at"], today) < NEVER else last
        undone = last if m["kind"] == "undone" else undone
    new["methods"], tries = _study_methods(where, old, today, undone)
    if (not old["rhythm"] or _age(old["rhythm_day"], today) >= RHYTHM_DAYS) and (not undone or _age(undone, today) >= RHYTHM_DAYS):
        if (rhythm := _rhythm(where, root, today)) is not None:
            new["rhythm"], new["rhythm_day"] = rhythm, today.isoformat()
    if (choices := _choices(root)) is not None:
        new["choices"] = choices
    new["why"] = _difference(old, new, tries)
    return new


def _age(day, today) -> int:
    """Days since then. A day after tomorrow was written while the clock was wrong."""
    try:
        days = (today - date.fromisoformat(day[:10])).days
    except ValueError:
        return NEVER
    return max(0, days) if days >= -1 else NEVER


def _study_methods(where: Path, old: dict, today, undone: str) -> tuple:
    """(the lists of methods, how many attempts they come from)"""
    groups, failed, system_of, weights, tries = {}, {}, {}, {}, 0
    for a in attempts(where, since=undone or None):
        day, times, employer = a["at"][:10], _times(a), (a["who"], a["key"])
        if day not in weights:
            weights[day] = 0.5 ** (_age(day, today) / HALF)
        names = [(f"site:{a['site']}", a["site"]), (a["system"], a["system"]), (f"cause:{failed.get(employer)}", failed.get(employer))]
        for name in (name for name, known in names if known):
            good, every, n = groups.setdefault(name, {}).get(a["method"], (0, 0, 0))
            groups[name][a["method"]] = (good + weights[day] * times * (a["result"] == "good"), every + weights[day] * times, n + times)
        failed[employer] = a["cause"] if a["result"] != "good" else ""
        system_of[a["site"]] = a["system"]
        tries += times
    methods = dict(old["methods"])
    for name in sorted(groups, key=lambda name: name.startswith("site:")):        # the sites last: they are held against their system
        kind = name.split(":")[0] if name.startswith(("site:", "cause:")) else "system"
        judged = {m: round(good / every * 20) / 20 for m, (good, every, n) in groups[name].items() if n >= ENOUGH[kind] and every}
        if not judged:
            continue
        best = sorted((m for m, share in judged.items() if share), key=lambda m: (-round(judged[m] + LEAD * (m == USUAL), 2), m != USUAL, m))
        others = {**old, "methods": {k: v for k, v in methods.items() if k != name}}
        if not best or (kind == "site" and best == [USUAL] and best_methods(others, system_of[name[5:]])[0] == USUAL):
            methods.pop(name, None)
        else:
            methods[name] = best
    return methods, tries


def _rhythm(where: Path, root, today) -> "dict | None":
    places = [*([Path(root) / "data" / "raw"] if root else []), where.parent / "live" / "data" / "raw"]      # the last: jobs/collect.py of the scraper
    raw = next((p for p in places if p.is_dir()), None)
    if raw is None:
        return None
    out = {}
    for file in sorted(raw.glob("*/postings.json")):
        try:
            days = [date.fromisoformat(d.decode()) for d in _FIRST_SEEN.findall(file.read_bytes())]      # not parsed: together they are 1 GB
        except (OSError, ValueError):
            continue
        since = max(min(days, default=today) + timedelta(FILLING), today - timedelta(weeks=WEEKS))
        weeks = (today - since).days / 7
        if weeks >= 1 and (new := sum(since < d <= today for d in days)):
            out[file.parent.name] = round(new / weeks, 1) or 0.1
    return out


def flag_kind(flag) -> str:
    """ "title: Join Our Team" -> "title", "its website moved from a.ca to b.ca" -> "its website moved" """
    return _line(re.split(r":| from ", str(flag))[0], 60)


def _choices(root) -> "dict | None":
    try:
        said = json.loads((Path(root) / "discover" / "owner_choices.json").read_text(encoding="utf-8")) if root else None
    except (OSError, ValueError, RecursionError):
        return None
    if not isinstance(said, dict):
        return None
    out = {"flags": {}, "systems": {}}
    for c in said.values():
        if not isinstance(c, dict) or c.get("choice") not in ("approve", "reject"):       # "same" is about a website, not about the find
            continue
        flags = {flag_kind(f) for f in c["flags"] if isinstance(f, str)} if isinstance(c.get("flags"), list) else set()
        for part, names in (("flags", flags), ("systems", {_line(c["system"], 60)} if isinstance(c.get("system"), str) else set())):
            for name in names - {""}:
                out[part].setdefault(name, [0, 0])[c["choice"] == "reject"] += 1
    return out


def plain(method) -> str:
    """A method in plain English."""
    return SAYS.get(method) or f"the reader for {str(method).removeprefix('reader:')}"


def _difference(old, new, tries) -> str:
    """Why there is a new version, in plain English."""
    was, now = old["methods"], new["methods"]
    changed = {k for k in {*was, *now} if was.get(k) != now.get(k)}
    first = sorted(k for k in changed if not k.startswith("site:") and k in now and now[k][0] != (was.get(k) or [USUAL])[0])[:3]
    parts = [f"{plain(now[k][0])} works best " + (f"after \"{k[6:]}\"" if k.startswith("cause:") else f"for {k}") for k in first]
    if rest := len(changed) - len(first):
        parts.append(f"a new order of methods in {rest:,} case{'s' if rest > 1 else ''}")
    if old["rhythm"] != new["rhythm"]:
        parts.append(f"how often {len(new['rhythm']):,} employers post jobs")
    if old["choices"] != new["choices"]:
        parts.append(f"your choices about {sum(map(sum, new['choices']['systems'].values())):,} employers")
    return f"From {tries:,} attempts: " + "; ".join(parts) + "." if parts else ""


def _liking(counts) -> float:
    """-1 (always rejected) to 1 (always approved); 0 when the owner chose too seldom to tell."""
    yes, no = counts or (0, 0)
    return (yes - no) / (yes + no) if yes + no >= CHOICES else 0.0


def _seen_in(row) -> tuple:
    """(hiring system, kinds of flags) of a found employer: a row of found.json."""
    row = _dict(row)
    system = row.get("system") or _dict(row.get("entry")).get("adapter") or _dict(row.get("settings")).get("adapter") or ""
    flags = _dict(row.get("trial")).get("flags")
    return system if isinstance(system, str) else "", list(dict.fromkeys(flag_kind(f) for f in flags if isinstance(f, str))) if isinstance(flags, list) else []


def rank(row, learned) -> float:
    """The order in which found employers are shown to the owner, higher first: 3 for a clean trial (1 for one with something to look at), up to 2 for its jobs
    (10 jobs: 1, 100: 2), up to 1 more or less for how the owner decided about its hiring system, and the same for its worst flag."""
    (system, flags), choices = _seen_in(row), _dict(_dict(learned).get("choices"))
    jobs = _dict(_dict(row).get("trial")).get("jobs")
    score = {"ready": 1 if flags else 3, "read": 1}.get(str(_dict(row).get("status")), 0) + min(2.0, math.log10(1 + max(0, jobs)) if _number(jobs) else 0)
    score += _liking(_dict(choices.get("systems")).get(system))
    return round(score + min((_liking(_dict(choices.get("flags")).get(f)) for f in flags), default=0), 3)


def warnings(row, learned) -> list:
    """What the owner's own choices say against a found employer, in plain English."""
    (system, flags), choices = _seen_in(row), _dict(_dict(learned).get("choices"))
    asked = [(_dict(choices.get("flags")).get(f), KINDS.get(f) or f'finds marked "{f}"') for f in flags]
    asked.append((_dict(choices.get("systems")).get(system), f"employers that use {system}"))
    return [f"You usually reject {what} ({counts[1]} of {sum(counts)})." for counts, what in asked if _liking(counts) <= -1 / 3]


def _count(file: Path) -> int:
    """How many attempts a file holds. Asked for after every 25 employers, so what was counted is remembered."""
    try:
        size = file.stat().st_size
        if _counted.get(file, (None, 0))[0] != size:
            body = file.read_bytes()
            _counted[file] = size, body.count(b"\n") + sum(int(n) - 1 for n in re.findall(rb'"times":(\d{1,9})', body))
        return _counted[file][1]
    except OSError:
        return 0


def summary(where=None) -> dict:
    """The block "learned" of found.json: {"version", "good", "attempts": {who: n}, "best": {system: method}, "last": [{"version", "day", "why"}], the newest first}."""
    where = _place(where)
    now, tries, last = load(where), {}, []
    if where is not None:
        for _, who, file in _files(where):
            tries[who] = tries.get(who, 0) + _count(file)
        last = [{"version": m["version"], "day": m["at"][:10], "why": _line(m.get("why"))} for m in reversed(_moves(where)) if m["kind"] != "good"][:10]
    return {"version": now["version"], "good": last_good(where), "attempts": tries,
            "best": {k: v[0] for k, v in sorted(now["methods"].items()) if v and not k.startswith(("site:", "cause:"))}, "last": last}
