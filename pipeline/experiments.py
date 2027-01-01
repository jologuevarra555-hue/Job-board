"""The Improvement Manager, level 2: trying another way, and measuring whether it is better (owner's plan, 2026-12-31; docs/DEPARTMENTS.md).
An ordinary program that counts; no AI is in it. scripts/look_up.py asks it three things:

 1. plan() and settle(): which method the next look at one employer uses. After 2 failures with one method (limits.json: after_failures) another
    approved one, the best known first, and never one that failed for this employer already. After 5 different ones (give_up_after) it stops: the employer
    goes on the list "needs new code" and is looked at every 60 days, or when the searcher (LOOK) or the scraper knows more than it did.
 2. Desk.share(): one experiment at a time, for the cause that stops the most employers. A small group of them is read twice, the old way and a new way, in
    mixed order. The new way is kept (pipeline/learned.py, "kept") only if it finds more correct jobs, at 3 more employers, and has no more errors. Otherwise
    nothing changes, and it is not tried again for that cause for 90 days. Desk.crew() compares two numbers of workers the same way, within the owner's limits.
 3. Desk.judge(): the guard. When results suddenly get worse, what was learned goes back to the last good version and experiments wait.

Everything is remembered in experiments.json in the folder of what was learned, after each employer, so an experiment goes on where the last turn stopped.
This program changes nothing but that file and, through learned.save() and learned.undo(), what was learned. Never the owner's limits, lists or checks."""
import json
import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

from . import failures
from .storage import write_json_atomic

try:
    from . import learned
except Exception:                # noqa: BLE001 - what was learned is a help, never a condition
    learned = None

USUAL, OTHER_HOUR = "usual", "other hour"
FOUND = ("ready", "empty", "read")
NO_PAGE = "no careers page"
NEW_FORM = "its job list has another form"
QUIET = "no jobs on its careers page"            # mostly true: nothing is open. Only an experiment can tell whether we overlook them
CUT = "no connection"
OFFLINE = (failures.LOOKUP, "our own fault")     # say nothing about the employer's website or the method
READERS = ("reader:schema_jobs", "reader:wp_job_feed")      # can try a page for which the usual look found no settings. The others could only repeat it
# The approved methods that may help after a failure, the cheapest and likeliest first. A cause that is not here is no matter of method: a broken certificate,
# a dangerous site, a website that is gone or moved.
WAYS = {
    "robot check": ("browser", "slow", OTHER_HOUR, "sitemap", "usual address"),
    "refused us": ("browser", "slow", OTHER_HOUR, "sitemap", "usual address"),
    "too many requests": ("slow", OTHER_HOUR),
    "page not there": ("sitemap", "usual address", "browser", OTHER_HOUR),
    "the site has a fault": (OTHER_HOUR, "slow", "browser", "sitemap", "usual address"),
    "no connection": (OTHER_HOUR, "slow", "browser", "usual address", "sitemap"),
    "not a web page": ("browser", "sitemap", "usual address", OTHER_HOUR),
    "something else": ("browser", "slow", "sitemap", "usual address", OTHER_HOUR),
    "somebody else's job list": ("sitemap", "usual address", *READERS),
    NEW_FORM: ("browser", "sitemap", "usual address", *READERS),
    NO_PAGE: ("sitemap", "usual address", "browser"),
    QUIET: ("browser", "sitemap", "usual address", *READERS),
}
NOT_TESTED = ("too many requests",)      # two looks in a row at a site that just asked for fewer are a burden, and no fair comparison
FINDS_THE_PAGE = ("sitemap", "usual address")      # the usual way goes on from the page they found ("at")
BY_SYSTEM = ("somebody else's job list", NEW_FORM)       # here the hiring system makes the difference
SAYS = {USUAL: "the usual way", "usual address": "more addresses to guess", "sitemap": "the site's own list of pages first", "browser": "the browser first",
        "slow": "a slower pace", OTHER_HOUR: "another time of the day"}

STOPPED = 60                 # days until an employer is looked at again when every method failed
NO_METHOD = 30               # the same when it failed twice and no other method can help
HOURS_APART = 5              # an hour of the day this far from every failure counts as another time

