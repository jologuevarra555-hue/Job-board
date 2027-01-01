"""The Improvement Manager, level 2 (pipeline/experiments.py), by itself and within a turn of the searcher (scripts/look_up.py)."""
import json
import tempfile
import threading
import unittest
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from pipeline import experiments, failures
from scripts import look_up

DAY = date(2027, 1, 4)
RULES = {"on": True, "minutes": 40, "group": 12, "after_failures": 2, "give_up_after": 5}
ALL = {"workers": {"searcher": {"least": 8, "most": 8}}, "experiments": RULES, "scouting": {"on": False, "minutes": 0, "most": 0}}
REFUSED = "refused us"


class Learned:
    """What pipeline/learned.py does, kept in memory."""
    def __init__(self, **first):
        self.versions, self.now, self.good, self.notes, self.studied = [{"version": 0, "kept": [], **first}], 0, 0, [], 0

    def folder(self):
        return None

    def load(self, where=None):
        return deepcopy(self.versions[self.now])

    def save(self, new, why, where=None):
        new = {k: v for k, v in new.items() if k != "why"}
        if {**new, "version": 0} != {**self.versions[self.now], "version": 0}:
            self.now = len(self.versions)
            self.versions.append({**deepcopy(new), "version": self.now})
        return self.now

    def undo(self, where=None, to=None):
        self.now = to
        return to

    def last_good(self, where=None):
        return self.good

    def mark_good(self, where=None):
        self.good = self.now

    def study(self, where=None, root=None, today=None):
        self.studied += 1
        return {**self.load(), "why": "counted"}

    def best_methods(self, learned, system="", site="", cause=""):
        return [*learned.get("best", {}).get(cause, []), "usual"]

    def note(self, who, key, site, system, method, result, cause="", jobs=0, seconds=0, at=None, where=None):
        self.notes.append((who, key, site, system, method, result, cause, jobs))
        return True

    def rank(self, row, learned):
        return float(row["trial"]["jobs"])

    def warnings(self, row, learned):
        return ["You usually reject these."] if row["trial"]["jobs"] == 1 else []

    def summary(self, where=None):
        return {"version": self.now, "good": self.good}


class WithLearned(unittest.TestCase):
    def setUp(self):
        self.learned = self.use(Learned())
        self.where = Path(tempfile.mkdtemp())

    def use(self, learned):
        patch = mock.patch.object(experiments, "learned", learned)
        patch.start()
        self.addCleanup(patch.stop)
        return learned

    def desk(self, day=DAY, rules=None, **more):
        return experiments.Desk(self.where, {**ALL, **(rules or {})}, today=day, say=lambda *_: None, **more)


def good(jobs=3, *flags):
    return {"status": "read" if flags else "ready", "trial": {"jobs": jobs, "flags": list(flags)}, "entry": {"adapter": "one_page"}}


def bad(cause=REFUSED):
    return {"status": "failed", "cause": cause}


def crowd(n, cause=REFUSED, first=0, **more):
    """n employers that failed twice the usual way: (leads, state)."""
    leads = [{"key": f"new:{cause[:3].strip()}{i}.ca", "name": f"Employer {i}", "domain": f"{i}.ca", "start": []} for i in range(first, first + n)]
    return leads, {x["key"]: {"status": "failed", "cause": cause, "day": "2027-01-01", "look": 4, "ways": {"usual": 2}, **more} for x in leads}


