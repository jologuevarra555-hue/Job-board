"""What the Improvement Manager remembers: pipeline/learned.py, its hook in pipeline/run.py and scripts/learned.py."""
import contextlib
import io
import json
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from pipeline import learned, run
from scripts import learned as command

TODAY = date(2027, 1, 10)


def put(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value if isinstance(value, str) else json.dumps(value), encoding="utf-8")


class Box(unittest.TestCase):
    def setUp(self):
        self.top = Path(tempfile.mkdtemp())
        self.where = self.top / "learned"

    def tries(self, results, method="usual", key="new:a.ca", site="a.ca", system="workday", cause="", day=TODAY, who="searcher"):
        """results: "+" good, "0" nothing, "-" failed."""
        for r in results:
            result = {"+": "good", "0": "nothing", "-": "failed"}[r]
            self.assertTrue(learned.note(who, key, site, system, method, result, cause if r == "-" else "", 3, 1.5, at=f"{day}T10:00:00+00:00", where=self.where))

    def study(self, **how):
        return learned.study(self.where, today=TODAY, **how)


class Folder(unittest.TestCase):
    def test_only_on_the_owners_computer(self):
        with mock.patch.dict(os.environ, {"JF_LEARNED": "", "JOB_FINDER_SCRAPER": ""}):
            self.assertIsNone(learned.folder())
            self.assertFalse(learned.note("searcher", "new:a.ca", "a.ca", "", "usual", "good"))
            self.assertEqual((list(learned.attempts()), learned.save({"methods": {"workday": ["browser"]}}, "x")), ([], 0))
            self.assertEqual((learned.undo(), learned.mark_good(), learned.last_good()), (0, 0, 0))
            self.assertEqual(learned.load(), learned.study())
            self.assertEqual(learned.summary(), {"version": 0, "good": 0, "attempts": {}, "best": {}, "last": []})
            os.environ["JOB_FINDER_SCRAPER"] = "1"
            with mock.patch.object(learned, "WORK", Path(tempfile.mkdtemp())):
                self.assertEqual(learned.folder(), learned.WORK / "learned")
            with mock.patch.object(learned, "WORK", Path("/nowhere/at/all")):
                self.assertIsNone(learned.folder())
            os.environ["JF_LEARNED"] = "/some/where"
            self.assertEqual(learned.folder(), Path("/some/where"))


