"""The switch to the owner's own scraper: off by default, and everything goes through its door when on."""
import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from pipeline import browser, budget, cli, fetch, own_scraper, run, scrapling_fetch
from pipeline.sources import hiring_platform, workday

URL = "https://jobs.example.ca/list"


class Refused(Exception):
    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


def door(asked, body=b"<html>hello</html>", kind="text/html", fail=None):
    def give(url, **kw):
        asked.append((url, kw))
        if fail:
            raise fail
        return types.SimpleNamespace(url=url, final_url=url, status=200, content_type=kind, body=body)
    return types.SimpleNamespace(Refused=Refused, fetch=give, render=give, session=lambda: "a visit")


class OwnScraper(unittest.TestCase):
    def on(self, **kw):
        self.asked = []
        d = door(self.asked, **kw)
        for p in (mock.patch.dict(os.environ, {"JOB_FINDER_SCRAPER": "1"}),
                  mock.patch.dict(sys.modules, {"jobs": types.SimpleNamespace(door=d), "jobs.door": d}),
                  mock.patch.object(fetch, "urlopen", side_effect=AssertionError("not through the door"))):
            p.start()
            self.addCleanup(p.stop)

    def test_it_is_off_unless_the_box_switches_it_on(self):
        with mock.patch.dict(os.environ):
            os.environ.pop("JOB_FINDER_SCRAPER", None)
            self.assertFalse(own_scraper.on())

    def test_a_page_comes_through_the_door(self):
        self.on()
        got = fetch.fetch(URL, expect="html")
        self.assertEqual((got.body, got.status, len(got.sha256)), (b"<html>hello</html>", 200, 64))
        self.assertEqual(self.asked[0][1]["expect"], "html")

    def test_a_refusal_is_the_usual_error_with_its_status(self):
        self.on(fail=Refused("x: HTTP 404", 404))
        with self.assertRaises(fetch.FetchError) as e:
            fetch.fetch(URL)
        self.assertEqual(e.exception.status, 404)

    def test_robots_txt_and_noindex_do_not_stop_a_reader_there(self):
        self.on()
        self.assertTrue(fetch.robots_allows(URL))
        self.assertTrue(fetch.browser_robots_allows(URL))
        self.assertEqual(self.asked, [])
        self.assertTrue(hiring_platform.noindex(b'<meta name="robots" content="noindex">'))

    def test_a_visit_keeps_its_cookies(self):
        self.on()
        fetch.cookie_session()(URL)
        self.assertEqual(self.asked[0][1]["visit"], "a visit")

    def test_workday_asks_its_question_through_the_door(self):
        self.on(body=b"{}", kind="application/json")
        with mock.patch.object(workday, "urlopen", side_effect=AssertionError("not through the door")):
            workday.post_json(URL, {"limit": 20})
        self.assertEqual(self.asked[0][1]["payload"], {"limit": 20})

    def test_pages_drawn_by_scripts_use_the_safe_browser(self):
        self.on(body=b"<html><body><h2>Clerk</h2></body></html>")
        self.assertTrue(scrapling_fetch.available())
        self.assertIn("## Clerk", scrapling_fetch.scrape(URL).body.decode())
        self.assertIn(b"<h2>", scrapling_fetch.scrape(URL, raw=True).body)
        with mock.patch.object(own_scraper, "launch", return_value="safe") as launch:
            self.assertEqual(browser._launch("p"), "safe")
        launch.assert_called_once_with("p")