AGAIN_AFTER = 90             # days until the same method is tried again for the same cause
SMALLEST = 4                 # employers, at least, for a fair comparison
AHEAD = 3                    # the new way must be better at so many more employers than it is worse: one lucky employer proves nothing
SETTLED = 2                  # days that a winner must have been in use before a version with it counts as good
NO_ANSWER = 3                # times that an employer may give no answer before the experiment goes on without it
DOUBTS = ("title:", "places:", "address:", "another name")       # what new_sites.verdict() says of jobs that may not be real ones
BLOCK = 48                   # employers looked at with one number of workers before the other number has its turn
ORDER = ("old", "new", "new", "old", "old", "new")               # so that neither gets only the easy ones at the beginning

ENOUGH = 50                  # employers that could be read before, needed to say whether results are normal
WORSE = 0.20                 # so many fewer than normal, as a share of them, is suddenly worse
NORMAL = 10                  # good rounds that say what is normal
CALM = 7                     # days of normal results that end a pause
DONE = 60                    # finished experiments remembered


# ------------------------------------------------------------------ one employer
def cause_of(row) -> str:
    """Why this employer has no readable jobs, in the words of pipeline/failures.py where there is one. "" when it has, or when its website is gone or moved."""
    status = (row or {}).get("status")
    if status in ("failed", "crashed"):
        return row.get("cause") or "something else"
    if status == NO_PAGE:
        return NO_PAGE
    if status == "watch":
        return NEW_FORM if row.get("systems") or (row.get("trial") or {}).get("listed") else QUIET
    return ""


def system_of(row) -> str:
    """Its reader, else the hiring system its careers page names, "" when unknown."""
    row = row or {}
    named = [s for s in row.get("systems") or [] if s not in ("no_reader", "schema_jobposting")]
    return row.get("system") or (row.get("entry") or {}).get("adapter") or (named or row.get("systems") or [""])[0]


def kind(row) -> tuple:
    """(cause, hiring system) as employers are counted together. The system only where it matters."""
    cause = cause_of(row)
    return cause, system_of(row) if cause in BY_SYSTEM else ""


def result_of(row) -> str:
    """The word for an attempt: "good" (jobs, or a list that is really empty), "nothing" or "failed"."""
    return "good" if row["status"] in FOUND else "failed" if row["status"] in ("failed", "crashed", "unsure", "no website") else "nothing"


def ways(row, look, sight=0) -> dict:
    """{method: failures} of this employer. Those of an older searcher or scraper do not count: they knew less."""
    if not row or not cause_of(row) or row.get("look", 1) != look or row.get("sight", 0) != sight:
        return {}
    said = row.get("ways")
    return {m: n for m, n in said.items() if isinstance(n, int)} if isinstance(said, dict) and said else {USUAL: 1}


def another_hour(row, hour) -> bool:
    """Whether this hour of the day is far from those at which it failed."""
    return hour is None or all(min((hour - h) % 24, (h - hour) % 24) >= HOURS_APART for h in row.get("hours") or [])


def _best(know, system, site, cause) -> list:
    try:
        return learned.best_methods(know, system, site, cause)
    except Exception:            # noqa: BLE001 - without it, in the order of WAYS
        return []


def kept(know, cause, system) -> list:
    """The methods that won an experiment for this cause (and this hiring system)."""
    rows = know.get("kept") if isinstance(know, dict) else None
    return [k["method"] for k in rows if k.get("cause") == cause and (k.get("system") or "") in ("", system)] if isinstance(rows, list) else []


def options(row, know=None) -> list:
    """The approved methods for what is wrong here, the best first. Not the reader that failed already."""
    cause, system = cause_of(row), system_of(row)
    if cause not in WAYS:
        return []
    able = [m for m in (USUAL, *WAYS[cause]) if m != f"reader:{system}"]
    return list(dict.fromkeys([*(m for m in _best(know, system, row.get("domain") or "", cause) if m in able and m != USUAL), *able]))