class Attempts(Box):
    def test_a_try_is_one_line_with_the_agreed_words(self):
        at = datetime(2027, 1, 3, 20, 0, tzinfo=timezone(timedelta(hours=-5)))
        self.assertTrue(learned.note("searcher", "new:a.ca", "a.ca", "workday", "reader:sf_xml", "failed", "robot\ncheck", None, 2.25, at=at, where=self.where))
        text = (self.where / "attempts-searcher-2027-01.jsonl").read_text()
        self.assertEqual(text.count("\n"), 1)
        self.assertEqual(json.loads(text), {"at": "2027-01-04T01:00:00+00:00", "who": "searcher", "key": "new:a.ca", "site": "a.ca", "system": "workday", "method": "reader:sf_xml",
                                            "result": "failed", "cause": "robot check", "jobs": 0, "seconds": 2.2})

    def test_words_that_are_not_agreed_are_not_written(self):
        for who, method, result in (("searcher", "magic", "good"), ("searcher", "usual", "fine"), ("../x", "usual", "good"), ("Searcher 1", "usual", "good"),
                                    ("searcher", None, "good")):
            self.assertFalse(learned.note(who, "k", "a.ca", "", method, result, where=self.where))
        self.assertFalse(learned.note("searcher", "k", "a.ca", "", "usual", "good", at="yesterday", where=self.where))
        self.assertEqual(list(learned.attempts(self.where)), [])

    def test_several_at_once_lose_nothing(self):
        with ThreadPoolExecutor(8) as pool:
            list(pool.map(lambda n: learned.note("searcher", f"new:{n}", "a.ca", "", "usual", "good", at="2027-01-03", where=self.where), range(300)))
        self.assertEqual(len({a["key"] for a in learned.attempts(self.where)}), 300)

    def test_broken_lines_are_skipped_and_the_next_one_is_whole(self):
        self.tries("+")
        file = self.where / "attempts-searcher-2027-01.jsonl"
        file.write_bytes(file.read_bytes() + b'[1]\n{"at": 5}\n\xff\xfe\n{"at":"2027-01-1')             # the last one cut off by a power cut
        self.tries("-", cause="robot check")
        self.assertEqual([a["result"] for a in learned.attempts(self.where)], ["good", "failed"])

    def test_since_and_who(self):
        self.tries("+", day=date(2026, 11, 5))
        self.tries("-", day=date(2027, 1, 5))
        self.tries("0", day=date(2027, 1, 6), who="collector")
        said = lambda **how: [a["result"] for a in learned.attempts(self.where, **how)]  # noqa: E731
        self.assertEqual(said(), ["good", "nothing", "failed"])
        self.assertEqual(said(since=date(2027, 1, 6)), ["nothing"])
        self.assertEqual(said(since="2026-12-01", who="searcher"), ["failed"])

    def test_old_months_go_when_a_new_one_begins_but_only_the_programs_own(self):
        for month in (1, 6, 7, 12):
            self.tries("+", day=date(2026, month, 5))
        self.tries("+", day=date(2026, 1, 5), who="collector")
        self.tries("+")
        self.assertEqual(sorted(f.name for f in self.where.iterdir()), ["attempts-collector-2026-01.jsonl", "attempts-searcher-2026-12.jsonl", "attempts-searcher-2027-01.jsonl"])

    def test_a_clock_that_is_wrong_for_a_moment_deletes_nothing(self):
        months = lambda: [f.name[18:25] for f in sorted(self.where.iterdir())]                    # noqa: E731
        for month in (9, 10, 11, 12):
            self.tries("+", day=date(2026, month, 5))
        self.tries("+", day=date(2031, 5, 1))
        self.assertEqual(months(), ["2026-09", "2026-10", "2026-11", "2026-12", "2031-05"])
        self.tries("+", day=date(2027, 4, 1))                                                     # the clock is right again: what is old goes as always
        self.assertEqual(months(), ["2026-11", "2026-12", "2027-04", "2031-05"])

    def test_a_file_that_grew_too_large_counts_alike_tries_of_a_day_together(self):
        with mock.patch.object(learned, "LARGEST", 4000):
            self.tries("-" * 4, cause="robot check")
            self.tries("+" * 60)
            rows = list(learned.attempts(self.where))
            self.assertLess(len(rows), 30)
            self.assertEqual(sum(a.get("times", 1) for a in rows), 64)
            self.assertEqual(learned.summary(self.where)["attempts"], {"searcher": 64})
            for n in range(100):                                       # nothing alike: the oldest go
                self.tries("+", key=f"new:{n}.ca")
            self.assertLess((self.where / "attempts-searcher-2027-01.jsonl").stat().st_size, 4300)
            self.assertEqual(list(learned.attempts(self.where))[-1]["key"], "new:99.ca")

    def test_a_full_disk_stops_nothing(self):
        put(self.top / "file", "x")
        self.assertFalse(learned.note("searcher", "k", "a.ca", "", "usual", "good", where=self.top / "file" / "learned"))
        self.tries("+")
        with mock.patch.object(learned.os, "fsync", side_effect=OSError("No space left on device")):
            self.assertEqual(learned.save({"methods": {"workday": ["browser"]}}, "x", self.where), 0)
        self.assertEqual(learned.load(self.where)["methods"], {})
        self.assertGreater(learned.save({"methods": {"workday": ["browser"]}}, "x", self.where), 0)


