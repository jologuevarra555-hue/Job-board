"""Carries out what the owner chose on the page "Ready for review" of the private dashboard. Run by .github/workflows/employer-decision.yml only.

    python3 scripts/decide_employers.py check      is this message really from the owner's dashboard, and new? (needs REVIEW_KEY)
    python3 scripts/decide_employers.py save       carries it out on the newest version of the project and saves that to GitHub

Both read the message from the environment (PAYLOAD and SIGNATURE), never from a command line. It is {"at": time in ms, "once": a number used once,
"choices": [[key, "approve" | "reject" | "same", print, website, name], ...]}. Print (docs/DEPARTMENTS.md), website and name say exactly what the owner saw:
when the computer's list or ours has something else by now, nothing is done and the owner is asked to look again.

  approve  the employer goes into sources.json, with every check of scripts/add_found.py. One that Scouting found is checked again first (scripts/scout.py).
           An old line "no full, current postings of its own seen on DAY" in discover/looked_at.json goes away.
  reject   it goes into discover/looked_at.json as "the owner said no".
  same     the website it moved to is really its own. Nothing goes live: the computer tries that website, and then it waits for Approve like the others.
           Also for one that Scouting was not sure of ("Yes, try it"): it must stand on its approved list, and is then a lead like those of the chats.
["experiments", "go on", "", ""] ends a pause of the experiments (pipeline/experiments.py). It is no employer.

What was carried out is written to discover/owner_choices.json. discover/owner_messages.json keeps for a month what became of each message: so nobody can send
one twice, and the dashboard can show what was left out and why ("refused": a person must look; "later": only press it again).
One bad employer never stops the others. Nothing is ever forced: when somebody else saved meanwhile, everything is worked out again on top of theirs."""
import hashlib
import hmac
import json
import os
import random
import re
import subprocess
import sys
import time
import traceback
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

KEY = re.compile(r"(?:new|off):[a-z0-9][a-z0-9.-]{0,150}")
PRINT = re.compile(r"(?:[0-9a-f]{16})?")
SITE = re.compile(r"(?:(?:[a-z0-9-]{1,63}\.)+[a-z]{2,24})?")
AGAIN = re.compile(r"no full, current postings of its own seen on (\d{4}-\d\d-\d\d)")       # in looked_at.json: no final no (reports/finds.gs shows it again)
GO_ON = ["experiments", "go on", "", ""]
CHOICES = ("approve", "reject", "same")
MOST = 1000                  # choices in one message. GitHub takes no more than 65,535 characters
HOURS = 1                    # an older message is refused: the dashboard has told the owner by then that it did not work
KEEP = 30                    # days that the messages are remembered
PATIENCE = 20 * 60           # seconds that one run keeps trying while others save at the same moment (the workflow has 45 minutes)
STUCK = 5                    # not taken this many times although nobody else got in: something else is wrong
FILES = ("sources.json", "discover/looked_at.json", "discover/owner_choices.json", "discover/owner_messages.json", "discover/candidates_scouted.json")
GUARDS = ("tests.test_trust", "tests.test_reader_files", "tests.test_left_out", "tests.test_categories", "tests.test_candidate_lists")
LATER = "the computer has not sent the newer list yet. Press it again in a few hours"
CHANGED = "it changed after you looked at it. Look again, then press it again"
GONE = "the computer's newest list does not have it any more"
LOOK = "look at it first: "
DOUBTS = {"title": "some titles do not look like jobs", "address": "its web address does not look like a job page", "places": "most places are not known in Canada",
          "person": "a job text may be about one private person"}
SHARED = "many organizations share that website, so it cannot be its own"
ON_BOARD = "it is on your board already, or not on our lists any more"
TRY_LATER = "try later: "    # so begins a reason of scripts/scout.py that says nothing about the employer
SILENT = "its list or its website could not be read just now. Press it again later"
TROUBLE = "the robot had a problem. Try again later"
NOT_TAKEN = "GitHub did not take the change. Press the buttons again later"


class Refused(Exception):
    """The whole message, not one employer."""