def plan(row, *, look, sight=0, know=None, rules=None, hour=None) -> tuple:
    """(the method of the next look, days until then, or None: as long as usual). rules: limits()["experiments"]."""
    regular = (row or {}).get("method") or USUAL
    done = ways(row, look, sight)
    if not done or not rules or not rules["on"]:
        return regular, None
    cause = cause_of(row)
    if won := [m for m in kept(know, *kind(row)) if m not in done and m in WAYS.get(cause, ())]:      # proven to help: no need to fail twice first
        return won[0], 1
    if cause == QUIET:
        return regular, None
    if cause not in WAYS:
        return regular, NO_METHOD if cause not in OFFLINE and max(done.values()) >= rules["after_failures"] else None
    left = [m for m in options(row, know) if m not in done]
    now = [m for m in left if m != OTHER_HOUR or another_hour(row, hour)] or left
    if row.get("stopped"):
        return (now or [regular])[0], STOPPED
    if len(done) == 1 and max(done.values()) < rules["after_failures"]:
        return next(iter(done)), None
    return (now[0], 1) if now else (regular, None)


def _worth(row) -> int:
    """How much a look showed; less is more."""
    status = row["status"]
    if status == "watch":
        return 3 if cause_of(row) == NEW_FORM else 4
    return {**dict.fromkeys((*FOUND, "already on"), 0), "old": 1, "abroad": 1, "unsure": 2, NO_PAGE: 5, "no website": 7}.get(status, 6)


def settle(old, new, method, *, rules=None, hour=None, know=None) -> dict:
    """What is known of the employer after this look. new has its "day", "look" and "sight" already. What another method than its regular one showed only
    replaces what was known when it is better; the failure is counted either way."""
    old = old or {}
    before = ways(old, new.get("look", 1), new.get("sight", 0))
    trying = bool(old) and method != (old.get("method") or USUAL)
    if trying and _worth(new) >= _worth(old):
        row = {**old, **{k: new[k] for k in ("day", "look", "sight") if k in new}}
    else:
        row = dict(new)
        if cause_of(row) in ("", QUIET, NEW_FORM):              # this method led to its careers page
            if method in ("sitemap", "usual address") and row.get("url"):
                row["at"] = row["url"]                          # from now on the usual way begins there, without all the guessing
            elif method not in (USUAL, OTHER_HOUR):
                row["method"] = method
            elif old.get("at"):
                row["at"] = old["at"]
        if not trying and _group(old) != _group(row):           # something else is wrong now: that is a first failure
            before = {}
    for k in ("ways", "hours", "stopped"):
        row.pop(k, None)
    cause, failed = cause_of(row), new["status"] in ("failed", "crashed")
    if not cause:
        return row
    done = before if new.get("cause") in OFFLINE else {**before, method: before.get(method, 0) + 1}
    hours = {*(old.get("hours") or [] if before else []), *([hour] if failed and hour is not None else [])}
    row |= {"ways": done} if done else {}
    row |= {"hours": sorted(hours)} if hours else {}
    if rules and rules["on"] and done and cause in WAYS and cause != QUIET and (len(done) >= rules["give_up_after"] or not set(options(row, know)) - set(done)):
        row["stopped"] = old.get("stopped") or new.get("day")
    return row


def _group(row) -> str:
    status = row.get("status")
    return "failed" if status in ("failed", "crashed") else status or ""


def needs_code(folder, state=None, here=None, rules=None) -> list:
    """The block "needs_code": the employers for which so many different methods failed that only new code can help, those with the same trouble together.
    Employers without a careers page are not among them: there may be nothing to read. state, here: what the searcher knows
    (its state.json in `folder` otherwise) and the keys of those who are still on the lists."""
    if state is None:
        try:
            state = json.loads((Path(folder) / "state.json").read_text(encoding="utf-8"))
        except (OSError, ValueError, RecursionError):
            return []
    most, groups = (rules or {}).get("give_up_after", 5), {}
    for key, row in state.items() if isinstance(state, dict) else ():
        if not isinstance(row, dict) or not row.get("stopped") or not isinstance(row.get("ways"), dict) or (here is not None and key not in here):
            continue
        if cause_of(row) == NO_PAGE or len(row["ways"]) < min(most, len(options(row))):       # for some causes there are fewer methods
            continue
        groups.setdefault(kind(row), []).append({"key": key, **{k: row.get(k) or "" for k in ("name", "domain", "url")}, "tried": list(row["ways"])})
    return [{"cause": cause, "system": system, "employers": len(rows), "examples": rows[:5]}
            for (cause, system), rows in sorted(groups.items(), key=lambda g: (-len(g[1]), g[0]))][:40]