class TheHook(Box):
    SOURCE = {"id": "town", "adapter": "workday", "official_domain": "www.Town.ca", "url": "https://town.wd3.myworkdayjobs.com/x"}

    def read(self, result, who="collector"):
        with mock.patch.dict(os.environ, {"JF_LEARNED": str(self.where), "JF_WHO": who}), mock.patch.object(run, "_run_source", side_effect=[result]):
            try:
                return run.run_source(self.SOURCE, self.top)
            finally:
                self.rows = list(learned.attempts(self.where))

    def test_the_collectors_reading_is_noted(self):
        result = run.RunResult("ok", "2 postings", [{"listed_now": True}, {}, {"listed_now": False}])
        self.assertIs(self.read(result), result)
        self.assertEqual({k: self.rows[0][k] for k in ("who", "key", "site", "system", "method", "result", "cause", "jobs")},
                         {"who": "collector", "key": "town", "site": "town.ca", "system": "workday", "method": "usual", "result": "good", "cause": "", "jobs": 2})
        self.read(run.RunResult("fetch_failed", "https://town.ca/jobs: HTTP 404. Kept 5 existing postings unchanged."))
        self.assertEqual((self.rows[-1]["result"], self.rows[-1]["cause"], self.rows[-1]["jobs"]), ("failed", "page not there", 0))
        self.read(run.RunResult("no_postings_found", "The page loaded but no postings were found."))
        self.assertEqual((self.rows[-1]["result"], self.rows[-1]["cause"]), ("nothing", ""))

    def test_a_crash_is_noted_and_goes_on_to_the_caller(self):
        with self.assertRaises(KeyError):
            self.read(KeyError("x"))
        self.assertEqual(self.rows[0]["result"], "failed")

    def test_the_searchers_trials_are_not_counted_here(self):
        self.read(run.RunResult("ok"), who="")
        self.assertEqual(self.rows, [])

    def test_a_fault_in_remembering_never_reaches_the_collection(self):
        with mock.patch.object(learned, "note", side_effect=RuntimeError):
            self.assertEqual(self.read(run.RunResult("ok")).status, "ok")