class OneEmployer(WithLearned):
    """The rule for one employer: how long a method is repeated, which one is next, and when it stops."""
    def go(self, outcome, days=200, know=None, start=None, rules=RULES, hour=None):
        """Looks at one employer whenever it is due. Returns ([(day, method)], the employer's row)."""
        row, seen = start, []
        for n in range(days):
            method, wait = experiments.plan(row, look=4, know=know, rules=rules, hour=hour)
            if row and n - row["n"] < (4 if wait is None else wait):
                continue
            seen.append((n, method))
            row = experiments.settle(row, {**outcome(method), "day": f"day {n}", "look": 4}, method, rules=rules, hour=hour, know=know) | {"n": n}
        return seen, row

    def test_after_two_failures_another_method_and_after_five_methods_it_stops(self):
        seen, row = self.go(lambda m: bad(), days=70)
        self.assertEqual(seen[:6], [(0, "usual"), (4, "usual"), (5, "browser"), (6, "slow"), (7, "other hour"), (8, "sitemap")])
        self.assertEqual(seen[6:], [(68, "usual address")])                          # 60 days later, and then with the one that did not fail yet
        self.assertEqual((row["ways"]["usual"], len(row["ways"]), row["stopped"]), (2, 6, "day 8"))

    def test_no_method_is_repeated_once_it_failed(self):
        seen, _ = self.go(lambda m: bad("the site has a fault"), days=60)
        others = [m for _, m in seen if m != "usual"]
        self.assertEqual(len(others), len(set(others)))
        self.assertEqual(len(seen), 6)

    def test_what_is_known_to_work_best_goes_first(self):
        know = {"best": {REFUSED: ["sitemap", "slow"]}}
        self.assertEqual([m for _, m in self.go(lambda m: bad(), days=20, know=know)[0]], ["usual", "usual", "sitemap", "slow", "browser", "other hour"])

    def test_the_method_that_helped_stays_its_method(self):
        seen, row = self.go(lambda m: good(5) if m == "slow" else bad(), days=15)
        self.assertEqual([m for _, m in seen], ["usual", "usual", "browser", "slow", "slow", "slow"])
        self.assertEqual((row["status"], row["method"], "ways" in row, "stopped" in row), ("ready", "slow", False, False))

    def test_a_careers_page_that_was_found_by_guessing_is_remembered(self):
        seen, row = self.go(lambda m: {"status": "watch", "url": "https://x.ca/work"} if m == "usual address" else {"status": "no careers page"}, days=12)
        self.assertEqual([m for _, m in seen], ["usual", "usual", "sitemap", "usual address", "usual"])
        self.assertEqual(row["status"], "no careers page")                           # this pretend website forgets it again
        row = experiments.settle({"status": "no careers page", "look": 4}, {"status": "watch", "url": "https://x.ca/work", "look": 4}, "sitemap", rules=RULES)
        self.assertEqual((row["at"], row.get("method")), ("https://x.ca/work", None))
        self.assertEqual(experiments.settle(row, {"status": "watch", "url": "https://x.ca/work", "look": 4}, "usual", rules=RULES)["at"], "https://x.ca/work")

    def test_a_worse_answer_of_another_method_wipes_out_nothing(self):
        old = {"status": "watch", "systems": ["icims"], "url": "https://x.ca/jobs", "look": 4, "ways": {"usual": 2}}
        row = experiments.settle(old, {**bad("no connection"), "look": 4, "day": "2027-01-05"}, "browser", rules=RULES, hour=9)
        self.assertEqual((row["status"], row["url"], row["ways"], row["day"]), ("watch", "https://x.ca/jobs", {"usual": 2, "browser": 1}, "2027-01-05"))

    def test_a_careers_page_without_openings_is_no_failure(self):
        seen, row = self.go(lambda m: {"status": "watch"}, days=60)
        self.assertEqual({m for _, m in seen}, {"usual"})
        self.assertNotIn("stopped", row)

    def test_what_won_an_experiment_is_used_at_once(self):
        know = {"kept": [{"cause": experiments.QUIET, "system": "", "method": "browser"}, {"cause": experiments.NEW_FORM, "system": "icims", "method": "reader:schema_jobs"}]}
        self.assertEqual(experiments.plan({"status": "watch", "look": 4}, look=4, know=know, rules=RULES), ("browser", 1))
        self.assertEqual(experiments.plan({"status": "watch", "look": 4, "ways": {"usual": 3, "browser": 1}}, look=4, know=know, rules=RULES), ("usual", None))
        self.assertEqual(experiments.plan({"status": "watch", "look": 4, "systems": ["icims"]}, look=4, know=know, rules=RULES), ("reader:schema_jobs", 1))
        self.assertEqual(experiments.plan({"status": "watch", "look": 4, "systems": ["paradox"]}, look=4, know=know, rules=RULES), ("usual", None))

    def test_no_method_gets_around_a_danger(self):
        for cause in (failures.CERTIFICATE, "not safe", failures.MOVED, failures.NO_NAME):
            seen, row = self.go(lambda m: bad(cause), days=100)
            self.assertEqual(({m for _, m in seen}, "stopped" in row), ({"usual"}, False), cause)
            self.assertEqual([n for n, _ in seen], [0, 4, 34, 64, 94], cause)

    def test_no_answer_counts_for_nothing(self):
        row = experiments.settle(crowd(1)[1]["new:ref0.ca"], {**bad(failures.LOOKUP), "look": 4}, "usual", rules=RULES)
        self.assertEqual(row["ways"], {"usual": 2})
        self.assertEqual(experiments.settle({}, {**bad(failures.LOOKUP), "look": 4}, "usual", rules=RULES).get("ways"), None)

    def test_a_newer_searcher_or_scraper_begins_anew(self):
        row = {**bad(), "look": 4, "sight": 2, "ways": {"usual": 2, "browser": 1, "slow": 1, "sitemap": 1, "other hour": 1}, "stopped": "2027-01-01"}
        self.assertEqual(experiments.plan(row, look=4, sight=2, rules=RULES), ("usual address", 60))
        self.assertEqual(experiments.plan(row, look=5, sight=2, rules=RULES), ("usual", None))
        self.assertEqual(experiments.plan(row, look=4, sight=3, rules=RULES), ("usual", None))

    def test_another_hour_is_really_another_hour(self):
        row = {**bad("the site has a fault"), "look": 4, "ways": {"usual": 2}, "hours": [9, 11]}
        self.assertEqual([h for h in range(24) if experiments.another_hour(row, h)], [0, 1, 2, 3, 4, *range(16, 24)])
        self.assertEqual(experiments.plan(row, look=4, rules=RULES, hour=18)[0], "other hour")
        self.assertEqual(experiments.plan(row, look=4, rules=RULES, hour=10)[0], "slow")                # the next one that can be done now

    def test_switched_off_everything_goes_the_usual_way(self):
        self.assertEqual({m for _, m in self.go(lambda m: bad(), days=50, rules={**RULES, "on": False})[0]}, {"usual"})

    def test_the_sites_own_list_comes_before_other_readers(self):
        for first in ({"status": "watch", "systems": ["icims"]}, bad("somebody else's job list")):
            seen, row = self.go(lambda m: dict(first), days=40)                                  # noqa: B023
            tried = list(dict.fromkeys(m for _, m in seen))
            self.assertLess(max(tried.index("sitemap"), tried.index("usual address")), tried.index("reader:schema_jobs"))
            self.assertEqual((len(row["ways"]), "stopped" in row), (5, True))

    def test_a_cause_with_fewer_methods_gets_onto_the_list_too(self):
        _, row = self.go(lambda m: bad("too many requests"), days=30)
        self.assertEqual((list(row["ways"]), "stopped" in row), (["usual", "slow", "other hour"], True))
        self.assertEqual([(g["cause"], g["employers"]) for g in experiments.needs_code(None, {"new:x.ca": row})], [("too many requests", 1)])

    def test_the_list_for_new_code(self):
        _, stopped = crowd(3, ways={"usual": 2, "browser": 1, "slow": 1, "other hour": 1, "sitemap": 1}, stopped="2027-01-03", name="X")
        form = {"status": "watch", "systems": ["icims", "no_reader"], "ways": dict.fromkeys(("usual", "browser", "reader:schema_jobs", "reader:one_page", "sitemap"), 1),
                "stopped": "2027-01-03",
                "name": "Y", "domain": "y.ca", "url": "https://y.ca/jobs"}
        fewer = {"status": "no careers page", "ways": {"usual": 2, "sitemap": 1, "usual address": 1, "browser": 1}, "stopped": "2027-01-03"}
        folder = Path(tempfile.mkdtemp())
        (folder / "state.json").write_text(json.dumps({**stopped, **{f"new:form{i}": form for i in range(7)}, "new:none": fewer, "new:odd": None, **crowd(1, "no connection")[1]}))
        got = experiments.needs_code(folder)
        self.assertEqual([(g["cause"], g["system"], g["employers"], len(g["examples"])) for g in got], [(experiments.NEW_FORM, "icims", 7, 5), (REFUSED, "", 3, 3)])
        self.assertEqual(got[0]["examples"][0], {"key": "new:form0", "name": "Y", "domain": "y.ca", "url": "https://y.ca/jobs", "tried": list(form["ways"])})
        self.assertEqual(experiments.needs_code(folder, here={"new:form1"})[0]["employers"], 1)
        (folder / "state.json").write_text("{")
        self.assertEqual((experiments.needs_code(folder), experiments.needs_code(folder / "no")), ([], []))


