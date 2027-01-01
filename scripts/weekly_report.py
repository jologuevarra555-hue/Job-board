"""The weekly report: a few lines in plain English for the owner, who is not a programmer (docs/DEPARTMENTS.md, the block "report" of found.json).

    build(folder, doc, root=None, today=None)               the report. scripts/look_up.py asks for it at every save, so nearly always this only gives the last one back
    python3 scripts/weekly_report.py --file found.json      prints one made from that file (a first report: a file alone has no week before it)

A new report is made at the first save of a new week, which begins on Monday. folder/weeks.json keeps the numbers of every week, and how things stood at the
last report: "new", "fixed" and "went live" are differences between then and now. So the first report can only say how things stand.

What each number is (a number that cannot be worked out is left out of "numbers", and the text says "not known yet"; a missing block gives a shorter report):
  found      new employers that passed the trust check since the last report           unsure    those the trust check or a moved website leaves to the owner
  readable   pending employers whose jobs can be read now and could not before         waiting   all of these that wait for the owner's yes
  live       employers that are on now and were not before                             jobs      the jobs the collector found at those employers
  fixed      employers that failed at the last report and whose jobs can be read now   failing   employers whose website fails now
  learned    changes of what the manager remembers                                     won, lost, running   experiments
  code       kinds of problems that need new code

Better or worse (verdict): one point for more newly readable employers than the week before, one for fewer failing ones, and a point less for the opposite. More
points than none is better, fewer is worse. A difference under 5% gives no point, and newly readable ones are only compared when both reports cover about a week."""
import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pipeline import injection  # noqa: E402
from pipeline.storage import write_json_atomic  # noqa: E402

try:
    from pipeline import learned
except ImportError:                  # the report is made without it
    learned = None

FAILING = ("failed", "crashed")
WEEK = range(5, 10)                  # days that count as about a week
SAME = 0.05
KEPT = 120                           # weeks
UNKNOWN = "not known yet"
DAY = re.compile(r"\d{4}-\d\d-\d\d")
LOOK_AGAIN = re.compile(rf"no full, current postings of its own seen on ({DAY.pattern})")       # the review page shows it again after a later look (reports/finds.gs)


def _json(path) -> dict:
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return {}
    return doc if isinstance(doc, dict) else {}


def _rows(x) -> "list | None":
    return [r for r in x if isinstance(r, dict)] if isinstance(x, list) else None


def _said(text, most=170) -> str:
    """Words of our own programs, short. They came through a file, so a text written to steer an AI is not passed on."""
    text = " ".join(str(text or "").split())
    return "(left out)" if injection.signs(text) else text if len(text) <= most else text[:most - 3].rstrip() + "..."


def _day(d) -> str:
    return f"{d.day} {d.strftime('%B')}"


def _count(n, one, more) -> str:
    return f"{n:,} {one if n == 1 else more}"


# ------------------------------------------------------------------ how things stand
def live_now(root) -> "dict | None":
    """{id: website} of the employers that are on. None when sources.json cannot be read."""
    rows = _rows(_json(root / "sources.json").get("sources"))
    return None if rows is None else {str(r.get("id")): str(r.get("official_domain") or "").lower().removeprefix("www.") for r in rows if r.get("enabled", True) is not False}


def stand(doc, root, on) -> dict:
    """What the next report compares with. A part that is not known is None."""
    found, others, scouted, known, tests = (doc.get(k) if isinstance(doc.get(k), dict) else None for k in ("found", "others", "scouted", "learned", "experiments"))
    passed = _rows((scouted or {}).get("passed"))
    if passed is not None:             # approved ones are no longer among "passed", but on this list
        passed = {str(r.get("key")) for r in passed} | {f"new:{r.get('domain')}" for r in _rows(_json(root / "discover" / "candidates_scouted.json").get("candidates")) or []}
    done = _rows((tests or {}).get("done"))
    return {"found": None if found is None else sorted(found),
            "failing": None if others is None else sorted(k for k, r in others.items() if isinstance(r, dict) and r.get("status") in FAILING),
            "passed": None if passed is None else sorted(passed),
            "on": None if on is None else sorted(on),
            "learned": None if (last := _rows((known or {}).get("last"))) is None else [[r.get("version"), r.get("day"), _said(r.get("why"))] for r in last],
            "done": None if done is None else [hashlib.sha256(json.dumps(r, sort_keys=True).encode()).hexdigest()[:12] for r in done]}