class Versions(Box):
    def save(self, *methods):
        return learned.save({**learned.load(self.where), "methods": {"workday": list(methods)}}, f"now {methods[0]}", self.where)

    def test_every_change_is_a_new_version_and_no_change_is_none(self):
        self.assertEqual((self.save("browser"), self.save("browser"), self.save("slow")), (1, 1, 2))
        now = learned.load(self.where)
        self.assertEqual((now["version"], now["from"], now["why"], now["methods"]), (2, 1, "now slow", {"workday": ["slow"]}))
        self.assertEqual([v["version"] for v in learned.versions(self.where)], [1, 2])

    def test_undo_goes_back_step_by_step_and_forward_again(self):
        for m in ("browser", "slow", "sitemap"):
            self.save(m)
        self.assertEqual(learned.undo(self.where), 2)
        self.assertEqual(learned.load(self.where)["methods"], {"workday": ["slow"]})
        self.assertEqual(self.save("other hour"), 4)                     # made from 2: number 3 is never used again
        self.assertEqual([learned.undo(self.where) for _ in range(4)], [2, 1, 0, 0])
        self.assertEqual(learned.load(self.where), learned.load(self.top / "empty"))
        self.assertEqual((learned.undo(self.where, 3), learned.undo(self.where, 9), learned.undo(self.where, -1)), (3, 3, 3))
        self.assertEqual(learned.summary(self.where)["last"][0]["why"], "went back from version 0")
        self.assertEqual(len(learned.versions(self.where)), 4)

    def test_what_was_built_on_an_undone_version_is_not_saved(self):
        self.save("browser")
        self.save("slow")
        held = learned.load(self.where)
        learned.undo(self.where)
        self.assertEqual(learned.save({**held, "methods": {"workday": ["sitemap"]}}, "x", self.where), 1)

    def test_the_last_good_version(self):
        self.save("browser")
        self.assertEqual((learned.last_good(self.where), learned.mark_good(self.where), learned.mark_good(self.where)), (0, 1, 1))
        self.save("slow")
        self.assertEqual(learned.undo(self.where, learned.last_good(self.where)), 1)
        self.assertEqual((self.where / "moves.jsonl").read_text().count('"good"'), 1)

    def test_the_number_of_a_lost_file_is_not_used_again(self):
        """Else the new one would count as good, because the lost one was."""
        for m in ("browser", "slow", "sitemap"):
            self.save(m)
        learned.mark_good(self.where)
        for n in (2, 3):
            (self.where / f"learned-000{n}.json").unlink()
        self.assertEqual((learned.load(self.where)["version"], self.save("other hour"), learned.last_good(self.where)), (1, 4, 0))

    def test_damaged_files_make_room_for_the_version_before(self):
        for m in ("browser", "slow", "sitemap"):
            self.save(m)
        put(self.where / "learned-0003.json", '{"methods": {"work')
        self.assertEqual(learned.load(self.where)["version"], 2)
        put(self.where / "learned-0002.json", {"methods": {"workday": ["slow", "magic", 5], "x": 7}, "kept": "no", "rhythm": {"a": "b", "c": 2, "d": None}, "choices": []})
        now = learned.load(self.where)
        self.assertEqual((now["methods"], now["kept"], now["rhythm"], now["choices"]), ({"workday": ["slow"]}, [], {"c": 2}, {"flags": {}, "systems": {}}))
        self.assertEqual(self.save("browser"), 4)                        # a damaged one is not written over
        (self.where / "moves.jsonl").write_bytes(b"\x00\xff{\n[]\n{}\n")
        self.assertEqual(learned.load(self.where)["version"], 4)         # without the list of moves, the newest
        for file in self.where.iterdir():
            file.write_bytes(b"[[[")
        self.assertEqual((learned.load(self.where)["version"], learned.undo(self.where), learned.last_good(self.where)), (0, 0, 0))
        self.assertEqual(learned.summary(self.where)["version"], 0)