class SideBySide(WithLearned):
    """Two methods at the same employers. world: what each (method, number of the employer) gives."""
    def test_what_counts_as_a_correct_job_and_as_an_error(self):
        for row, expected in ((good(7), (7, 0)), (good(7, "title: Our values", "title: Benefits"), (5, 1)), (good(3, "title: A", "title: B"), (0, 1)),
                              (good(9, "places: most are not known in Canada"), (0, 1)),
                              (good(4, "person: he enjoys"), (4, 0)), ({"status": "empty", "trial": {"jobs": 0}}, (0, 0)), (bad(), (0, 1)),
                              ({"status": "crashed"}, (0, 1)), ({"status": "watch"}, (0, 0)),
                              ({"status": "old", "trial": {"jobs": 0, "flags": []}}, (0, 0))):
            self.assertEqual(experiments.score(row), expected, row)

    def share(self, world, leads, state, day=DAY, seconds=10_000, desk=None, **more):
        asked, lock = [], threading.Lock()

        def ask(lead, method):
            row = world(method, int(lead["domain"].split(".")[0]))
            with lock:
                asked.append((lead["key"], method))
                state[lead["key"]] = experiments.settle(state[lead["key"]], {**row, "look": 4, "day": day.isoformat()}, method, rules=RULES)
            return row
        desk = desk or self.desk(day)
        made = desk.share(leads, state, ask, look=4, seconds=seconds, **more)
        self.assertEqual(made, len(asked))
        return asked, desk.book

    def test_more_jobs_without_more_errors_wins_and_is_kept(self):
        leads, state = crowd(30)
        few, fewer = crowd(6, "no connection", first=100)
        asked, book = self.share(lambda m, i: good(2) if m == "browser" and i % 2 == 0 else bad(), leads + few, {**state, **fewer})
        first = book["done"][-1]
        self.assertEqual((first["cause"], first["method"], first["against"], first["affected"], len(first["employers"])),
                         (REFUSED, "browser", "usual", 30, 12))                       # the cause that stops the most
        found = sum(int(k.split("ref")[1].split(".")[0]) % 2 == 0 for k in first["employers"])
        self.assertEqual(experiments.totals(first), {"old": {"jobs": 0, "errors": 12}, "new": {"jobs": 2 * found, "errors": 12 - found}})
        self.assertEqual((first["result"], self.learned.versions[1]["kept"]), ("won", [{"cause": REFUSED, "system": "", "method": "browser", "since": "2027-01-04"}]))
        self.assertIn(f"At the same 12 employers: {2 * found} correct jobs and {12 - found} errors, against 0 and 12", first["why"])
        for key in first["employers"]:                       # each one both ways
            self.assertEqual(sorted(m for k, m in asked[:24] if k == key), ["browser", "usual"])
        self.assertEqual({asked[i][1] for i in range(0, 24, 2)}, {"browser", "usual"})        # now the one first, now the other

    def test_more_jobs_but_also_more_errors_loses(self):
        leads, state = crowd(12, "no careers page")
        for row in state.values():
            row.update(status="no careers page")

        def world(m, i):
            return {"status": "no careers page"} if m == "usual" or i > 6 else good(8) if i < 6 else good(6, "title: Our story")
        _, book = self.share(world, leads, state)
        lost = book["done"][-1]
        self.assertEqual(experiments.totals(lost), {"old": {"jobs": 0, "errors": 0}, "new": {"jobs": 53, "errors": 1}})
        self.assertEqual((lost["result"], self.learned.now), ("lost", 0))                     # nothing was changed

    def test_as_many_jobs_is_not_more(self):
        leads, state = crowd(8)
        _, book = self.share(lambda m, i: good(3) if i < 2 else bad(), leads, state)
        self.assertEqual({e["result"] for e in book["done"]}, {"lost"})

    def test_one_lucky_employer_proves_nothing(self):
        for lucky, result in ((1, "lost"), (2, "lost"), (3, "won")):
            self.where, (leads, state) = Path(tempfile.mkdtemp()), crowd(12)
            _, book = self.share(lambda m, i: good(5) if m == "browser" and i < lucky else bad(), leads, state)       # noqa: B023
            self.assertEqual((book["done"][0]["result"], "can be chance" in book["done"][0]["why"]), (result, result == "lost"), lucky)
        self.learned.now = 0
        self.where, (leads, state) = Path(tempfile.mkdtemp()), crowd(12)
        _, book = self.share(lambda m, i: good(9) if m == "browser" and i < 4 else good(1) if m == "usual" and 4 <= i < 7 else bad(), leads, state)
        self.assertIn("Better at 4 and worse at 3", book["done"][0]["why"])                     # 36 jobs against 3, and still no proof

    def test_what_lost_waits_90_days_and_what_failed_for_an_employer_is_not_tried_there_again(self):
        leads, state = crowd(12)
        for n, method in enumerate(("browser", "slow", "sitemap", "usual address")):            # one a day, each once
            asked, book = self.share(lambda m, i: bad(), leads, state, DAY + timedelta(n))
            self.assertEqual((book["done"][0]["method"], len(book["done"]), len(asked)), (method, n + 1, 24))
        self.assertEqual(self.share(lambda m, i: bad(), leads, state, DAY + timedelta(30))[0], [])
        more, newer = crowd(12, first=50)
        self.assertEqual(self.share(lambda m, i: bad(), more, newer, DAY + timedelta(89))[0], [])
        asked, _ = self.share(lambda m, i: bad(), leads + more, {**state, **newer}, DAY + timedelta(90))
        self.assertEqual(({k for k, _ in asked} & set(state), len({k for k, _ in asked})), (set(), 12))

    def test_no_website_is_read_more_than_twice_a_day(self):
        leads, state = crowd(4)
        for row in state.values():
            row.update(status="watch", systems=["icims"])
        for _ in range(3):                                                                      # three turns on one day
            asked, _ = self.share(lambda m, i: {"status": "watch", "systems": ["icims"]}, leads, state)
            self.assertIn(len(asked), (0, 8))
        self.assertEqual(len(self.desk().book["done"]), 1)
        leads, state = crowd(12, "too many requests")                                           # and one that asked for fewer is no place to compare
        self.assertEqual(self.share(lambda m, i: bad("too many requests"), leads, state)[0], [])

    def test_the_new_way_does_not_show_the_old_one_where_to_begin(self):
        """What "sitemap" finds is remembered, and the usual way begins there: so the usual way goes first."""
        for method, mixed in (("sitemap", False), ("usual address", False), ("browser", True)):
            self.where, (leads, state) = Path(tempfile.mkdtemp()), crowd(12, "page not there")
            self.learned.versions[0]["best"] = {"page not there": [method]}
            asked, book = self.share(lambda m, i: bad("page not there"), leads, state)
            first = [m for _, m in asked[::2]]
            self.assertEqual((book["done"][0]["method"], "usual" in first, method in first), (method, True, mixed))

    def test_a_loss_of_connection_is_no_result(self):
        leads, state = crowd(12)
        asked, book = self.share(lambda m, i: bad("no connection"), leads, state)
        self.assertEqual((len(asked), book["done"], set(book["now"]["void"].values())), (4, [], {0}))
        for n in range(1, 8):                                                                   # but it does not wait for them for ever
            _, book = self.share(lambda m, i: bad("no connection"), leads, state, DAY + timedelta(n))
        for n in range(8, 20):
            _, book = self.share(lambda m, i: bad("no connection"), leads, state, DAY + timedelta(n))
        self.assertIn("too few to tell", book["done"][-1]["why"])
        leads, state = crowd(12, "no connection")                                               # there it is what is measured
        self.where = Path(tempfile.mkdtemp())
        _, book = self.share(lambda m, i: good(1) if m == "slow" else bad("no connection"), leads, state)
        self.assertEqual((book["done"][-1]["method"], book["done"][-1]["result"]), ("slow", "won"))

    def test_the_next_one_stands_beside_the_winner(self):
        self.learned.versions[0]["kept"] = [{"cause": REFUSED, "system": "", "method": "browser"}]
        leads, state = crowd(12)
        exp = self.desk().begin(leads, state, 4)
        self.assertEqual((exp["method"], exp["against"]), ("slow", "browser"))

    def test_an_experiment_goes_on_in_the_next_turn(self):
        leads, state = crowd(12)
        t = [0]

        def clock():
            return t[0]

        def world(m, i):
            t[0] += 60
            return good(1) if m == "browser" else bad()
        asked, book = self.share(world, leads, state, seconds=420, desk=self.desk(clock=clock))
        self.assertEqual((len(asked), len(book["now"]["looked"]), book["done"]), (8, 4, []))               # two looks each, and none was begun after the seven minutes
        told = experiments.summary(self.where)
        self.assertEqual((told["now"][0]["looked"], told["now"][0]["employers"], told["now"][0]["new"]), (4, 12, {"jobs": 4, "errors": 0}))
        again, book = self.share(world, leads, state, DAY + timedelta(1), seconds=16 * 60, desk=self.desk(DAY + timedelta(1), clock=clock))
        self.assertEqual((len(again), {k for k, _ in asked} & {k for k, _ in again}), (16, set()))           # only the eight others
        self.assertEqual((book["done"][0]["result"], experiments.totals(book["done"][0])), ("won", {"old": {"jobs": 0, "errors": 12}, "new": {"jobs": 12, "errors": 0}}))
        self.assertEqual(experiments.summary(self.where)["done"][0]["begun"], "2027-01-04")

    def test_no_more_minutes_than_the_owner_allows(self):
        leads, state = crowd(50)
        t = [0]

        def world(m, i):
            t[0] += 60
            return bad()
        asked, _ = self.share(world, leads, state, seconds=9999, desk=self.desk(clock=lambda: t[0], rules={"experiments": {**RULES, "minutes": 10}}))
        self.assertEqual(len(asked), 10)
        self.assertEqual(self.share(world, leads, state, desk=self.desk(rules={"experiments": {**RULES, "minutes": 0}}))[0], [])

    def test_a_computer_without_internet_decides_nothing(self):
        leads, state = crowd(12)
        asked, book = self.share(lambda m, i: bad(failures.LOOKUP), leads, state)
        self.assertEqual((len(asked), book["done"], set(book["now"]["void"].values())), (4, [], {0}))
        _, book = self.share(lambda m, i: bad(failures.LOOKUP) if i == 5 else good(1) if m == "browser" else bad(), leads, state)       # one that never answers
        self.assertEqual(book["done"][-1]["result"], "won")

    def test_too_few_employers_are_no_experiment(self):
        leads, state = crowd(3)
        self.assertEqual(self.share(lambda m, i: good(), leads, state)[0], [])

    def test_a_reader_is_compared_for_its_own_hiring_system(self):
        leads, state = crowd(9)
        for n, row in enumerate(state.values()):
            row.update(status="watch", systems=["icims"] if n < 6 else ["paradox"])
        exp = self.desk().begin(leads, state, 4)
        self.assertEqual((exp["cause"], exp["system"], exp["affected"]), (experiments.NEW_FORM, "icims", 6))
        self.assertIn("(icims)", experiments.shown(exp)["what"])

    def test_what_won_but_could_not_be_saved_changes_nothing(self):
        leads, state = crowd(6)
        self.learned.save = lambda new, why, where=None: 0
        _, book = self.share(lambda m, i: good(4) if m == "browser" else bad(), leads, state)
        self.assertEqual(book["done"][-1]["result"], "lost")
        self.assertIn("could not be saved", book["done"][-1]["why"])