def _new(now, then, part) -> "list | None":
    """What is there now and was not at the last report. None when one of the two is not known."""
    if now[part] is None or not isinstance(then.get(part), list):
        return None
    was = {json.dumps(x) for x in then[part]}
    return [x for x in now[part] if json.dumps(x) not in was]


def outcome(exp) -> str:
    """"won", "lost" or "" of an experiment that is done."""
    for said in map(exp.get, ("result", "verdict", "won", "kept")):
        if said is not None:
            return "won" if said in ("won", "kept", True) else "lost" if said in ("lost", "undone", False) else ""
    return ""


def jobs_of(ids, since) -> "tuple | None":
    """(jobs, employers not read yet) of the employers that went live, from the collector's last good reading of each. None when that is not known."""
    if not ids:
        return 0, 0
    if learned is None or learned.folder() is None:
        return None
    last = {}
    for row in learned.attempts(since=since, who="collector"):
        if row.get("key") in ids and row.get("result") in ("good", "nothing") and isinstance(row.get("jobs"), int):
            last[row["key"]] = row["jobs"]
    return sum(last.values()), len(ids) - len(last)


def answered(why, row) -> bool:
    """Whether what a chat wrote down about an employer (discover/looked_at.json) still holds, now that the computer found this row."""
    said, day = LOOK_AGAIN.fullmatch(why) if isinstance(why, str) else None, row.get("day") if isinstance(row, dict) else None
    return not (said and isinstance(day, str) and DAY.fullmatch(day) and day > said[1])


def count(doc, root, on, now, then) -> dict:
    """{name: number} for the names at the top of this file, only those that are known. "unread": employers that went live and were not read yet."""
    new = {part: _new(now, then, part) for part in now}
    out = {"found": new["passed"], "readable": new["found"], "live": new["on"], "learned": new["learned"], "failing": now["failing"]}
    if new["found"] is not None and new["on"]:       # also those that the owner approved before this report
        known = {*new["found"], *then["found"]}
        out["readable"] = new["found"] + [i for i in new["on"] if not known & {f"off:{i}", f"new:{on[i]}"}]
    scouted, others, tests = (doc[k] if isinstance(doc.get(k), dict) else {} for k in ("scouted", "others", "experiments"))
    out |= {"running": _rows(tests.get("now")), "code": _rows(doc.get("needs_code"))}
    if now["found"] is not None:
        choices = _json(root / "discover" / "owner_choices.json")
        chosen = {k for k, v in choices.items() if isinstance(v, dict) and v.get("choice") in ("approve", "reject")}
        seen = _json(root / "discover" / "looked_at.json")
        out["waiting"] = [k for k in now["found"] if k not in chosen and not (k in seen and answered(seen[k], doc["found"][k]))]
    if "unsure" in scouted or others:
        out["unsure"] = (_rows(scouted.get("unsure")) or []) + [r for r in others.values() if isinstance(r, dict) and r.get("status") == "unsure"]
    if now["found"] is not None and isinstance(then.get("failing"), list):
        good = {*now["found"], *(f"off:{i}" for i in on or ()), *(f"new:{site}" for site in (on or {}).values())}      # read, or on by now
        out["fixed"] = [k for k in then["failing"] if k in good]
    if new["done"] is not None:
        ended = [outcome(r) for r, mark in zip(_rows(tests["done"]), now["done"]) if mark in new["done"]]
        if "" not in ended:                          # an outcome in words that are not known here: then nothing is counted
            out |= {kind: [x for x in ended if x == kind] for kind in ("won", "lost")}
    numbers = {name: len(rows) for name, rows in out.items() if rows is not None}
    if new["on"] is not None and (said := jobs_of(set(new["on"]), then["day"])):
        numbers["jobs"], numbers["unread"] = said
    return numbers