class ReadWithBrowser(unittest.TestCase):
    """Sources with "read_with": "browser": their jobs only show in the browser, and there is one browser."""
    def setUp(self):
        self.ways, self.now = [], [1000.0]
        memory = types.SimpleNamespace(needs_browser=lambda url: False, browser_worked=lambda url: None)

        def give(url, **kw):
            self.ways.append("browser" if d.memory.needs_browser(url) else "download")
            self.now[0] += 20
            return types.SimpleNamespace(url=url, final_url=url, status=200, content_type="text/html", body=b"<h1>Careers</h1>")
        d = types.SimpleNamespace(Refused=Refused, fetch=give, memory=memory, pace=types.SimpleNamespace(wait=lambda url: None))
        for p in (mock.patch.dict(os.environ, {"JOB_FINDER_SCRAPER": "1", "JF_PARALLEL": "4"}), mock.patch.dict(own_scraper.spent, browser=0.0),
                  mock.patch.dict(sys.modules, {"jobs": types.SimpleNamespace(door=d), "jobs.door": d}),
                  mock.patch.object(own_scraper.time, "monotonic", lambda: self.now[0])):
            p.start()
            self.addCleanup(p.stop)

    def read(self, pages=1, **more):
        """What a reader gets that asks for so many pages and never looks at the clock."""
        got = []

        def fetch_source(source, out, *, fetch_fn, **kw):
            for n in range(pages):
                try:
                    got.append(fetch_fn(f"https://jobs.example.ca/{n}", expect="html").status)
                except fetch.FetchError as e:
                    got.append(str(e).split(": ")[1])
            return run.RunResult("ok", "")
        with mock.patch.dict(run.ADAPTERS, {"t": types.SimpleNamespace(fetch_source=fetch_source)}):
            run.run_source({"id": "x", "adapter": "t", "url": "https://jobs.example.ca/", "official_domain": "example.ca", **more}, "/tmp")
        return got

    def test_only_such_a_source_is_read_by_the_browser(self):
        self.read()
        self.read(read_with="browser")
        self.read()
        self.assertEqual((self.ways, own_scraper.spent["browser"]), (["download", "browser", "download"], 20))

    def test_one_employer_does_not_keep_the_browser(self):
        got = self.read(40, read_with="browser")
        self.assertEqual((got.count(200), set(got[15:])), (own_scraper.BROWSER_EACH // 20, {"the browser's time for this employer is used"}))
        self.assertEqual(self.read(40), [200] * 40)                                                # the others have no such limit
        token = budget.deadline.set((lambda: self.now[0], self.now[0] + 50))                       # never more than what is left of the round
        self.addCleanup(budget.deadline.reset, token)
        self.assertEqual(self.read(9, read_with="browser").count(200), 3)
        self.assertEqual(budget.deadline.get()[1], self.now[0] - 60 + 50)

    def test_elsewhere_it_is_read_as_any_other(self):
        with mock.patch.dict(os.environ, {"JOB_FINDER_SCRAPER": ""}), own_scraper.reading({"id": "x", "read_with": "browser"}):
            self.assertEqual((own_scraper._way.get(), budget.deadline.get()), ("usual", None))
            self.assertEqual(cli.lane({"id": "x", "read_with": "browser"}), "x")
        self.assertEqual(own_scraper.spent["browser"], 0)

    def test_they_share_one_lane_and_a_shared_server_comes_first(self):
        self.assertEqual([cli.lane({"id": "x", "read_with": "browser", **more}) for more in ({}, {"lane": "njoyn"}, {"host": "x.wd3.myworkdayjobs.com"})],
                         ["browser", "njoyn", "workday-wd3"])

    def test_a_round_does_not_wait_long_and_who_is_left_goes_first_in_the_next(self):
        root = Path(tempfile.mkdtemp())
        names = [f"b{n}" for n in range(10)]
        (root / "sources.json").write_text(json.dumps({"sources": [{"id": n, "company": n, "url": f"https://{n}.ca/", "read_with": "browser"} for n in names]
                                                       + [{"id": "plain", "company": "P", "url": "https://plain.ca/"}]}))
        days = iter(f"2027-01-{d:02}T00:00:00+00:00" for d in range(1, 29))

        def collect():
            done, own_scraper.spent["browser"] = [], 0.0

            def one(source, out, **kw):
                with own_scraper.reading(source):
                    self.now[0] += 290 if source.get("read_with") else 0
                done.append(source["id"])
                return run.RunResult("ok", "")
            with mock.patch.object(cli, "utcnow", lambda: next(days)):
                rows, _, _ = cli.fetch_enabled(root, run=one, say=lambda *a, **k: None, clock=lambda: 0.0)
            return [d for d in done if d != "plain"], {r[0] for r in rows if "the browser's time was used" in r[3]}
        first, left = collect()
        self.assertEqual((first, left), (names[:7], set(names[7:])))                               # 7 x 290 seconds: over the half hour
        self.assertEqual(collect()[0], names[7:] + names[:4])

    def test_another_word_is_refused(self):
        root = Path(tempfile.mkdtemp())
        for word in ("slow", True, None):
            (root / "sources.json").write_text(json.dumps({"sources": [{"id": "x", "company": "X", "url": "https://x.ca/", "read_with": word}]}))
            with self.assertRaises(ValueError):
                cli.load_sources(root)


if __name__ == "__main__":
    unittest.main()