class Guard(WithLearned):
    """What the guard says after a round of looks at employers that could be read before."""
    def round(self, day, read=(60, 58), found=(0, 0), hard=0, cause=REFUSED, root=None, method="usual"):
        desk = self.desk(day)
        for (n, fine), old, new in ((read, {"status": "watch"}, {"status": "watch"}), (found, good(), good())):
            for i in range(n):
                desk.saw(old, new if i < fine else bad(cause), method)
        for i in range(hard):
            desk.saw(bad(), bad(), "usual")
            desk.saw(None, bad(), "usual")
        return desk.judge(root), desk

    def prepare(self):
        """Five normal rounds on a good version 1; then version 2 is learned."""
        self.learned.save({"version": 0, "kept": [], "n": 1}, "")
        for n in range(5):
            self.assertEqual(self.round(DAY + timedelta(n))[0], "normal")
        self.learned.save({"version": 1, "kept": [{"cause": REFUSED, "system": "", "method": "slow"}], "n": 2}, "")
        self.assertEqual((self.learned.good, self.learned.now), (1, 2))

    def test_suddenly_worse_goes_back_and_waits(self):
        self.prepare()
        desk = self.desk()
        desk.book["done"] = [{"kind": "method", "cause": REFUSED, "system": "", "method": "slow", "against": "usual", "begun": "2027-01-04", "ended": "2027-01-08",
                              "result": "won", "why": "Won.",
                              "employers": [], "looked": {}, "void": {}}]
        desk.write()
        said, desk = self.round(DAY + timedelta(6), read=(60, 40))
        self.assertEqual((said, self.learned.now, desk.may()), ("worse", 1, False))
        told = experiments.summary(self.where)
        self.assertEqual(told["paused"], "Results suddenly got worse on 2027-01-10: of 60 employers that could be read before, 40 could be read now; about 58 is normal. "
                                         "What was learned went back from version 2 to version 1, the last good one.")
        self.assertEqual(told["done"][0]["result"], "undone")
        leads, state = crowd(12)
        self.assertEqual(desk.share(leads, state, self.fail, look=4, seconds=999), 0)
        desk.study(None)
        self.assertEqual(self.learned.studied, 0)                                    # what was undone is not learned again meanwhile

    def test_a_little_worse_is_normal(self):
        self.prepare()
        self.assertEqual(self.round(DAY + timedelta(6), read=(60, 47))[0], "normal")
        self.assertEqual((self.learned.now, self.learned.good), (2, 2))

    def test_a_turn_that_only_meets_hard_ones_says_nothing(self):
        self.prepare()
        self.assertEqual(self.round(DAY + timedelta(6), read=(10, 2), hard=500)[0], "")
        self.assertEqual(self.learned.now, 2)
        self.assertEqual(self.round(DAY + timedelta(7), read=(45, 44))[0], "normal")       # counted together: 46 of 55, 53 is normal

    def test_employers_with_jobs_have_their_own_normal(self):
        """A list that was emptied is no fault: of those with jobs, fewer have jobs the next time."""
        for n in range(3):
            self.assertEqual(self.round(DAY + timedelta(n), read=(100, 98), found=(60, 45))[0], "normal")
        self.assertEqual(self.round(DAY + timedelta(4), read=(5, 5), found=(80, 58))[0], "normal")
        self.assertEqual(self.round(DAY + timedelta(5), read=(5, 5), found=(80, 40))[0], "worse")

    def test_a_computer_that_was_offline_is_not_blamed_on_what_was_learned(self):
        self.prepare()
        for cause in (failures.LOOKUP, "our own fault", "no connection"):
            said, desk = self.round(DAY + timedelta(6), read=(80, 20), cause=cause)
            self.assertEqual((said, desk.book["window"]["read"]), ("", [0, 0]), cause)
        self.assertEqual((self.learned.now, self.desk().book["paused"]), (2, ""))

    def test_a_short_loss_of_connection_is_no_bad_look(self):
        for n in range(3):
            self.assertEqual(self.round(DAY + timedelta(n), read=(100, 90))[0], "normal")
        for n, lost in enumerate((20, 22, 24, 30)):
            desk = self.desk(DAY + timedelta(4 + n))
            for i in range(100):
                desk.saw({"status": "watch"}, bad("no connection") if i < lost else bad() if i < lost + 8 else {"status": "watch"}, "usual")
            self.assertEqual(desk.judge(), "normal" if lost <= 24 else "", lost)
        self.assertEqual(self.desk().book["paused"], "")

    def test_a_version_is_good_only_after_its_winner_was_in_use(self):
        self.prepare()                                                                          # version 1 is good, version 2 is in force
        self.learned.versions[2]["kept"][0]["since"] = "2027-01-10"
        for n, good_one in ((6, 1), (7, 1), (8, 2)):
            self.assertEqual(self.round(DAY + timedelta(n))[0], "normal")
            self.assertEqual(self.learned.good, good_one, n)
        self.learned.good = 1
        self.learned.versions[2]["kept"][0]["since"] = "2027-01-13"
        self.assertEqual((self.round(DAY + timedelta(9))[0], self.round(DAY + timedelta(10), read=(60, 30))[0], self.learned.now), ("normal", "worse", 1))

    def test_a_bad_first_measure_is_told_and_not_called_normal(self):
        self.prepare()
        said, desk = self.round(DAY + timedelta(6), read=(60, 58), found=(300, 0))
        told = experiments.summary(self.where)
        self.assertEqual((said, told["paused"], desk.may(), desk.book["normal"]["found"]), ("", "", True, []))
        self.assertEqual(told["note"], "Of 300 employers that had jobs at the look before, only 0 still did. That is too few to call normal, so somebody should have a look.")
        self.round(DAY + timedelta(7), read=(0, 0), found=(60, 50))
        self.assertEqual((desk := self.desk()).book["normal"]["found"], [[60, 50]])
        self.assertNotIn("note", experiments.summary(self.where))
        self.assertEqual(self.round(DAY + timedelta(8), read=(0, 0), found=(60, 30))[0], "worse")

    def test_trying_another_method_is_not_an_ordinary_look(self):
        self.prepare()
        self.assertEqual(self.round(DAY + timedelta(6), read=(80, 0), method="browser")[0], "")

    def test_the_pause_ends_after_seven_normal_days(self):
        self.prepare()
        self.round(DAY + timedelta(6), read=(60, 30))
        days = [self.round(DAY + timedelta(n))[1].may() for n in range(7, 10)]
        self.assertEqual(self.round(DAY + timedelta(10), read=(60, 30))[0], "worse")       # the days are counted anew
        days += [self.round(DAY + timedelta(n))[1].may() for n in range(11, 19)]
        self.assertEqual(days, [False] * 10 + [True])
        self.assertEqual(self.learned.now, 1)

    def test_or_when_the_owner_says_so(self):
        self.prepare()
        self.round(DAY + timedelta(6), read=(60, 30))
        root = Path(tempfile.mkdtemp())
        (root / "discover").mkdir()
        for said, goes_on in (("{", False), ({"experiments": {"choice": "go on", "day": "2027-01-09"}}, False), ({"experiments": "go on"}, False),
                               ({"experiments": {"choice": "go on", "day": "2027-01-10"}}, True)):
            (root / "discover" / "owner_choices.json").write_text(said if isinstance(said, str) else json.dumps(said))
            self.assertEqual(self.round(DAY + timedelta(7), read=(0, 0), root=root)[1].may(), goes_on, said)

    def test_without_a_version_to_go_back_to_it_only_waits(self):
        self.round(DAY)
        self.assertEqual(self.round(DAY + timedelta(1), read=(60, 20))[0], "worse")
        self.assertNotIn("went back", self.desk().book["paused"])


