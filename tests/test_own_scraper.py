"""The switch to the owner's own scraper: off by default, and everything goes through its door when on."""
import os
import sys
import types
import unittest
from unittest import mock

from pipeline import browser, fetch, own_scraper, scrapling_fetch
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


if __name__ == "__main__":
    unittest.main()