# ------------------------------------------------------------------ what an experiment counts
def score(row) -> tuple:
    """(correct jobs, errors) of one look. Correct: jobs in Canada that new_sites.verdict() counted and has no doubt about. An error: the look failed, or what it
    found does not look like jobs."""
    said = row.get("trial") or {}
    flags = [f for f in said.get("flags") or [] if f.startswith(DOUBTS)]
    titles = sum(f.startswith("title:") for f in flags)
    jobs = (said.get("jobs") or 0) if row["status"] in FOUND else 0
    jobs = 0 if len(flags) > titles or titles >= 8 or 2 * titles >= jobs else jobs - titles       # 8: the list of doubts is full
    return jobs, int(row["status"] in ("failed", "crashed") or bool(flags))


def _say(method) -> str:
    return SAYS.get(method) or (f"the reader {method[7:]}" if method.startswith("reader:") else method)


def _days(day, today) -> int:
    try:
        return (today - date.fromisoformat(day)).days
    except (TypeError, ValueError):
        return 10_000


def totals(exp) -> dict:
    """{"old": {"jobs", "errors"}, "new": {...}} so far, of the employers that were read both ways."""
    if exp["kind"] == "workers":
        out = {}
        for side in ("old", "new"):
            n, errors, seconds = (sum(b[i] for b in exp["blocks"][side]) for i in range(3))
            out[side] = {"employers": n, "errors": errors, "an_hour": round(n * 3600 / seconds) if seconds else 0}
        return out
    return {side: {"jobs": sum(pair[side][0] for pair in exp["looked"].values()), "errors": sum(pair[side][1] for pair in exp["looked"].values())} for side in ("old", "new")}


def shown(exp) -> dict:
    """An experiment as found.json tells it: numbers and our own words, no employer's name."""
    after = f"after \"{exp['cause']}\"" + (f" ({exp['system']})" if exp["system"] else "")
    what = f"{exp['method']} instead of {exp['against']}" if exp["kind"] == "workers" else f"{_say(exp['method'])} instead of {_say(exp['against'])}, {after}"
    return {"what": what[:1].upper() + what[1:], **{k: exp.get(k) or "" for k in ("kind", "cause", "system", "method", "against", "begun", "ended", "result", "why")},
            "employers": len(exp.get("employers") or []), "looked": len(exp.get("looked") or {}), **totals(exp)}


# ------------------------------------------------------------------ the notes
FILE = "experiments.json"
SORTS = {"found": "had jobs", "read": "could be read but had none"}       # of employers; each has its own normal share


def _numbers(x, n) -> bool:
    return isinstance(x, list) and len(x) == n and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in x)


def _whole(exp) -> bool:
    try:
        good = exp["kind"] in ("method", "workers") and all(isinstance(exp[k], str) for k in ("cause", "system", "method", "against", "begun"))
        if exp["kind"] == "workers":
            return good and all(_numbers(b, 3) for side in ("old", "new") for b in exp["blocks"][side]) and type(exp["few"]) is type(exp["many"]) is int
        return good and isinstance(exp["employers"], list) and all(type(n) is int for n in (*exp["void"].values(), exp.get("stops", 0))) and \
            all(_numbers(pair[side], 2) for pair in exp["looked"].values() for side in ("old", "new"))
    except (KeyError, TypeError, AttributeError):
        return False


def _window(w=None) -> dict:
    """Ordinary looks at employers that could be read the last time: [how many, how many of them now]. cut: no connection. silent: no answer at all."""
    w = w if isinstance(w, dict) else {}
    return {**{k: list(w[k]) if _numbers(w.get(k), 2) else [0, 0] for k in SORTS}, **{k: w[k] if type(w.get(k)) is int else 0 for k in ("cut", "silent")}}


def _book(said=None) -> dict:
    """studied, since, calm: days. window: since the last judgement. normal: the last good rounds of each sort. low: a first round that was too bad to be normal."""
    said = said or {}
    normal, low = (said[k] if isinstance(said.get(k), dict) else {} for k in ("normal", "low"))
    return {**{k: said[k] if isinstance(said.get(k), str) else "" for k in ("studied", "paused", "since", "calm")}, "window": _window(said.get("window")),
            "normal": {k: [r for r in normal[k] if _numbers(r, 2) and r[0] > 0][-NORMAL:] if isinstance(normal.get(k), list) else [] for k in SORTS},
            "low": {k: low[k] for k in SORTS if _numbers(low.get(k), 2)},
            "now": said["now"] if _whole(said.get("now")) else None,
            "done": [e for e in said["done"] if _whole(e)][:DONE] if isinstance(said.get("done"), list) else []}