class Damaged(WithLearned):
    def test_damaged_notes_mean_a_pause(self):
        for said in ("", "{", "[]", "\x00"):
            (self.where / "experiments.json").write_text(said)
            desk = self.desk()
            self.assertEqual((desk.may(), desk.book["now"]), (False, None), said)
            self.assertIn("damaged", experiments.summary(self.where)["paused"])

    def test_odd_parts_are_left_out(self):
        exp = {"kind": "method", "cause": REFUSED, "system": "", "method": "slow", "against": "usual", "begun": "2027-01-04", "employers": [], "looked": {}, "void": {}}
        (self.where / "experiments.json").write_text(json.dumps({"paused": 5, "window": {"read": ["x", 1], "cut": None}, "normal": {"read": [None, [60, 58], [0, 0]], "found": 5}, "low": {"found": "x"},
                                                                 "now": {**exp, "looked": {"a": {"old": [1]}}},
                                                                 "done": [exp, 5, {"kind": "workers"}, {**exp, "void": {"a": "b"}}]}))
        book = experiments.read(self.where)
        self.assertEqual((book["paused"], book["now"], len(book["done"]), book["window"], book["normal"], book["low"]),
                         ("", None, 1, {"found": [0, 0], "read": [0, 0], "cut": 0, "silent": 0}, {"found": [], "read": [[60, 58]]}, {}))
        self.desk().judge()

    def test_without_the_notebook_nothing_is_tried(self):
        self.use(None)
        leads, state = crowd(12)
        desk = experiments.Desk(None, ALL, today=DAY, say=lambda *_: None)
        self.assertEqual((desk.may(), desk.judge(), desk.share(leads, state, self.fail, look=4, seconds=99), desk.crew(8)), (False, "", 0, (8, None)))
        self.assertEqual(experiments.summary(), {"paused": "", "now": [], "done": []})
        self.assertEqual(experiments.plan(state["new:ref0.ca"], look=4, rules=RULES)[0], "browser")       # the order of WAYS