# ------------------------------------------------------------------ the message
def check(text: str, signature: str, key: str, now: float) -> dict:
    """The message, when the owner's dashboard signed it less than an hour ago. Only after this may anything in it be used."""
    if len(key) < 32:
        raise Refused("REVIEW_KEY is missing, so nobody can tell who sent this")
    good = hmac.new(key.encode(), ("employers|" + text).encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(good.encode(), signature.strip().lower().encode()):
        raise Refused("this message is not signed by the owner's dashboard")
    message = parse(text)
    if not -600 < now - message["at"] / 1000 < HOURS * 3600:
        raise Refused("this message is too old. Press the buttons again")
    return message


def _good(key, choice, seen, to, name="") -> bool:
    return bool(KEY.fullmatch(key) and choice in CHOICES and PRINT.fullmatch(seen) and SITE.fullmatch(to) and isinstance(name, str) and len(name) <= 120)


def parse(text: str) -> dict:
    try:
        message = json.loads(text)
        at, once, choices = message["at"], message["once"], message["choices"]
        good = (type(at) is int and re.fullmatch(r"[0-9a-f]{32}", once) and isinstance(choices, list) and 0 < len(choices) <= MOST
                and all(c == GO_ON or _good(*c) for c in choices)
                and len({c[0] for c in choices}) == len(choices))
    except (ValueError, KeyError, TypeError, RecursionError):
        good = False
    if not good:
        raise Refused("this message has another form than expected")
    return message


# ------------------------------------------------------------------ the files
def _read(path: Path, empty: dict) -> dict:
    """A missing file is an empty one. A damaged one stops everything: writing it anew would throw away what was in it."""
    if not path.exists():
        return empty
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        doc = None
    if not isinstance(doc, dict):
        raise Refused(f"the file {path.name} is damaged")
    return doc


def _write(path: Path, doc: dict) -> None:
    path.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def _dicts(rows) -> list:
    return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []


def _site(text) -> str:
    return str(text or "").lower().strip().removeprefix("www.")


def _shown(name) -> str:
    """A name as the dashboard shows it (short_ in reports/finds.gs): one line, without invisible signs, cut."""
    return " ".join(re.sub(r"[\x00-\x1f\x7f-\x9f\u200b-\u200f\u2028-\u202e\u2066-\u2069]+", " ", str(name or "")).split())[:120].strip()


def _tidy(text) -> str:
    """Names and reasons can hold other people's words: only ordinary signs are kept."""
    return " ".join(re.sub(r"[^\w .,;:'()/&-]", " ", str(text)).split())[:300]


def _log(key, what) -> None:
    """For a programmer: into the log of the run. The owner is told in easy words."""
    print(f"(detail) {_tidy(key)}: {_tidy(what)}", flush=True)


def key_of(row) -> str:
    """The key of an employer that Scouting found: as scripts/look_up.py makes it."""
    from scripts.look_up import plain
    return str(row.get("key") or f"new:{_site(row.get('domain')) or plain(str(row.get('name') or ''))}")


def _flags(row) -> list:
    trial = row.get("trial")
    flags = trial.get("flags") if isinstance(trial, dict) else None
    return [str(f) for f in flags] if isinstance(flags, list) else []


def flags_kept(row) -> list:
    """The kinds of warnings the owner saw: "title", "its website moved". pipeline/learned.py counts exactly these (flag_kind), and the file is public for good:
    what follows is a page's own words, and a "title" is now and then somebody's name."""
    return [f for f in dict.fromkeys(" ".join(re.split(r":| from ", f)[0].split())[:60] for f in _flags(row)) if re.fullmatch(r"[a-z][a-z ]*", f)]


# ------------------------------------------------------------------ carrying it out
def _reasons(left) -> dict:
    """{key: why} from what scripts/scout.py refused: a dict, or a list of (row or key, why) or of rows with their "why"."""
    if isinstance(left, dict):
        return left
    pairs = [x if isinstance(x, (tuple, list)) else (x, x.get("why") if isinstance(x, dict) else "") for x in left or []]
    return {key_of(x) if isinstance(x, dict) else str(x): why for x, why in pairs}


def _vouch(row) -> str:
    """The website the owner may say yes to, of one that Scouting was not sure of. "" when it can only be left out: scripts/scout.py knows the reasons, and for
    one about safety (text for an AI, an imitation, a staffing agency, a job board, a small local shop) the owner's yes is no answer."""
    try:
        from scripts.scout import vouch
    except ImportError:
        return ""
    return _site(vouch(row))


def _trust_check(root, rows, accept, **how) -> dict:
    """{key: (lead, "", False) or (None, why not, is that only for now?)} for these rows of Scouting, {key: row}, which are checked again here.
    how: vouched=True for those that the owner vouches for."""
    answers = {}

    def ask(some):
        leads, left = accept(root, list(some.values()), **how)
        for key, why in _reasons(left).items():
            if key in some and str(why).startswith(TRY_LATER):
                _log(key, why)
                answers[key] = None, SILENT, True
            elif key in some:
                answers[key] = None, f"it did not pass the trust check again: {str(why)[:200]}", False
        for x in _dicts(leads):
            made = {f: " ".join(str(x.get(f) or "").split())[:200] for f in ("name", "domain", "kind", "province", "city", "list")}
            if not made["province"]:                       # scout.py gives a lead its place in one piece: "Guelph, ON" or "ON"
                made["city"], _, made["province"] = " ".join(str(x.get("location") or "").split())[:200].rpartition(", ")
            made["domain"] = _site(made["domain"])
            if made["name"] and made["domain"] and SITE.fullmatch(made["domain"]) and key_of(made) in some:
                answers[key_of(made)] = made, "", False
    try:
        if accept is None:
            from scripts.scout import accept_rows as accept
        ask(rows)
    except Exception as e:                                 # noqa: BLE001 - one odd row, or no internet: then each by itself
        _log("the trust check", f"{type(e).__name__}: {e}")
        answers = {}
        for key, row in rows.items():
            try:
                ask({key: row})
            except Exception as e:                         # noqa: BLE001
                _log(key, f"{type(e).__name__}: {e}")
                answers[key] = None, TROUBLE, True
    return {key: answers.get(key) or (None, "it did not pass the trust check again", False) for key in rows}


def _scouted(root, rows, refused, later, accept, checked, **how) -> list:
    """The leads, for discover/candidates_scouted.json, of those that passed. checked: the answers of this run so far. Websites and lists are read for them, so
    they are not asked for again when somebody else saved at the same moment."""
    kind = bool(how)
    if fresh := {k: r for k, r in rows.items() if (k, kind) not in checked}:
        checked.update({(k, kind): said for k, said in _trust_check(root, fresh, accept, **how).items()})
    for key in rows:
        lead, why, soon = checked[key, kind]
        if not lead:
            (later if soon else refused)[key] = why
    return [checked[k, kind][0] for k in rows if checked[k, kind][0]]


def _put_on(root, doc, prints, refused, later, guard) -> list:
    """Adds these to sources.json and returns the keys that went on. When the list does not pass its checks with all of them, the two halves are tried
    apart, and so on: one bad employer stops nobody else."""
    from scripts import add_found
    if not prints:
        return []
    path = Path(root) / "sources.json"
    before, no, odd = path.read_bytes(), {}, False
    try:
        add_found.add(root, {"found": {k: doc["found"][k] for k in prints}}, set(prints), say=lambda *_: None, prints=prints, refused=no)
        problem = guard(root)
    except Exception as e:                                 # noqa: BLE001 - whatever it is: nothing of this half stays
        problem, odd = f"{type(e).__name__}: {e}", not isinstance(e, ValueError)          # a ValueError is the list's own check (pipeline/trust.py)
    if not problem:
        refused.update(no)
        return [k for k in prints if k not in no]
    path.write_bytes(before)
    if len(prints) == 1:
        for key in prints:
            _log(key, problem)
            (later if odd else refused)[key] = TROUBLE if odd else "the employer list does not pass its checks with it"
        return []
    keys = list(prints)
    half = len(keys) // 2
    return [k for some in (keys[:half], keys[half:]) for k in _put_on(root, doc, {k: prints[k] for k in some}, refused, later, guard)]


def _doubt(row, lead) -> str:
    """add_found.again in our own words (the page's stay out of the public project, as in flags_kept), and without the note of a switched-off employer: the
    dashboard shows that itself, and never among those without a warning."""
    from scripts import add_found
    why = add_found.again(row, {**lead, "entry": {**lead["entry"], "note": ""}} if "entry" in lead else lead)
    return "; ".join(dict.fromkeys(DOUBTS.get(w.split(":")[0].strip(), "today's checks have a question") for w in why.split("; "))) if why else ""


def _back(looked, key, row) -> bool:
    """Left out by an earlier check, but looked at again on a later day: the dashboard showed it with that warning, never in the group without one."""
    no, day = AGAIN.fullmatch(str(looked.get(key) or "")), str(row.get("day") or "")
    return bool(no and re.fullmatch(r"\d{4}-\d\d-\d\d", day) and day > no[1])


def _shared(site: str) -> bool:
    from pipeline import trust
    from scripts import find_sites, moved_site
    return bool(moved_site.SHARED.search(site) or find_sites.SOCIAL.search(site) or any(site == h or site.endswith("." + h) for h in trust.HIRING_SYSTEMS))


def carry_out(root, doc, message, *, accept=None, guard=lambda root: "", now=None, checked=None) -> dict:
    """Changes the files in root. checked: what the trust check said in this run already (_scouted).
    {"approved": [name], "rejected": [name], "same": [name], "refused": {key: why}, "later": {key: why}, "names": {key: name}}."""
    from scripts import add_found
    from scripts.look_up import leads, switched_off
    root, now = Path(root), now or datetime.now(timezone.utc)
    day, folder = now.date().isoformat(), root / "discover"
    looked, chosen, messages = (_read(folder / f, {}) for f in ("looked_at.json", "owner_choices.json", "owner_messages.json"))
    if message["once"] in messages:
        raise Refused("this message was carried out already")
    told = {k for m in messages.values() for k, why in (m.get("refused") or {}).items() if why.startswith(LOOK)}      # the owner has read why, and pressed it again
    found, others, scouts = (x if isinstance(x := doc.get(block), dict) else {} for block in ("found", "others", "scouted"))
    found, others = ({k: r for k, r in rows.items() if isinstance(r, dict)} for rows in (found, others))
    passed, unsure = ({key_of(r): r for r in _dicts(scouts.get(part))} for part in ("passed", "unsure"))
    scouted = passed | unsure
    who = {x["key"]: x for x in switched_off(root) + leads(root)}
    refused, later, prints, tries, done = {}, {}, {}, {}, {"approve": [], "reject": [], "same": []}
    wanted, go_on = [c for c in message["choices"] if list(c) != GO_ON], False
    if len(wanted) < len(message["choices"]):
        block = doc.get("experiments")
        if go_on := bool(isinstance(block, dict) and block.get("paused")):
            chosen["experiments"] = {"choice": "go on", "day": day}
        else:
            refused["experiments"] = "the experiments are not paused"

    def row_of(key):
        return found.get(key) or others.get(key) or scouted.get(key) or {}

    for key, choice, seen, to, *name in wanted:
        row, ours = row_of(key), who.get(key) or scouted.get(key)
        other_name = bool(ours) and _shown(ours.get("name")) != _shown(*name or [""])        # than the one that the owner saw
        try:
            if choice == "reject":
                if key in who or key in scouted:
                    looked[key] = f"the owner said no, {day}"
                    done["reject"].append(key)
                else:
                    refused[key] = ON_BOARD
            elif choice == "same" and key in unsure and not {key} & {*who, *found, *others}:
                if not (site := _vouch(row)):
                    refused[key] = "for the reason that is shown it can only be left out"
                elif site != to or other_name:
                    later[key] = CHANGED
                elif _shared(to):
                    refused[key] = SHARED
                else:
                    tries[key] = row
            elif choice == "same":
                moved = _site((row.get("moved") or {}).get("to"))
                if key not in who:
                    refused[key] = ON_BOARD
                elif not to or moved != to or other_name:
                    later[key] = CHANGED
                elif _shared(to):
                    refused[key] = SHARED
                else:
                    done["same"].append(key)
            elif key not in found:
                later[key] = GONE
            elif not seen or not row.get("print"):
                later[key] = LATER
            elif (add_found.fingerprint(row) != seen or other_name
                  or (to or row.get("moved") or key.startswith("new:")) and _site(row.get("domain")) != to):
                later[key] = CHANGED
            elif (key not in told and row.get("status") in add_found.READY and not _flags(row) and not row.get("warnings") and not _back(looked, key, row)
                  and (why := _doubt(row, who.get(key) or {}))):
                refused[key] = f"{LOOK}{why}"              # it was among those without a warning, but today's rules have one
            else:
                prints[key] = seen
        except (AttributeError, KeyError, TypeError, ValueError):
            refused[key] = "the computer sent something that cannot be read"

    sent = {c[0]: c[3] for c in wanted}
    lists = folder / "candidates_scouted.json"
    had = _read(lists, {"candidates": []})
    checked = {} if checked is None else checked
    new = _scouted(root, {k: passed[k] for k in prints if k in passed and k not in who}, refused, later, accept, checked)
    new += _scouted(root, tries, refused, later, accept, checked, vouched=True)
    if new:
        _write(lists, {**had, "candidates": [*had["candidates"], *new]})             # add_found knows them from here
    who |= {key_of(x): x for x in new}
    done["same"] += [k for k in tries if k not in refused and k not in later]
    done["approve"] = _put_on(root, doc, {k: p for k, p in prints.items() if k not in refused and k not in later}, refused, later, guard)
    for key in done["approve"]:
        if AGAIN.fullmatch(str(looked.get(key) or "")):     # the owner's yes takes its place
            del looked[key]
    if new:
        on = [x for x in new if key_of(x) in done["approve"] + done["same"]]       # those stay a lead for the computer
        _write(lists, {**had, "candidates": [*had["candidates"], *on]})

    names = {c[0]: " ".join(str((who.get(c[0]) or row_of(c[0])).get("name") or c[0]).split())[:120] for c in wanted}
    for choice, keys in done.items():
        for key in keys:
            row, lead = row_of(key), who.get(key) or {}
            old = lead.get("entry") or {}
            entry = row.get("entry") if isinstance(row.get("entry"), dict) else {}
            to = sent[key] if choice == "same" else (chosen.get(key) or {}).get("to")
            site = _site(row.get("domain") or lead.get("domain") or old.get("official_domain"))
            settings = row.get("settings") if isinstance(row.get("settings"), dict) else {}
            system = str(entry.get("adapter") or settings.get("adapter") or old.get("adapter") or "")        # the reader's name: learned.py counts it
            chosen[key] = {"choice": choice, "day": day, "name": names[key], "domain": site if SITE.fullmatch(site) else "",
                           "system": system if re.fullmatch(r"\w{1,40}", system) else "", "flags": flags_kept(row), **({"to": to} if to else {})}
    since = (now - timedelta(days=KEEP)).isoformat()
    messages = {k: m for k, m in messages.items() if str(m.get("at")) > since}
    messages[message["once"]] = {"at": now.isoformat(timespec="seconds"), "approved": len(done["approve"]), "rejected": len(done["reject"]), "same": len(done["same"]),
                                 "refused": refused, "later": later, **({"go_on": True} if go_on else {})}
    _write(folder / "looked_at.json", looked)
    _write(folder / "owner_choices.json", chosen)
    _write(folder / "owner_messages.json", messages)
    return {"approved": [names[k] for k in done["approve"]], "rejected": [names[k] for k in done["reject"]], "same": [names[k] for k in done["same"]],
            "refused": refused, "later": later, "names": names, "go_on": go_on}


def words(said: dict) -> str:
    """The result in plain English, for the page of this run on GitHub."""
    out = [f"{len(said['approved'])} approved, {len(said['rejected'])} left out, {len(said['same'])} confirmed as the same employer."]
    for title, names in (("Going on the board", said["approved"]), ("Left out", said["rejected"]), ("Confirmed, so the computer tries their websites next", said["same"])):
        if names:
            out += ["", f"{title}: " + ", ".join(map(_tidy, names)) + "."]
    if said.get("go_on"):
        out += ["", "The experiments go on at the computer's next turn."]
    left = {**said["refused"], **said["later"]}
    if left:
        out += ["", f"{len(left)} could not be done:", "", *(f"- {_tidy(said['names'].get(k, k))}: {_tidy(why)}" for k, why in left.items())]
    return "\n".join(out) + "\n"


# ------------------------------------------------------------------ saving it
def tests(root) -> str:
    """The tests that guard the employer list. "" when they pass, else which one does not."""
    ran = subprocess.run([sys.executable, "-m", "unittest", *GUARDS], cwd=root, text=True, capture_output=True, timeout=600)
    if ran.returncode == 0:
        return ""
    return "; ".join(re.findall(r"(?m)^(?:FAIL|ERROR): (\w+)", ran.stderr)[:3]) or "the tests did not run"


def save(root, doc, message, *, guard=tests, sleep=time.sleep, clock=time.monotonic, **how) -> dict:
    """Carries the message out on top of the newest main and pushes it, again and again until nobody got in between."""
    from scripts.save_data import IDENT, ask, git, newest
    if ask(root, "status", "--porcelain"):
        raise Refused("this copy of the project has unsaved work")
    last, stuck, turn, said, checked, end = None, 0, 0, None, {}, clock() + PATIENCE
    while True:
        turn += 1
        try:
            tip = newest(root, "main", sleep)
        except subprocess.CalledProcessError:              # GitHub does not answer. It may have taken the last push all the same: ask it again
            tip = ""
        if tip:
            git(root, "checkout", "-q", "--detach", tip)
            if said and message["once"] in _read(Path(root) / "discover" / "owner_messages.json", {}):
                return said                                # the last push did arrive. Only GitHub's answer to it was lost
        stuck = stuck + 1 if tip == last else 0
        if stuck == STUCK or clock() > end:
            raise Refused(NOT_TAKEN)
        last = tip
        if tip:
            if problem := guard(root):
                _log("sources.json on GitHub", problem)
                raise Refused("the employer list on GitHub does not pass its own checks right now. Press the buttons again later")
            said = carry_out(root, doc, message, guard=guard, checked=checked, **how)
            git(root, "add", "--", *(f for f in FILES if (Path(root) / f).exists()))
            title = f"Owner's choices: {len(said['approved'])} approved, {len(said['rejected'])} left out, {len(said['same'])} the same employer"
            title += (", experiments go on" if said["go_on"] else "")
            git(root, *IDENT, "commit", "-q", "-m", title)
            if git(root, "push", "-q", "origin", "HEAD:refs/heads/main", check=False, capture=True).returncode == 0:
                return said
            print("Someone else saved at the same moment. Working it out again on top of theirs.", flush=True)
        sleep(random.uniform(1, min(60, 10 * turn)))       # by chance, so that runs which started together do not meet again each time


def note(name: str, text: str) -> None:
    """For GitHub: the page of the run, or what the next step may know."""
    if path := os.environ.get(name):
        with open(path, "a", encoding="utf-8") as f:
            f.write(text)


def main(argv=None) -> int:
    what = (sys.argv[1:] if argv is None else argv)[:1]
    text = os.environ.get("PAYLOAD", "")
    try:
        if what == ["check"]:
            message = check(text, os.environ.get("SIGNATURE", ""), os.environ.get("REVIEW_KEY", ""), time.time())
            print(f"Signed by the owner's dashboard: {len(message['choices'])} choices.")
        elif what == ["save"]:
            from scripts import add_found
            try:
                doc = add_found.read()
            except (OSError, ValueError, add_found.Refused) as e:
                _log("found.json", f"{type(e).__name__}: {e}")
                raise Refused("the computer's list could not be read just now. Press the buttons again later") from e
            said = save(ROOT, doc, parse(text))
            print(words(said))
            note("GITHUB_STEP_SUMMARY", words(said))
            note("GITHUB_OUTPUT", f"added={'true' if said['approved'] else 'false'}\n")
        else:
            print(__doc__)
            return 2
    except Exception as e:                                 # noqa: BLE001 - whatever it is: the owner reads easy words, the log has the rest
        if not isinstance(e, Refused):
            print(traceback.format_exc().replace("::", ": :"), flush=True)
        told = "These choices were not carried out. " + (f"Nothing was changed: {e}." if isinstance(e, Refused) else f"{TROUBLE[0].upper()}{TROUBLE[1:]}.")
        print(f"::error::{told}")
        note("GITHUB_STEP_SUMMARY", told + "\n")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
