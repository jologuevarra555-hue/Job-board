"""Scheduled collection honours "enabled" (Add job source, step 4): one fetch step for every enabled source, paused
sources skipped with their saved jobs kept, and Normalize not treating a paused source as a problem.
Every test works in a temporary folder with FAKE fetches: nothing goes to the internet and data/ is never touched."""
import io
import json
import os
import re
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path
from unittest import mock

from pipeline import cli
from pipeline.normalize import normalize_all
from pipeline.run import RunResult
from pipeline.sources import ADAPTERS

REPO = Path(__file__).resolve().parent.parent
WORKFLOW = (REPO / ".github" / "workflows" / "collect-jobs.yml").read_text()


def write_sources(root, sources):
    (root / "sources.json").write_text(json.dumps({"sources": sources}))


SOURCES = [{"id": "a", "company": "Alpha", "adapter": "vpd_civilian", "url": "https://a.example/"},
           {"id": "b", "company": "Beta", "adapter": "vpd_civilian", "url": "https://b.example/", "enabled": False},
           {"id": "c", "company": "Gamma", "adapter": "vpd_civilian", "url": "https://c.example/", "enabled": True},
           {"id": "d", "company": "Delta", "adapter": "vpd_civilian", "url": "https://d.example/"}]


class FetchEnabled(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        write_sources(self.root, SOURCES)
        self.called = []

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def run_with(self, outcomes):
        def fake(source, out_root, delay=1.0, **kw):
            self.called.append(source["id"])
            o = outcomes[source["id"]]
            if isinstance(o, Exception):
                raise o
            return RunResult(o, f"{source['id']} said {o}")
        with redirect_stderr(io.StringIO()):
            return cli.fetch_enabled(self.root, run=fake, say=lambda *a, **k: None)

    def test_paused_sources_are_skipped_and_others_all_run(self):
        rows, any_ok, any_failed = self.run_with({"a": "ok", "c": "fetch_failed", "d": RuntimeError("collector broke")})
        self.assertEqual(sorted(self.called), ["a", "c", "d"])                         # b is paused; a crash in d still ran it
        self.assertEqual([(r[0], r[2]) for r in rows], [("a", "success"), ("b", "paused"), ("c", "failure"), ("d", "failure")])
        self.assertTrue(any_ok and any_failed)
        self.assertIn("RuntimeError: collector broke", rows[3][3])
        self.assertIn("saved jobs are kept", rows[1][3])

    def test_a_crash_in_one_source_does_not_stop_the_next(self):
        rows, any_ok, any_failed = self.run_with({"a": RuntimeError("x"), "c": "ok", "d": "ok"})
        self.assertEqual(sorted(self.called), ["a", "c", "d"])
        self.assertTrue(any_ok and any_failed)

    def test_all_paused_or_failed(self):
        write_sources(self.root, [dict(s, enabled=False) for s in SOURCES])
        rows, any_ok, any_failed = self.run_with({})
        self.assertEqual((self.called, any_ok, any_failed), ([], False, False))
        self.assertTrue(all(r[2] == "paused" for r in rows))

    def test_each_employer_that_was_read_is_announced_for_saving(self):
        fake = lambda s, out_root, delay=1.0, **kw: RunResult("ok" if s["id"] == "a" else "fetch_failed", "msg")
        done = []
        cli.fetch_enabled(self.root, run=fake, say=lambda *a, **k: None, on_read=done.append)
        self.assertEqual(done, ["a"])                                          # a failed one keeps its saved jobs

    def test_the_command_writes_the_summary_and_step_outputs(self):
        summary, outputs = self.root / "summary.md", self.root / "outputs.txt"
        fake = lambda s, out_root, delay=1.0, **kw: RunResult("ok" if s["id"] == "a" else "fetch_failed", "msg")
        with mock.patch.object(cli, "ROOT", self.root), mock.patch.object(cli, "run_source", fake), \
             mock.patch.dict(os.environ, {"GITHUB_OUTPUT": str(outputs)}), redirect_stdout(io.StringIO()):
            code = cli.main(["fetch-enabled", "--summary", str(summary), "--delay", "0"])
        self.assertEqual(code, 1)                                              # a failure turns the step red
        text = summary.read_text()
        self.assertIn("- Fetch Alpha: success", text)
        self.assertIn("- Fetch Beta: paused", text)
        self.assertIn("- Fetch Gamma: failure (\\[fetch\\_failed\\] msg)", text)   # shown as [fetch_failed] msg
        self.assertEqual(outputs.read_text(), "any_ok=true\nfailed=c,d\n")

    def test_success_everywhere_exits_cleanly(self):
        fake = lambda s, out_root, delay=1.0, **kw: RunResult("ok", "fine")
        with mock.patch.object(cli, "ROOT", self.root), mock.patch.object(cli, "run_source", fake), \
             mock.patch.dict(os.environ, {"GITHUB_OUTPUT": ""}), redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(["fetch-enabled"]), 0)

    def test_every_listed_source_has_a_collector(self):
        for s in cli.load_sources().values():
            self.assertIn(s["adapter"], ADAPTERS, s["id"])