def read(where) -> dict:
    """The notes, always complete. When they are damaged nobody knows whether a pause was on, so a pause begins: that is the safe side."""
    said = {}
    try:
        said = json.loads((Path(where) / FILE).read_text(encoding="utf-8"))
        if not isinstance(said, dict):
            raise ValueError("another form")
    except FileNotFoundError:
        pass
    except (OSError, ValueError, RecursionError):
        said = {"paused": "The notes about the experiments were damaged and begin anew.", "since": date.today().isoformat()}
    return _book(said)


def summary(folder=None) -> dict:
    """The block "experiments". folder: of what was learned (learned.folder() otherwise)."""
    if folder is None and learned is not None:
        folder = learned.folder()
    if folder is None:
        return {"paused": "", "now": [], "done": []}
    book = read(folder)
    note = " ".join(f"Of {n} employers that {SORTS[k]} at the look before, only {good} still did. That is too few to call normal, so somebody should have a look."
                    for k, (n, good) in book["low"].items())
    return {"paused": book["paused"], **({"note": note} if note else {}), "now": [shown(book["now"])] if book["now"] else [], "done": [shown(e) for e in book["done"][:20]]}


class Desk:
    """The manager at work during one turn of the searcher. where: the folder of what was learned. Without one nothing is remembered, so nothing is tried."""

    def __init__(self, where, rules, *, today=None, say=print, clock=time.monotonic):
        self.where, self.rules, self.today, self.say, self.clock = where, rules, today or date.today(), say, clock
        self.lock, self.know = threading.RLock(), {}
        self.book = read(where) if where else _book()
        self.reload()

    def reload(self) -> None:
        try:
            self.know = learned.load(where=self.where) if self.where else {}
        except Exception as e:   # noqa: BLE001 - then everything goes the usual way
            self.say(f"What was learned could not be read ({type(e).__name__}).")
            self.know = {}

    def write(self) -> None:
        if self.where:
            write_json_atomic(Path(self.where) / FILE, self.book)

    # -------------------------------------------------------------- level 1, once a day
    def study(self, root) -> None:
        """What follows from the attempts since yesterday. Not during a pause: that would learn again what was just undone."""
        if not self.where or self.book["studied"] == self.today.isoformat() or self.book["paused"]:
            return
        self.book["studied"] = self.today.isoformat()            # first, so that a fault in it does not come back every turn
        self.write()
        new = learned.study(where=self.where, root=root, today=self.today)
        learned.save(new, new.get("why") or "What the last attempts show.", where=self.where)
        self.reload()

    # -------------------------------------------------------------- the guard
    def saw(self, old, new, method) -> None:
        """Counts an ordinary look at an employer that could be read the last time. The others are not counted: a turn that only meets hard ones would look bad."""
        if not old or method not in ((old.get("method") or USUAL), *kept(self.know, *kind(old))):
            return
        before = "found" if old["status"] in FOUND else "read" if old["status"] in ("watch", "old", "abroad", NO_PAGE) else ""
        if not before or new["status"] in ("unsure", "already on"):
            return
        with self.lock:
            window = self.book["window"]
            if new.get("cause") in OFFLINE or new.get("cause") == CUT:          # mostly the computer's own internet: no bad look
                window["cut" if new["cause"] == CUT else "silent"] += 1
                return
            good = new["status"] in FOUND if before == "found" else _worth(new) <= max(4, _worth(old))
            window[before][0] += 1
            window[before][1] += good

    def judge(self, root=None) -> str:
        """Whether the results since the last time are "normal" or "worse"; "" when that cannot be said (yet).

        Of the employers that could be read at their last look, how many can be read now? Employers with jobs, and employers with only a website or careers page,
        each have their own normal share, from the last good rounds. Worse: of at least 50 employers, 20 in every 100 fewer than normal. When for more than
        a quarter the connection failed, it was the computer or its internet, and the round does not count. A first round under a half is not taken as normal."""
        if not self.where:
            return ""
        self._owner_said(root)
        book, window = self.book, self.book["window"]
        usual = {k: [sum(r[i] for r in rounds) for i in (0, 1)] for k, rounds in book["normal"].items() if rounds}
        n, good = (sum(window[k][i] for k in usual) for i in (0, 1))
        first = [k for k in SORTS if k not in usual and window[k][0] >= ENOUGH]
        low = {k: window[k] for k in first if 2 * window[k][1] < window[k][0]}
        every, lost = sum(window[k][0] for k in SORTS), window["cut"] + window["silent"]
        if lost * 4 > every + lost:
            if every + lost >= ENOUGH:
                book["window"] = _window()
            self.write()
            return ""
        expected = sum(window[k][0] * share[1] / share[0] for k, share in usual.items())
        if n >= ENOUGH and expected - good >= WORSE * n:
            self._worse(n, good, round(expected))
            return "worse"
        fine = [*(usual if n >= ENOUGH else ()), *(k for k in first if k not in low)]
        if fine or low:
            for k in fine:
                book["normal"][k] = [*book["normal"][k], window[k]][-NORMAL:] if window[k][0] else book["normal"][k]
            book["low"] = {**{k: v for k, v in book["low"].items() if k not in fine}, **low}
            book["window"] = _window({k: window[k] for k in SORTS if k not in fine and k not in low})
        if low or not fine:
            self.write()
            return ""
        if book["paused"]:
            book["calm"] = book["calm"] or self.today.isoformat()
            if _days(book["calm"], self.today) >= CALM:
                book.update(paused="", since="", calm="")
                self.say(f"Results were normal for {CALM} days: experiments go on.")
        self.write()
        if all(_days(k.get("since"), self.today) >= SETTLED for k in self.know.get("kept") or []):       # a winner of today was not in use yet
            learned.mark_good(where=self.where)
        return "normal"

    def _worse(self, n, good, expected) -> None:
        book, back = self.book, ""
        if not book["paused"]:
            now, last = self.know.get("version"), learned.last_good(where=self.where)
            if last != now and learned.undo(where=self.where, to=last) == last:
                back = f" What was learned went back from version {now} to version {last}, the last good one."
                self.reload()
                for exp in book["done"]:                         # what won since then is no longer used
                    if exp["kind"] == "method" and exp.get("result") == "won" and exp["method"] not in kept(self.know, exp["cause"], exp["system"]):
                        exp.update(result="undone", ended=self.today.isoformat(), why=f"{exp['why']} Undone on {self.today.isoformat()}: results got worse.")
            book.update(since=self.today.isoformat(), paused=f"Results suddenly got worse on {self.today.isoformat()}: of {n} employers that could be read before, {good} "
                                                             f"could be read now; about {expected} is normal.{back}")
            self.say(f"{book['paused']} Experiments wait.")
        book.update(calm="", window=_window())
        self.write()

    def _owner_said(self, root) -> None:
        """The owner's word ends a pause: "experiments": {"choice": "go on", "day": "2027-01-09"} in discover/owner_choices.json. What is normal is then measured anew."""
        if not self.book["paused"] or not root:
            return
        try:
            said = json.loads((Path(root) / "discover" / "owner_choices.json").read_text(encoding="utf-8"))["experiments"]
            if said["choice"] != "go on" or date.fromisoformat(said["day"]).isoformat() < self.book["since"]:
                return
        except (OSError, ValueError, KeyError, TypeError):
            return
        self.book.update(paused="", since="", calm="", window=_window(), normal={k: [] for k in SORTS}, low={})
        self.write()
        self.say("The owner said that experiments may go on.")

    # -------------------------------------------------------------- experiments
    def may(self) -> bool:
        return bool(self.where and learned is not None and self.rules["experiments"]["on"] and self.rules["experiments"]["minutes"] and not self.book["paused"])

    def _tested(self, method, cause, system) -> bool:
        """Whether this was tried in the last 90 days, whatever came of it."""
        return any((e["method"], e["cause"], e["system"]) == (method, cause, system) and _days(e.get("ended"), self.today) < AGAIN_AFTER for e in self.book["done"])

    def next(self, leads, state, look, sight=0) -> "dict | None":
        """The experiment that goes on, or a new one. Asked at the beginning of a turn: its employers are left out of the ordinary looks, so that no website is
        read more often than the comparison needs."""
        if not self.may():
            return None
        if self.book["now"] is None and (exp := self.begin(leads, state, look, sight)):
            self.book["now"] = exp
            self.write()
            self.say(f"Experiment with {len(exp['employers'])} of {exp['affected']} employers: {shown(exp)['what']}.")
        return self.book["now"]

    def begin(self, leads, state, look, sight=0) -> "dict | None":
        """The next experiment: for the cause that stops the most employers, with the best method not tried for it lately, at employers nobody looked at today."""
        groups = {}
        for lead in leads:
            row = state.get(lead["key"])
            if cause_of(row) in WAYS and cause_of(row) not in NOT_TESTED and ways(row, look, sight):
                groups.setdefault(kind(row), []).append(lead["key"])
        for (cause, system), keys in sorted(groups.items(), key=lambda g: (-len(g[1]), g[0])):
            won = kept(self.know, cause, system)
            for method in options({"status": "failed", "cause": cause, "system": system}, self.know):
                if method in (USUAL, OTHER_HOUR, *won) or self._tested(method, cause, system):       # two hours of the day cannot stand side by side
                    continue
                free = sorted(k for k in keys if method not in ways(state[k], look, sight) and method != f"reader:{system_of(state[k])}"
                              and state[k].get("day") != self.today.isoformat())
                if len(free) < SMALLEST:
                    continue
                chosen = random.Random(f"{cause} {system} {method} {self.today}").sample(free, min(len(free), self.rules["experiments"]["group"]))
                return {"kind": "method", "cause": cause, "system": system, "method": method, "against": won[0] if won else USUAL, "begun": self.today.isoformat(),
                        "affected": len(keys), "employers": chosen, "looked": {}, "void": {}}
        return None

    def share(self, leads, state, ask, *, look, sight=0, seconds, workers=1) -> int:
        """The experiments' share of a turn. ask(lead, method) looks at one employer and gives back what that look showed. Returns how many looks were made."""
        if not self.may():
            return 0
        here, made = {x["key"]: x for x in leads}, [0]
        end, silent, offline = self.clock() + min(seconds, self.rules["experiments"]["minutes"] * 60), [], threading.Event()

        def both(exp, key):
            if self.clock() >= end or offline.is_set():
                return
            order, rows = ["old", "new"], {}
            if exp["method"] not in FINDS_THE_PAGE:              # those would show the old way where to begin
                random.Random(f"{key} {exp['method']} {exp['begun']}").shuffle(order)

            def nothing(row):                                    # it says nothing about either way
                return row.get("cause") in OFFLINE or row.get("cause") == CUT != exp["cause"]
            for side in order:
                rows[side] = ask(here[key], exp["method"] if side == "new" else exp["against"])
                if nothing(rows[side]):
                    break
            with self.lock:
                made[0] += len(rows)
                if len(rows) == 2 and not any(map(nothing, rows.values())):
                    exp["looked"][key] = {side: list(score(row)) for side, row in rows.items()}
                    silent.clear()
                else:
                    exp["void"][key] = exp["void"].get(key, 0) + 1
                    silent.append(key)
                    if len(silent) >= SMALLEST and not offline.is_set():       # one after another: it is the computer, not they. The next turn goes on
                        offline.set()
                        exp["stops"] = exp.get("stops", 0) + 1
                        for k in silent if exp["stops"] <= NO_ANSWER else ():      # after three such turns it is they after all
                            exp["void"][k] -= 1
                self.write()

        while self.clock() < end and not offline.is_set():
            exp = self.next(leads, state, look, sight)
            if exp is None or exp["kind"] != "method":           # the one about workers needs the ordinary looks (crew)
                break

            def left():
                return [k for k in exp["employers"] if k not in exp["looked"] and k in here and exp["void"].get(k, 0) < NO_ANSWER]
            with ThreadPoolExecutor(max(1, workers)) as pool:
                list(pool.map(lambda key: both(exp, key), left()))
            if not left():
                self._finish(exp)
        return made[0]

    def _finish(self, exp) -> None:
        n, sums = len(exp["looked"]), totals(exp)
        old, new = sums["old"], sums["new"]
        exp["why"] = (f"At the same {n} employers: {new['jobs']} correct jobs and {new['errors']} errors, against {old['jobs']} and {old['errors']} with {_say(exp['against'])}."
                      if n >= SMALLEST else f"Only {n} employers answered both times: too few to tell.")
        won = n >= SMALLEST and new["jobs"] > old["jobs"] and new["errors"] <= old["errors"]
        better, worse = (sum(sign * (pair["new"][0] - pair["old"][0]) > 0 for pair in exp["looked"].values()) for sign in (1, -1))
        if won and better - worse < AHEAD:
            won, exp["why"] = False, f"{exp['why']} Better at {better} and worse at {worse}: that can be chance."
        if won:
            mine = {k: exp[k] for k in ("cause", "system", "method")}
            won = self._keep(exp, lambda know: {"kept": [{**mine, "since": self.today.isoformat()}, *(k for k in know.get("kept") or [] if {**k, **mine} != k)]})
        self._close(exp, won)

    def _keep(self, exp, change) -> bool:
        """Puts what won in force. False when that could not be written: then nothing changed."""
        know = learned.load(where=self.where)
        if learned.save({**know, **change(know)}, f"{shown(exp)['what']}: won. {exp['why']}", where=self.where) == know.get("version"):
            exp["why"] += " It could not be saved, so nothing changed."
            return False
        self.reload()
        return True

    def _close(self, exp, won) -> None:
        exp.update(result="won" if won else "lost", ended=self.today.isoformat())
        self.book.update(done=[exp, *self.book["done"]][:DONE], now=None)
        self.write()
        self.say(f"Experiment {exp['result']}: {shown(exp)['what']}. {exp['why']}")

    # -------------------------------------------------------------- how many workers
    def crew(self, given: int, ready=True) -> tuple:
        """(how many workers, the experiment about that or None). There is only a choice when "least" and "most" of the owner's limits differ.
        ready: False while something more important goes on."""
        least, most = (self.rules["workers"]["searcher"][k] for k in ("least", "most"))
        if least >= most or not self.where:
            return given, None
        said = self.know.get("workers")
        now = said["searcher"] if isinstance(said, dict) and type(said.get("searcher")) is int else given
        now, exp = max(least, min(most, now)), self.book["now"]
        if exp and exp["kind"] == "workers" and not (exp["few"] == now and least <= exp["many"] <= most):       # the owner changed the limits meanwhile
            exp = self.book["now"] = None
        if exp is None and ready and self.may() and not (self.book["done"] and self.book["done"][0]["kind"] == "workers"):       # by turns with the methods
            for other in (min(most, now + 2), max(least, now - 2)):
                if other != now and not self._tested(f"{other} workers", "", f"from {now}"):
                    exp = self.book["now"] = {"kind": "workers", "cause": "", "system": f"from {now}", "method": f"{other} workers", "against": f"{now} workers",
                                              "begun": self.today.isoformat(), "few": now, "many": other, "blocks": {"old": [], "new": []}}
                    self.write()
                    break
        return now, exp if exp and exp["kind"] == "workers" and self.may() else None

    def side(self, exp) -> tuple:
        """("old" or "new", how many workers) of the next block."""
        side = ORDER[len(exp["blocks"]["old"]) + len(exp["blocks"]["new"])]
        return side, exp["few"] if side == "old" else exp["many"]

    def block(self, exp, side, employers, errors, seconds, silent=0) -> None:
        """One block of equally many employers is done. One in which the connection was gone does not count."""
        if seconds <= 0 or silent * 4 > employers:
            return
        exp["blocks"][side].append([employers, errors, round(seconds, 1)])
        if len(exp["blocks"]["old"]) + len(exp["blocks"]["new"]) < len(ORDER):
            return self.write()
        sums = totals(exp)
        old, new = sums["old"], sums["new"]
        exp["why"] = (f"{new['an_hour']} employers an hour and {new['errors']} errors with {exp['method']}, {old['an_hour']} and {old['errors']} with {exp['against']} "
                      f"({new['employers']} employers each).")
        won = new["an_hour"] > old["an_hour"] and new["errors"] <= old["errors"]
        self._close(exp, won and self._keep(exp, lambda know: {"workers": {**(know.get("workers") or {}), "searcher": exp["many"]}}))