class Methods(Box):
    def test_the_best_share_goes_first_once_there_are_enough_tries(self):
        self.tries("--------++", key="new:x.ca", site="")
        self.tries("+++++++++", method="browser", key="new:x.ca", site="")
        self.assertEqual(self.study()["methods"], {"workday": ["usual"]})             # nine tries say nothing yet
        self.tries("-", method="browser", key="new:x.ca", site="")
        self.tries("-" * 10, method="slow", key="new:x.ca", site="")                      # never good: left out
        self.assertEqual(self.study()["methods"], {"workday": ["browser", "usual"]})

    def test_the_usual_way_goes_first_unless_another_is_clearly_better(self):
        self.tries("+" * 19 + "-", site="")
        self.tries("+" * 10, method="browser", site="")
        self.assertEqual(self.study()["methods"]["workday"], ["usual", "browser"])

    def test_recent_tries_count_more(self):
        self.tries("+" * 10, site="", day=TODAY - timedelta(days=120))
        self.tries("-" * 10, site="", day=TODAY)
        self.tries("++++------", method="sitemap", site="")
        self.assertEqual(self.study()["methods"]["workday"], ["sitemap", "usual"])

    def test_a_site_has_its_own_order_only_when_it_says_something(self):
        self.tries("--", system="")
        self.tries("++", system="", method="sitemap")
        self.tries("++", system="", site="b.ca", key="new:b.ca")
        self.assertEqual(self.study()["methods"], {"site:a.ca": ["sitemap"]})
        self.tries("+" * 10, method="browser", site="")
        self.tries("-" * 10, site="", key="new:c.ca")
        self.tries("++", site="d.ca", key="new:d.ca")
        self.assertEqual(self.study()["methods"]["site:d.ca"], ["usual"])             # its system begins with the browser, which this one does not need

    def test_what_helped_after_a_failure(self):
        for n in range(10):
            self.tries("-", key=f"new:{n}", site="", system="", cause="robot check")
            self.tries("-", key=f"new:{n}", site="", system="", cause="robot check")
            self.tries("+", key=f"new:{n}", site="", system="", method="browser")
        self.assertEqual(self.study()["methods"], {"cause:robot check": ["browser"]})

    def test_what_was_undone_is_only_learned_again_from_new_tries(self):
        self.tries("-" * 10 + "++", site="", day=date(2026, 12, 20))
        self.tries("+" * 10, method="browser", site="", day=date(2026, 12, 20))
        new = self.study()
        self.assertIn("the browser works best for workday", new["why"])
        self.assertEqual(learned.save(new, new["why"], self.where), 1)
        self.assertEqual(learned.undo(self.where), 0)
        self.assertEqual(self.study()["methods"], {})
        for method, results in (("usual", "-" * 10 + "++"), ("browser", "+" * 10)):
            for r in results:
                learned.note("searcher", "new:x", "", "workday", method, {"+": "good", "-": "failed"}[r], where=self.where)
        self.assertEqual(self.study()["methods"]["workday"], ["browser", "usual"])

    def test_an_undo_holds_and_learning_goes_on_when_the_clock_was_wrong(self):
        at = lambda day: mock.patch.object(learned, "_now", lambda: f"{day}T12:00:00+00:00")       # noqa: E731
        for wrong in ("2031-05-01", "2015-01-01"):
            self.where = self.top / wrong
            self.tries("-" * 10, site="", day=date(2026, 12, 20))
            self.tries("+" * 10, method="browser", site="", day=date(2026, 12, 20))
            with at("2026-12-21"):
                self.assertEqual(learned.save(self.study(), "x", self.where), 1)
            with at(wrong):
                self.assertEqual(learned.undo(self.where), 0)
            self.assertEqual(self.study()["methods"], {}, wrong)                                  # not again from the same tries
            self.tries("-" * 10, site="", day=date(2027, 1, 5))
            self.tries("+" * 10, method="browser", site="", day=date(2027, 1, 5))
            self.assertEqual(self.study()["methods"], {"workday": ["browser"]}, wrong)

    def test_the_order_of_what_to_try(self):
        said = {"methods": {"workday": ["slow", "usual"], "site:a.ca": ["sitemap"], "cause:robot check": ["browser"], "njoyn": ["usual"]},
                "kept": [{"cause": "robot check", "system": "workday", "method": "other hour"}, {"cause": "moved", "system": "", "method": "reader:x"}]}
        self.assertEqual(learned.best_methods(said, "workday", "a.ca", "robot check"), ["sitemap", "other hour", "slow", "usual", "browser"])
        self.assertEqual(learned.best_methods(said, "njoyn", "b.ca", "robot check"), ["browser", "usual"])
        self.assertEqual(learned.best_methods(said, "", "", "moved"), ["reader:x", "usual"])
        self.assertEqual((learned.best_methods({}, "", "", ""), learned.best_methods(learned.load(self.where), "workday", "a.ca", "")), (["usual"], ["usual"]))

    def test_what_the_experiments_keep_stays(self):
        kept = [{"cause": "robot check", "system": "", "method": "browser", "since": "2027-01-02", "numbers": [1, 2]}]
        learned.save({"kept": kept}, "an experiment won", self.where)
        self.tries("+" * 10)
        new = self.study()
        self.assertEqual((new["kept"], learned.save(new, new["why"], self.where)), (kept, 2))