class Workers(WithLearned):
    TEAM = {"workers": {"searcher": {"least": 8, "most": 12}}}

    def test_equal_limits_leave_nothing_to_choose(self):
        self.assertEqual(self.desk().crew(8), (8, None))
        self.assertEqual(self.desk().crew(3), (3, None))

    def compare(self, seconds, errors, desk=None):
        """Six blocks of 48 employers."""
        desk = desk or self.desk(rules=self.TEAM)
        crew, exp = desk.crew(8)
        sides = []
        for _ in range(6):
            side, workers = desk.side(exp)
            sides.append(workers)
            desk.block(exp, side, 48, errors[workers], seconds[workers])
        return sides, desk

    def test_faster_without_more_errors_wins(self):
        sides, desk = self.compare({8: 600, 10: 500}, {8: 4, 10: 4})
        self.assertEqual(sides, [8, 10, 10, 8, 8, 10])
        self.assertEqual((desk.book["done"][0]["result"], desk.crew(8)[0]), ("won", 10))
        self.assertIn("346 employers an hour and 12 errors with 10 workers, 288 and 12 with 8 workers (144 employers each)", desk.book["done"][0]["why"])

    def test_faster_with_more_errors_loses_and_so_does_slower(self):
        for seconds, errors in (({8: 600, 10: 400}, {8: 4, 10: 5}), ({8: 600, 10: 600}, {8: 4, 10: 2})):
            self.where = Path(tempfile.mkdtemp())
            _, desk = self.compare(seconds, errors)
            self.assertEqual((desk.book["done"][0]["result"], desk.crew(8)), ("lost", (8, None)))

    def test_never_past_the_limits(self):
        self.learned.versions[0]["workers"] = {"searcher": 40}
        desk = self.desk(rules=self.TEAM)
        crew, exp = desk.crew(8)
        self.assertEqual((crew, exp["many"]), (12, 10))
        crew, exp = self.desk(rules={"workers": {"searcher": {"least": 8, "most": 9}}}).crew(8)             # the owner lowered them meanwhile
        self.assertEqual((crew, exp["few"], exp["many"]), (9, 9, 8))