# ------------------------------------------------------------------ in words
def compare(now, before, alike) -> tuple:
    """("better" | "same" | "worse" | "", [what it was decided by]). alike: both reports cover about a week, so what came in can be compared."""
    points, why = [], []
    for name, good, words in (("readable", 1, "became readable"), ("failing", -1, "fail")):
        if name not in now or name not in before or name == "readable" and not alike:
            continue
        a, b = now[name], before[name]
        points.append(0 if abs(a - b) <= SAME * max(a, b) else good if a > b else -good)
        why.append(f"{a:,} {words}, {b:,} the week before")
    return ("" if not points else "better" if sum(points) > 0 else "worse" if sum(points) < 0 else "same"), why


def which(doc, now, then) -> str:
    """Which experiments won and which lost since the last report, two of each."""
    new, out = _new(now, then, "done") or [], ""
    rows = [r for r, mark in zip(_rows(doc["experiments"]["done"]), now["done"]) if mark in new and r.get("what")] if new else []
    for kind in ("won", "lost"):
        names = [_said(r["what"], 110) for r in rows if outcome(r) == kind]
        if names:
            out += f" {kind.capitalize()}: {'; '.join(names[:2])}{f'; and {len(names) - 2} more' if len(names) > 2 else ''}."
    return out


def words(doc, now, n, then, today, verdict, why) -> str:
    def known(name, text):
        return text if name in n else UNKNOWN
    begun = date.fromisoformat(then["day"]) if then else None
    covers = f"It covers {_count((today - begun).days, 'day', 'days')}, since {_day(begun)}." if begun else "This is the first one, so it only says how things stand."
    lines = [f"Weekly report of {today.strftime('%A')} {_day(today)} {today.year}. {covers}"]
    if now["passed"] is not None:
        lines.append("New employers found: " + (f"{n['found']:,} passed the trust check." if "found" in n else f"{len(now['passed']):,} so far."))
    if now["found"] is not None:
        lines.append("Employers whose jobs can be read now: " + (f"{n['readable']:,} more." if "readable" in n else f"{len(now['found']):,} so far."))
        lines.append(f"Waiting for your approval: {n['waiting']:,}.")
    if now["on"] is not None and then:
        live, late = known("live", _count(n.get("live", 0), "employer", "employers")), f" {_count(n['unread'], 'was', 'were')} not read yet." if n.get("unread") else ""
        lines.append(f"Went live: {live}. Jobs added by them: {known('jobs', format(n.get('jobs', 0), ','))}.{late}")
    if now["failing"] is not None:
        lines.append((f"Failures fixed: {n['fixed']:,}. Still failing" if "fixed" in n else "Employers that fail now") + f": {n['failing']:,}.")
    if now["learned"] is not None:
        new = n.get("learned", len(now["learned"]))
        more = f" ({new - 1} more {'change' if new == 2 else 'changes'})" if new > 1 else ""
        lines.append("What it learned" + (": " if "learned" in n else " so far: ") + (now["learned"][0][2] + more if new and now["learned"] else "nothing new."))
    if now["done"] is not None or "running" in n:
        running = f", {n['running']} running" if "running" in n else ""
        ended = "none finished yet" if now["done"] == [] else known("won", f"{n.get('won', 0)} won, {n.get('lost', 0)} lost")
        lines.append(f"Experiments: {ended}{running}.{which(doc, now, then)}")
    lines.append("Compared with the week before: " + (f"{'about the same' if verdict == 'same' else verdict} ({'; '.join(why)})." if verdict else f"{UNKNOWN}."))
    if verdict:
        lines.append("The rule: better means that more employers became readable or fewer fail. A difference under 5% does not count.")
    asks = [f"Say yes or no to {_count(n['waiting'], 'employer', 'employers')} (Job sources, Ready for review)."] if n.get("waiting") else []
    asks += [f"Decide about {_count(n['unsure'], 'employer', 'employers')} it is not sure of."] if n.get("unsure") else []
    tests = doc.get("experiments") if isinstance(doc.get("experiments"), dict) else {}
    asks += [f"Look at this: the experiments are paused. {_said(tests['paused'])}"] if tests.get("paused") else []
    lists = (doc.get("scouted") if isinstance(doc.get("scouted"), dict) else {}).get("lists")
    asks += [f"Ask a chat to look at the list \"{_said(row.get('name') or 'without a name', 60)}\". The computer says: {_said(row['problem'], 160)}"
             for row in (lists.values() if isinstance(lists, dict) else []) if isinstance(row, dict) and row.get("problem")][:3]
    asks += [f"Nothing now, but {_count(n['code'], 'kind of problem needs', 'kinds of problems need')} new code."] if n.get("code") else []
    return "\n".join([*lines, "What it needs from you:" + ("" if asks else " nothing."), *(f"- {x}" for x in asks)])