class RhythmAndChoices(Box):
    def saved(self, name, **days):
        text = 'the "first_seen": "2027-01-09"'                       # words of a posting do not count
        jobs = [{"first_seen": f"{d[1:].replace('_', '-')}T08:00:00+00:00", "document_text": text} for d, n in days.items() for _ in range(n)]
        put(self.top / "data" / "raw" / name / "postings.json", json.dumps({"postings": jobs}, indent=2))

    def test_new_jobs_a_week(self):
        self.saved("busy", d2026_06_01=50, d2026_12_01=10, d2027_01_05=14)
        self.saved("lately", d2026_12_13=40, d2026_12_27=300, d2026_12_28=4)      # a long list: in the first two weeks we find what was there already
        self.saved("filling", d2026_12_24=400, d2026_12_25=1200, d2027_01_02=900)
        self.saved("quiet", d2026_06_01=50)
        self.saved("new", d2027_01_08=30)
        put(self.top / "data" / "raw" / "broken" / "postings.json", '{"first_seen": "2026-99-99')
        new = self.study(root=self.top)
        self.assertEqual(new["rhythm"], {"busy": 3.0, "lately": 2.0})
        self.assertIn("how often 2 employers post jobs", new["why"])
        learned.save(new, new["why"], self.where)
        self.saved("quiet", d2026_06_01=50, d2027_01_05=8)
        self.assertNotIn("quiet", self.study(root=self.top)["rhythm"])                # counted once a week
        self.assertIn("quiet", learned.study(self.where, self.top, TODAY + timedelta(days=7))["rhythm"])
        with mock.patch.object(learned, "_now", lambda: f"{TODAY}T12:00:00+00:00"):
            learned.undo(self.where)
        self.assertEqual(self.study(root=self.top)["rhythm"], {})                     # an undo holds for a week
        self.assertIn("quiet", learned.study(self.where, self.top, TODAY + timedelta(days=7))["rhythm"])

    def test_a_rhythm_counted_while_the_clock_was_wrong_is_counted_again(self):
        self.saved("busy", d2026_06_01=50, d2027_01_05=16)
        for day, rhythm in (("2031-05-01", 2.0), ("2027-01-11", 99.0), ("2027-01-08", 99.0)):     # tomorrow: another time zone
            self.where = self.top / day
            learned.save({"rhythm": {"busy": 99.0}, "rhythm_day": day}, "x", self.where)
            self.assertEqual(self.study(root=self.top)["rhythm"], {"busy": rhythm}, day)

    def test_in_the_box_the_collectors_own_copy_is_used(self):
        self.saved("busy", d2026_06_01=50, d2027_01_05=16)
        (self.top / "live").mkdir()
        (self.top / "data").rename(self.top / "live" / "data")
        self.assertEqual(self.study(root=self.top / "find")["rhythm"], {"busy": 2.0})

    def test_the_owners_choices(self):
        flags = ["another name on the board", "title: Join Us", "title: Careers"]
        said = {f"new:{n}": {"choice": "reject", "system": "bamboohr", "flags": flags} for n in range(3)}
        said |= {"new:x": {"choice": "approve", "system": "workday", "flags": []}, "new:y": {"choice": "same", "system": "workday", "to": "y.ca"}}
        put(self.top / "discover" / "owner_choices.json", {**said, "new:z": {"choice": "approve", "flags": 7}, "q": 5})
        new = self.study(root=self.top)
        self.assertEqual(new["choices"], {"flags": {"another name on the board": [0, 3], "title": [0, 3]}, "systems": {"bamboohr": [0, 3], "workday": [1, 0]}})
        learned.save(new, new["why"], self.where)
        for damaged in ("{", "[]"):
            put(self.top / "discover" / "owner_choices.json", damaged)
            self.assertEqual(self.study(root=self.top)["choices"], new["choices"])

    def test_the_order_for_the_owner_and_the_warnings(self):
        said = {"choices": {"flags": {"another name on the board": [1, 4], "title": [1, 1], "its website moved": [5, 0]},
                            "systems": {"bamboohr": [9, 1], "one_page": [1, 2], "njoyn": [0, 2]}}}

        def row(status, jobs, system="workday", *flags):
            return {"status": status, "entry": {"adapter": system}, "trial": {"jobs": jobs, "flags": list(flags)}}

        order = [row("ready", 50, "bamboohr"), row("ready", 50), row("read", 50, "workday", "its website moved from a.ca to b.ca"), row("ready", 2),
                 row("read", 50, "workday", "title: Join Us"), row("read", 50, "workday", "another name on the board"), row("empty", 0)]
        ranks = [learned.rank(r, said) for r in order]
        self.assertEqual(ranks, sorted(ranks, reverse=True))
        self.assertEqual(len(set(ranks)), len(ranks))
        self.assertEqual(learned.warnings(order[5], said), ["You usually reject job boards with another employer's name (4 of 5)."])
        self.assertEqual(learned.warnings(row("ready", 1, "one_page"), said), ["You usually reject employers that use one_page (2 of 3)."])
        self.assertEqual(learned.warnings(row("ready", 1, "njoyn"), said), [])                 # two choices say nothing yet
        for odd in ({}, None, {"trial": [], "entry": 5}, {"status": "ready", "trial": {"jobs": "9", "flags": "x"}}):
            learned.rank(odd, {}), learned.warnings(odd, None)