class ATurn(WithLearned):
    """The whole turn of the searcher with pretend employers."""
    def setUp(self):
        super().setUp()
        self.root, self.folder = Path(tempfile.mkdtemp()), Path(tempfile.mkdtemp()) / "found"
        (self.root / "discover").mkdir()
        (self.root / "sources.json").write_text('{"sources": []}')
        self.asked = []

    def employers(self, n, name="a"):
        (self.root / "discover" / f"candidates_{name}.json").write_text(json.dumps({"candidates": [{"name": f"{name} {i}", "domain": f"{name}{i}.ca", "province": "ON"} for i in range(n)]}))

    def turn(self, day, world, hour=9, rules=None, parts=(), **more):
        def look(lead, method="usual"):
            self.asked.append((lead["key"], method))
            return world(lead, method)
        found = {"scripts.scout": None, "scripts.weekly_report": None, **dict(parts)}
        with mock.patch.object(look_up, "part", found.get):
            n = look_up.run(self.root, self.folder, 2, say=lambda *_: None, look_at=look, today=day, where=self.where, rules={**ALL, **(rules or {})},
                            now=lambda: datetime(day.year, day.month, day.day, hour, tzinfo=timezone.utc), **{"parallel": 1, **more})
        return n, json.loads((self.folder / "found.json").read_text())

    def test_from_a_common_failure_to_a_method_that_is_used_for_everybody(self):
        self.employers(30)
        t = [0]

        def world(lead, method):
            t[0] += 60
            return good(2) if method == "sitemap" else {"status": "no careers page"}
        rules = {"experiments": {**RULES, "minutes": 24}}                                # time for one experiment in a turn
        n, doc = self.turn(DAY, world, clock=lambda: t[0], rules=rules)
        self.assertEqual((n, doc["counts"], doc["experiments"]["now"]), (30, {"employers": 30, "no careers page": 30}, []))          # everybody was looked at today
        n, doc = self.turn(DAY + timedelta(1), world, clock=lambda: t[0], rules=rules)
        self.assertEqual((n, doc["experiments"]["done"][-1]["result"], doc["counts"]), (24, "won", {"employers": 30, "no careers page": 18, "ready": 12}))
        self.asked.clear()
        n, doc = self.turn(DAY + timedelta(2), world, clock=lambda: t[0], rules=rules)
        self.assertEqual((n, {m for _, m in self.asked[:6]}, doc["counts"]), (6 + 24, {"sitemap"}, {"employers": 30, "ready": 30}))   # 12 of them in the next experiment
        self.assertEqual(max(sum(k == key for k, _ in self.asked) for key, _ in self.asked), 2)
        self.assertEqual(len(self.learned.notes), 30 + 24 + 30)
        self.assertIn(("searcher", "new:a0.ca", "a0.ca", "", "usual", "nothing", "no careers page", 0), self.learned.notes)
        self.assertIn(("searcher", "new:a0.ca", "a0.ca", "", "sitemap", "good", "", 2), self.learned.notes)
        row = doc["found"]["new:a0.ca"]
        self.assertEqual((row["rank"], row["warnings"], row["day"][:7]), (2.0, [], "2027-01"))
        self.assertEqual((doc["learned"]["version"], doc["needs_code"], "scouted" in doc), (1, [], False))

    def test_a_try_is_noted_with_the_system_that_was_known_before(self):
        """Only a look that finds something can name a new system. Noted with that, every method would look as if it always worked there."""
        self.employers(4)
        before = {"status": "watch", "systems": ["workday"], "day": "2026-12-01", "look": look_up.LOOK}
        self.folder.mkdir(parents=True)
        (self.folder / "state.json").write_text(json.dumps({"new:a0.ca": before, "new:a1.ca": before}))
        self.turn(DAY, lambda lead, method: good(2) if lead["key"] in ("new:a0.ca", "new:a2.ca") else bad())
        self.assertEqual({(n[1], n[3], n[5]) for n in self.learned.notes},
                         {("new:a0.ca", "workday", "good"), ("new:a1.ca", "workday", "failed"), ("new:a2.ca", "", "good"), ("new:a3.ca", "", "failed")})

    def test_an_employer_goes_from_method_to_method_and_onto_the_list(self):
        self.employers(1)
        world = lambda lead, method: bad()                                              # noqa: E731
        for n in range(20):
            self.turn(DAY + timedelta(n), world)
        self.assertEqual([m for _, m in self.asked], ["usual", "usual", "browser", "slow", "sitemap", "usual address"])       # it is always 9 o'clock here
        state = json.loads((self.folder / "state.json").read_text())["new:a0.ca"]
        self.assertEqual((state["stopped"], state["hours"]), ("2027-01-12", [9]))
        [problem] = self.turn(DAY + timedelta(21), world)[1]["needs_code"]
        self.assertEqual((problem["cause"], problem["examples"][0]["name"], problem["examples"][0]["tried"]), (REFUSED, "a 0", ["usual", "browser", "slow", "sitemap", "usual address"]))
        self.asked.clear()
        self.turn(DAY + timedelta(67), world, hour=20)
        self.assertEqual(self.asked, [])                                                # 59 days later
        self.turn(DAY + timedelta(68), world)
        self.assertEqual(self.asked, [])                                                # the only one left is another hour, and it is 9 o'clock
        self.turn(DAY + timedelta(68), world, hour=20)
        self.assertEqual(self.asked, [("new:a0.ca", "usual")])
        with mock.patch.object(look_up, "sight", lambda: 3):                            # a scraper that sees more looks again at once
            self.turn(DAY + timedelta(69), world)
        self.assertEqual(len(self.asked), 2)

    def test_experiments_wait_for_the_second_look(self):
        self.employers(12)
        self.folder.mkdir(parents=True)
        old = {f"new:a{i}.ca": {"status": "failed", "day": "2027-01-04", "look": 3} for i in range(12)}
        (self.folder / "state.json").write_text(json.dumps({**old, "new:gone.ca": {"status": "failed", "day": "2027-01-04", "look": 3}}))
        (self.folder / f"recheck{look_up.LOOK}.json").write_text(json.dumps({"begun": "2027-01-03", "before": {}, "was": dict.fromkeys([*old, "new:gone.ca"], "failed")}))
        t = [0]

        def world(lead, method):
            t[0] += 1200
            return good(1) if method == "browser" else bad()
        _, doc = self.turn(DAY, world, clock=lambda: t[0])
        self.assertEqual((doc["recheck"]["now"]["failed"]["not yet"], doc["experiments"]["now"], len(self.asked)), (6, [], 7))        # the whole turn went to the second look
        self.turn(DAY, world, clock=lambda: t[0] / 1000)
        _, doc = self.turn(DAY + timedelta(1), world, clock=lambda: t[0] / 1000)
        self.assertEqual(doc["experiments"]["done"][-1]["result"], "won")                # "gone" left our lists: nobody waits for it
        self.assertEqual({m for _, m in self.asked[:12]}, {"usual"})

    def test_what_an_experiment_finds_by_the_old_way_or_the_new_is_not_lost(self):
        self.employers(8)
        seen = {}

        def world(lead, method):
            seen[lead["key"]] = seen.get(lead["key"], 0) + 1
            return good(1) if seen[lead["key"]] == 2 else bad()                          # by whichever way came first
        self.turn(DAY, world)
        _, doc = self.turn(DAY + timedelta(1), world)
        self.assertEqual(doc["counts"]["ready"], 8)

    def test_scouting_goes_before_and_its_employers_first(self):
        self.employers(2)

        class Scout:
            @staticmethod
            def turn(root, folder, minutes, say, today, known):
                self.asked.append(("scouting", minutes))
                return 5

            @staticmethod
            def pending(folder, root):
                return [{"key": f"new:{d}", "name": n, "domain": d, "start": ["https://s.ca/jobs"], "kind": "company", "location": "ON"}
                        for n, d in (("S", "s.ca"), ("A 1", "a1.ca"), ("No", "no.ca"))] + [{}]

            @staticmethod
            def report(folder, root):
                return {"passed": [str(root)]}
        (self.root / "discover" / "owner_choices.json").write_text(json.dumps({"new:no.ca": {"choice": "reject"}}))
        rules = {"scouting": {"on": True, "minutes": 20, "most": 50}}
        n, doc = self.turn(DAY, lambda lead, method: {"status": "watch"}, rules=rules, parts={"scripts.scout": Scout})
        self.assertEqual(self.asked[:4], [("scouting", 20), ("new:s.ca", "usual"), ("new:a0.ca", "usual"), ("new:a1.ca", "usual")])      # one we had, one that was rejected
        self.assertEqual((n, doc["scouted"], doc["counts"]["employers"]), (3 + 5, {"passed": [str(self.root)]}, 3))

    def test_a_broken_part_stops_nothing(self):
        self.employers(3)

        class Broken:
            def __getattr__(self, name):
                raise SyntaxError("odd")
        broken = Broken()
        self.use(broken)
        rules = {"scouting": {"on": True, "minutes": 20, "most": 50}}
        n, doc = self.turn(DAY, lambda lead, method: good(), rules=rules, parts={"scripts.scout": broken, "scripts.weekly_report": broken})
        self.assertEqual((n, doc["counts"], doc["found"]["new:a0.ca"]["rank"]), (3, {"employers": 3, "ready": 3}, 0))

    def test_the_weekly_report_stays_until_there_is_a_newer_one(self):
        self.employers(1)

        class Weekly:
            said = {"week": "2027-W01"}

            @classmethod
            def build(cls, folder, doc, root=None, today=None):
                assert doc["counts"]
                return cls.said
        world = lambda lead, method: good()                                             # noqa: E731
        self.assertEqual(self.turn(DAY, world, parts={"scripts.weekly_report": Weekly})[1]["report"], {"week": "2027-W01"})
        Weekly.said = None
        self.assertEqual(self.turn(DAY, world, parts={"scripts.weekly_report": Weekly})[1]["report"], {"week": "2027-W01"})

    def test_what_is_learned_is_worked_out_once_a_day(self):
        self.employers(1)
        for day in (DAY, DAY, DAY + timedelta(1)):
            self.turn(day, lambda lead, method: good())
        self.assertEqual(self.learned.studied, 2)

    def test_more_workers_are_compared_in_the_ordinary_looks(self):
        self.employers(300)
        t, busy, most, lock = [0.0], set(), [0], threading.Lock()

        def world(lead, method):
            with lock:
                busy.add(threading.get_ident())
                most[0] = max(most[0], len(busy))
                t[0] += 1
            return {"status": "watch"}
        _, doc = self.turn(DAY, world, parallel=2, clock=lambda: t[0], rules={"workers": {"searcher": {"least": 2, "most": 3}}, "experiments": {**RULES, "minutes": 1}})
        done = doc["experiments"]["done"][-1]                                           # those after it compare methods
        self.assertEqual((done["kind"], done["method"], done["new"]["employers"], done["old"]["employers"], doc["counts"]["watch"]), ("workers", "3 workers", 144, 144, 300))
        self.assertLessEqual(most[0], 3 * 7 + 2)                                        # a new group of helpers for each block, never more than three at once

    def test_damaged_files_of_the_searcher(self):
        self.employers(3)
        world = lambda lead, method: {"status": "watch"}                                # noqa: E731
        self.turn(DAY, world)
        self.turn(DAY, world)
        (self.folder / "state.json").write_text('{"new:a0.ca": {"sta')
        (self.folder / f"recheck{look_up.LOOK}.json").write_text("[")
        (self.folder / "found.json").write_text("")
        (self.where / "experiments.json").write_text("?")
        self.asked.clear()
        n, doc = self.turn(DAY + timedelta(1), world)
        self.assertEqual((n, doc["counts"]), (0, {"employers": 3, "watch": 3}))           # from the copy of the turn before
        (self.folder / "state.json").write_text(json.dumps({"new:a0.ca": {"status": "watch", "day": "2027-01-05", "look": 4}, "new:a1.ca": 5, "new:a2.ca": {"status": "watch"}}))
        self.assertEqual(self.turn(DAY + timedelta(1), world)[0], 2)


if __name__ == "__main__":
    unittest.main()