# ------------------------------------------------------------------ the report
def build(folder, doc, root=None, today=None) -> "dict | None":
    """{"week", "made", "text", "numbers", "before", "verdict"}. Never stops a collection: without anything to say it is None."""
    try:
        return _build(Path(folder), doc if isinstance(doc, dict) else {}, Path(root or ROOT), today or date.today())
    except Exception as e:                       # noqa: BLE001 - a report is never worth a lost save
        print(f"The weekly report was not made: {type(e).__name__}", file=sys.stderr)
        return None


def _build(folder, doc, root, today) -> dict:
    file = folder / "weeks.json"
    saved = _json(file)
    week = "{}-W{:02d}".format(*today.isocalendar())
    last = saved.get("report") if isinstance(saved.get("report"), dict) else {}
    if last.get("week") == week and last.get("text"):
        return last
    if file.exists() and not saved:              # damaged: put aside, and the weeks begin anew
        os.replace(file, folder / "weeks.damaged.json")
    then, weeks = saved.get("then") if isinstance(saved.get("then"), dict) else {}, _rows(saved.get("weeks")) or []
    try:
        days = (today - date.fromisoformat(then["day"])).days if then else 0
    except (KeyError, TypeError, ValueError):
        then, days = {}, 0
    if days < 0:                                 # the computer's clock was wrong then
        then, days = {}, 0
    before = weeks[-1].get("numbers") if weeks and then and isinstance(weeks[-1].get("numbers"), dict) else {}
    before = {k: v for k, v in before.items() if type(v) is int}
    on = live_now(root)
    now = stand(doc, root, on)
    numbers = count(doc, root, on, now, then)
    verdict, why = compare(numbers, before, days in WEEK and weeks[-1].get("days") in WEEK) if before else ("", [])
    report = {"week": week, "made": datetime.now(timezone.utc).isoformat(timespec="seconds"), "text": words(doc, now, numbers, then, today, verdict, why),
              "numbers": numbers, "before": before, "verdict": verdict}
    try:
        write_json_atomic(file, {"weeks": [*weeks, {"week": week, "day": today.isoformat(), "days": days, "numbers": numbers, "verdict": verdict}][-KEPT:],
                                 "report": report, "then": {"day": today.isoformat(), **now}})
    except OSError:                              # no room: the next save makes it again
        pass
    return report


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", required=True)
    a = ap.parse_args(argv)
    with tempfile.TemporaryDirectory() as folder:
        report = build(folder, _json(a.file))
    print(report["text"] if report else "No report could be made from this file.")
    return 0 if report else 1


if __name__ == "__main__":
    sys.exit(main())