class ReviewFindings(unittest.TestCase):
    """Regression tests for the independent review of 209f48a."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_bad_ids_and_enabled_values_are_refused(self):
        for bad in ({"id": "b\nany_ok=true"}, {"id": "x$(curl evil)"}, {"id": "Calgary"}, {"id": ""}, {},
                    {"id": "a", "enabled": "false"}, {"id": "a", "enabled": 0}):
            write_sources(self.root, [dict(SOURCES[0]), dict(SOURCES[3], **bad)] if bad else [SOURCES[0], {}])
            with self.assertRaises(ValueError, msg=bad):
                cli.load_sources(self.root)
        write_sources(self.root, [SOURCES[0], SOURCES[0]])
        with self.assertRaises(ValueError):
            cli.load_sources(self.root)

    def test_a_bad_sources_file_writes_no_outputs(self):
        write_sources(self.root, [dict(SOURCES[0], id="b\nany_ok=true")])
        outputs = self.root / "outputs.txt"
        outputs.write_text("")
        with mock.patch.object(cli, "ROOT", self.root), mock.patch.dict(os.environ, {"GITHUB_OUTPUT": str(outputs)}):
            with self.assertRaises(ValueError):
                cli.main(["fetch-enabled"])
        self.assertEqual(outputs.read_text(), "")                               # so Normalize is skipped

    def test_summary_lines_stay_on_one_line_and_inert(self):
        write_sources(self.root, SOURCES)
        summary = self.root / "s.md"
        fake = lambda s, out_root, delay=1.0, **kw: RunResult("fetch_failed", "HTTP 500\n### Injected\n[click](https://evil.example)")
        with mock.patch.object(cli, "ROOT", self.root), mock.patch.object(cli, "run_source", fake), \
             mock.patch.dict(os.environ, {"GITHUB_OUTPUT": ""}), redirect_stdout(io.StringIO()):
            cli.main(["fetch-enabled", "--summary", str(summary)])
        lines = summary.read_text().splitlines()
        self.assertEqual(len(lines), 4)
        self.assertTrue(all(line.startswith("- Fetch ") for line in lines))
        self.assertNotIn("[click](", summary.read_text())
        self.assertNotIn("\n###", summary.read_text())

    def test_a_collector_that_exits_does_not_stop_the_others(self):
        write_sources(self.root, SOURCES)
        called = []

        def fake(s, out_root, delay=1.0, **kw):
            called.append(s["id"])
            if s["id"] == "a":
                raise SystemExit(3)
            return RunResult("ok", "fine")
        with redirect_stderr(io.StringIO()):
            rows, any_ok, any_failed = cli.fetch_enabled(self.root, run=fake, say=lambda *a, **k: None)
        self.assertEqual(sorted(called), ["a", "c", "d"])      # several sources run at once
        self.assertTrue(any_ok and any_failed)

    def test_the_failed_list_reaches_the_script_only_as_data(self):
        block = WORKFLOW[WORKFLOW.index("- name: Report problems"):]
        self.assertIn("FAILED_SOURCES: ${{ steps.fetch.outputs.failed }}", block)
        script = block[block.index("run: |"):]
        self.assertNotIn("steps.fetch.outputs.failed", script)


class NormalizeKeepsPausedSources(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def raw(self, sid):
        d = self.root / "raw" / sid
        d.mkdir(parents=True)
        (d / "postings.json").write_text(json.dumps({"retrieved_at": "2026-10-16T00:00:00+00:00", "postings": [{
            "canonical_url": f"https://{sid}.example/job/1", "title": "Clerk", "posting_url": f"https://{sid}.example/job/1",
            "listing_url": f"https://{sid}.example/", "first_seen": "2026-10-01T00:00:00+00:00",
            "last_seen": "2026-10-15T00:00:00+00:00", "listed_now": True, "document_text": "Clerk. Closing date: October 30, 2026."}]}))

    def test_a_paused_source_without_raw_data_is_not_a_problem(self):
        self.raw("a")
        res = normalize_all(self.root, [{"id": "a", "company": "A"}, {"id": "b", "company": "B", "enabled": False}])
        self.assertEqual(res.problems, [])
        # A new source whose first fetch has not worked yet is not a problem for normalize either (since 2026-12-16):
        # the fetch step already reports why, and its jobs appear once a fetch works.
        with redirect_stdout(io.StringIO()):
            res = normalize_all(self.root, [{"id": "a", "company": "A"}, {"id": "c", "company": "C"}])
        self.assertEqual(res.problems, [])

    def test_a_paused_source_keeps_its_jobs(self):
        self.raw("a")
        self.raw("b")
        res = normalize_all(self.root, [{"id": "a", "company": "A"}, {"id": "b", "company": "B", "enabled": False}])
        jobs = json.loads((self.root / "normalized" / "jobs.json").read_text())["jobs"]
        self.assertEqual(sorted(j["source_id"] for j in jobs), ["a", "b"])
        self.assertEqual(res.problems, [])


class Workflow(unittest.TestCase):
    """The Collect jobs workflow: one fetch step for every enabled source; everything else as before."""

    def test_one_fetch_step_for_every_enabled_source(self):
        self.assertEqual(WORKFLOW.count("python -m pipeline.cli fetch-enabled"), 1)
        self.assertIsNone(re.search(r"pipeline\.cli fetch (vpd|edmonton|alberta|calgary)", WORKFLOW))
        self.assertNotRegex(WORKFLOW, r"steps\.fetch_(vpd|edmonton|alberta|calgary)")

    def test_normalize_runs_when_any_source_was_fetched(self):
        block = WORKFLOW[WORKFLOW.index("- name: Normalize"):WORKFLOW.index("- name: Filter")]
        self.assertIn("if: steps.fetch.outputs.any_ok == 'true'", block)
        self.assertIn("continue-on-error: true", block)

    def test_failures_are_still_reported_and_turn_the_run_red(self):
        block = WORKFLOW[WORKFLOW.index("- name: Report problems"):]
        self.assertIn("steps.fetch.outcome == 'failure'", block)
        self.assertIn("exit 1", block)
        self.assertIn('cat "$RUNNER_TEMP/fetch-summary.md"', WORKFLOW)

    def test_the_rest_is_unchanged(self):
        import re
        self.assertNotIn("cron:", WORKFLOW)                     # the owner's computer collects (2026-12-30): only by hand here
        self.assertIn("workflow_dispatch:", WORKFLOW)
        self.assertRegex(WORKFLOW, r"timeout-minutes: (1[5-9]|[2-9]\d|1[01]\d|120)\b")    # with a time limit (90 since 2026-12-15)
        for line in ("permissions:\n  contents: write", "cancel-in-progress: false",
                     "run: python -m unittest discover -s tests -t .", "run: python -m pipeline.cli normalize",
                     "run: python -m pipeline.filter_cli run", "run: python scripts/save_data.py"):
            self.assertIn(line, WORKFLOW, line)


if __name__ == "__main__":
    unittest.main()


class FetchBudget(unittest.TestCase):
    def test_sources_not_started_in_time_wait_for_the_next_run(self):
        from pipeline.run import RunResult
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "sources.json").write_text(json.dumps({"sources": [
                {"id": "a", "company": "A", "url": "https://a.ca/", "lane": "one"},
                {"id": "b", "company": "B", "url": "https://b.ca/", "lane": "one"}]}))
            now = [0.0]

            def fake(s, out, delay):
                now[0] += 2 * 60 * 60                               # the first source takes two hours
                return RunResult("ok", "fine")
            rows, any_ok, any_failed = cli.fetch_enabled(Path(tmp), run=fake, say=lambda *a, **k: None, clock=lambda: now[0])
        self.assertEqual([r[2] for r in rows], ["success", "failure"])
        self.assertIn("out_of_time", rows[1][3])

    def test_between_sites_too_the_one_that_waited_longest_goes_first(self):
        order, now = [], [0.0]
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "sources.json").write_text(json.dumps({"sources": [
                {"id": i, "company": i, "url": f"https://{i}.ca/"} for i in ("recent", "older", "never")]}))
            for i, day in (("recent", 22), ("older", 20)):
                (Path(tmp) / "data/raw" / i).mkdir(parents=True)
                (Path(tmp) / "data/raw" / i / "postings.json").write_text(json.dumps({"retrieved_at": f"2026-12-{day}T04:00:00Z"}))

            def fake(s, out, delay):
                order.append(s["id"])
                now[0] += 2000                      # each takes 33 minutes: the hour is over before the third
                return RunResult("ok", "fine")
            with mock.patch.dict("os.environ", {"JF_PARALLEL": "1"}):
                rows, _, _ = cli.fetch_enabled(Path(tmp), run=fake, say=lambda *a, **k: None, clock=lambda: now[0])
        self.assertEqual(order, ["never", "older"])
        self.assertEqual([r[0] for r in rows], ["recent", "older", "never"])       # the summary keeps its order
        self.assertIn("out_of_time", rows[0][3])

    def test_within_a_lane_the_one_that_waited_longest_goes_first(self):
        order = []
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "sources.json").write_text(json.dumps({"sources": [
                {"id": i, "company": i, "url": f"https://{i}.ca/", "lane": "one"} for i in ("recent", "older", "never", "broken")]}))
            for i, body in (("recent", '{"retrieved_at": "2026-12-22T04:00:00Z"}'), ("older", '{"retrieved_at": "2026-12-20T04:00:00Z"}'),
                            ("broken", "not json")):
                (Path(tmp) / "data/raw" / i).mkdir(parents=True)
                (Path(tmp) / "data/raw" / i / "postings.json").write_text(body)

            def fake(s, out, delay):
                order.append(s["id"])
                return RunResult("ok", "fine")
            rows, _, _ = cli.fetch_enabled(Path(tmp), run=fake, say=lambda *a, **k: None)
        self.assertEqual(order, ["never", "broken", "older", "recent"])
        self.assertEqual([r[0] for r in rows], ["recent", "older", "never", "broken"])       # the summary keeps its order


class WhoGoesFirst(unittest.TestCase):
    """2026-12-28: employers without new jobs kept an old date, because their file is not saved, and were read first in every run."""
    def go(self, root, ids, seconds=2000, answer=("ok", "fine"), **options):
        order, now, rests = [], [0.0], []
        (root / "sources.json").write_text(json.dumps({"sources": [
            {"id": i, "company": i, "url": "https://x.wd3.myworkdayjobs.com/x"} for i in ids]}))

        def fake(s, out, delay):
            order.append(s["id"])
            now[0] += seconds
            return RunResult(*answer)
        rows, _, _ = cli.fetch_enabled(root, run=fake, say=lambda *a, **k: None, clock=lambda: now[0], sleep=rests.append, **options)
        return order, rests, rows

    def test_everyone_gets_a_turn_although_nothing_new_was_saved_or_the_reading_failed(self):
        for answer in (("ok", "fine"), ("fetch_failed", "HTTP 400")):
            with tempfile.TemporaryDirectory() as tmp, mock.patch.object(cli, "utcnow", side_effect=[f"2026-12-29T0{n}:00:00+00:00" for n in range(9)]):
                turns = [self.go(Path(tmp), "abcd", answer=answer)[0] for _ in range(4)]
            self.assertEqual(turns, [["a", "b"], ["c", "d"], ["a", "b"], ["c", "d"]])

    def test_only_those_that_were_tried_are_written_down(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.go(Path(tmp), "abc")
            self.assertEqual(sorted(cli.last_tried(tmp)), ["a", "b"])                 # c ran out of time
        with tempfile.TemporaryDirectory() as tmp:
            self.go(Path(tmp), "ab", only_new=True)                                   # that run can overlap another
            self.assertEqual(cli.last_tried(tmp), {})

    def test_employers_behind_a_robot_check_take_turns(self):
        """2026-12-29: 220 of them, and the backup's browser has no time for all in one run."""
        self.addCleanup(cli.scrapling_fetch.reset_backup)
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict("os.environ", {"JF_PARALLEL": "1"}):
            (Path(tmp) / "sources.json").write_text(json.dumps({"sources": [
                {"id": i, "company": i, "url": f"https://{i}.example.ca/"} for i in "abc"]}))
            turns = []
            for _ in range(2):
                cli.scrapling_fetch.reset_backup()
                order = []

                def fake(s, out, delay):
                    order.append(s["id"])
                    if len(order) < 3:                                           # time for two of the three
                        cli.scrapling_fetch.behind_check.add(s["id"])
                    return RunResult("ok", "fine")
                cli.fetch_enabled(Path(tmp), run=fake, say=lambda *a, **k: None)
                turns.append(order)
        self.assertEqual((turns[0], turns[1][0]), (["a", "b", "c"], "c"))

    def test_an_unreadable_file_is_no_problem(self):
        with tempfile.TemporaryDirectory() as tmp:
            for body in ("not json", "[]", '{"a": 5}'):
                (Path(tmp) / "data").mkdir(exist_ok=True)
                (Path(tmp) / cli.TRIED).write_text(body)
                self.assertEqual(cli.last_tried(tmp), {})
                self.assertEqual(self.go(Path(tmp), "ab", seconds=1)[0], ["a", "b"])
                (Path(tmp) / cli.TRIED).unlink()

    def test_a_workday_server_rests_between_employers_and_longer_after_a_refusal(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(self.go(Path(tmp), "abc", seconds=1)[1], [cli.LANE_REST] * 2)
        with tempfile.TemporaryDirectory() as tmp:
            order, rests, rows = self.go(Path(tmp), "abcdefgh", seconds=1, answer=("fetch_failed", "HTTP 429"))
        self.assertEqual((len(order), rests), (cli.REFUSALS, [cli.BUSY_REST] * (cli.REFUSALS - 1)))
        self.assertIn("server_busy", rows[-1][3])


class ABusySharedServer(unittest.TestCase):
    def read(self, answers, **lane):
        """The outcome of each employer when the server gives these answers, and the order in which they were asked."""
        asked = []
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "sources.json").write_text(json.dumps({"sources": [
                {"id": f"e{n:02}", "company": f"e{n:02}", "url": f"https://e{n:02}.ca/", **lane} for n in range(len(answers))]}))

            def fake(s, out, delay):
                asked.append(s["id"])
                return RunResult(*answers[int(s["id"][1:])])
            with mock.patch.dict("os.environ", {"JF_PARALLEL": "1"}):
                rows, _, _ = cli.fetch_enabled(Path(tmp), run=fake, say=lambda *a, **k: None)
        return [r[3][1:r[3].index("]")] for r in rows], asked

    NO, YES = ("fetch_failed", "https://x.ca/robots.txt: HTTP 429; saved postings kept"), ("ok", "fine")

    def test_after_six_refusals_in_a_row_the_rest_waits(self):
        got, asked = self.read([self.YES] + [self.NO] * 6 + [self.YES] * 3, lane="one")
        self.assertEqual(got, ["ok"] + ["fetch_failed"] * 6 + ["server_busy"] * 3)
        self.assertEqual(len(asked), 7)

    def test_a_server_that_answers_in_between_is_asked_on(self):
        got, asked = self.read(([self.NO] * 5 + [self.YES]) * 3, lane="one")
        self.assertEqual((len(asked), got.count("ok"), got.count("server_busy")), (18, 3, 0))

    def test_other_failures_and_other_servers_do_not_count(self):
        broken = ("fetch_failed", "https://x.ca/: HTTP 500; saved postings kept")
        self.assertNotIn("server_busy", self.read([broken] * 9, lane="one")[0])
        self.assertNotIn("server_busy", self.read([self.NO] * 9)[0])            # each on a server of its own