class Shown(Box):
    def run_it(self, *args):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = command.main(["--folder", str(self.where), *args])
        return code, out.getvalue()

    def test_the_block_for_found_json(self):
        self.tries("+" * 12)
        self.tries("+", who="collector")
        new = self.study()
        learned.save(new, new["why"], self.where)
        learned.mark_good(self.where)
        self.assertEqual(learned.summary(self.where), {"version": 1, "good": 1, "attempts": {"collector": 1, "searcher": 12}, "best": {"workday": "usual"},
                                                       "last": [{"version": 1, "day": learned._now()[:10], "why": "From 13 attempts: a new order of methods in 1 case."}]})
        self.tries("+")
        self.assertEqual(learned.summary(self.where)["attempts"]["searcher"], 13)

    def test_the_command(self):
        self.assertIn("everything goes the usual way", self.run_it()[1])
        self.assertEqual(self.run_it("undo")[0], 0)
        self.assertIn("no version yet", self.run_it("versions")[1])
        learned.save({"methods": {"workday": ["browser", "usual"], "site:a.ca": ["slow"], "cause:robot check": ["reader:sf_xml"]}, "rhythm": {"town": 12, "b": 3},
                      "kept": [{"method": "slow", "cause": "x", "system": ""}], "choices": {"flags": {"title": [1, 2]}, "systems": {"bamboohr": [3, 0]}}},
                     "a first lesson", self.where)
        text = self.run_it()[1]
        for said in ("Version 1", "a first lesson", "the browser, then the usual way", "the reader for sf_xml", "1 website has", "town 12, b 3", "approved 1, rejected 2",
                     "scraper undo"):
            self.assertIn(said, text)
        learned.save({**learned.load(self.where), "methods": {}}, "a second", self.where)
        self.assertEqual(self.run_it("undo")[0], 0)
        self.assertIn("IN USE", self.run_it("versions")[1].splitlines()[0])
        self.assertEqual((self.run_it("undo", "9")[0], self.run_it("undo", "1")[0], self.run_it("undo", "2")[0]), (1, 0, 0))
        self.assertEqual(learned.load(self.where)["version"], 2)
        self.run_it("undo", "0")
        self.assertEqual(learned.load(self.where)["version"], 0)

    def test_elsewhere_it_says_where_it_works(self):
        with mock.patch.dict(os.environ, {"JF_LEARNED": "", "JOB_FINDER_SCRAPER": ""}), contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(command.main([]), 1)
        self.assertIn("on the computer that collects", out.getvalue())


if __name__ == "__main__":
    unittest.main()