class OnlySlow(unittest.TestCase):
    def test_only_slow_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "sources.json").write_text(json.dumps({"sources": [
                {"id": "a", "company": "A", "url": "https://a.ca/"},
                {"id": "b", "company": "B", "url": "https://b.ca/", "slow": True}]}))
            rows, _, _ = cli.fetch_enabled(Path(tmp), run=lambda s, out, delay: RunResult("ok", "fine"),
                                           say=lambda *a, **k: None, only_slow=True)
        self.assertEqual([r[0] for r in rows], ["b"])

    def test_an_empty_list_is_a_failure_only_when_there_were_jobs(self):
        with tempfile.TemporaryDirectory() as tmp:
            ids = ("never", "had", "over", "broken")
            (Path(tmp) / "sources.json").write_text(json.dumps({"sources": [
                {"id": i, "company": i, "url": f"https://{i}.ca/"} for i in ids]}))
            for i, saved in (("had", '{"postings": [{"listed_now": true}]}'), ("over", '{"postings": [{"listed_now": false}]}'),
                             ("broken", "{")):
                (Path(tmp) / "data/raw" / i).mkdir(parents=True)
                (Path(tmp) / "data/raw" / i / "postings.json").write_text(saved)
            rows, any_ok, any_failed = cli.fetch_enabled(Path(tmp), run=lambda s, out, delay: RunResult("no_postings_found", "none"),
                                                         say=lambda *a, **k: None)
        self.assertEqual({r[0]: r[2] for r in rows}, {"never": "empty", "had": "failure", "over": "empty", "broken": "failure"})
        self.assertEqual((any_ok, any_failed), (False, True))

    def test_only_new_employers(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "sources.json").write_text(json.dumps({"sources": [
                {"id": "saved", "company": "A", "url": "https://a.ca/"},
                {"id": "off", "company": "B", "url": "https://b.ca/", "enabled": False},
                {"id": "new", "company": "C", "url": "https://c.ca/"}]}))
            (Path(tmp) / "data/raw/saved").mkdir(parents=True)
            (Path(tmp) / "data/raw/saved/postings.json").write_text("{}")
            rows, _, _ = cli.fetch_enabled(Path(tmp), run=lambda s, out, delay: RunResult("ok", "fine"),
                                           say=lambda *a, **k: None, only_new=True)
        self.assertEqual([r[0] for r in rows], ["new"])


class Lanes(unittest.TestCase):
    def test_workday_clusters_share_a_lane(self):
        self.assertEqual(cli.lane({"id": "td", "host": "td.wd3.myworkdayjobs.com"}), "workday-wd3")
        self.assertEqual(cli.lane({"id": "cibc", "url": "https://cibc.wd3.myworkdayjobs.com/search"}), "workday-wd3")
        self.assertEqual(cli.lane({"id": "nait", "host": "nait.wd10.myworkdayjobs.com"}), "workday-wd10")
        self.assertEqual(cli.lane({"id": "edmonton", "url": "https://recruitment.edmonton.ca/"}), "edmonton")
