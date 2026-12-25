"""Employers whose own job site refuses automatic readers and which the owner allowed to be read anyway ("read_anyway" in sources.json)."""
import functools
import unittest
from http.client import IncompleteRead
from unittest import mock
from urllib.error import HTTPError, URLError

from pipeline import anyway, fetch, run, scrapling_fetch as sf
from tests.test_scrapling_backup import Page, Tool

CHECK = b"<html><title>One moment, please...</title><p>Please wait while your request is being verified...</p></html>"
JOBS = b"<html><h1>Jobs</h1></html>"
OURS = {"id": "x", "adapter": "t", "url": "https://jobs.hospital.example/list", "official_domain": "hospital.example"}


def answers(body, final=None):
    class R:
        status = 200
        headers = type("H", (), {"get_content_type": lambda s: "text/html", "get": lambda s, name: None})()
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self, n): return body
        def geturl(self): return final or OURS["url"]
    return lambda req, timeout: R()


def refuses(req, timeout):
    raise HTTPError(req.full_url, 403, "Forbidden", {}, None)


class ReadAnyway(unittest.TestCase):
    def setUp(self):
        for clean in (anyway.forget, fetch._robots_cache.clear, sf.reset_backup):
            clean()
            self.addCleanup(clean)
        self.guest = mock.Mock(open=lambda req, timeout: fetch.urlopen(req, timeout=timeout))       # the tests stand in for the network there
        with mock.patch.object(anyway, "cookie_session", lambda: functools.partial(fetch.fetch, opener=self.guest)):
            self.fetch, self.robots = anyway.reader(OURS)

    def test_guest_cookies_are_kept_as_a_browser_does(self):
        self.guest.open = mock.Mock(side_effect=answers(JOBS))
        self.assertEqual(self.fetch(OURS["url"]).body, JOBS)
        self.guest.open.assert_called_once()
        one, two = (anyway.reader(OURS)[0].keywords["opener"] for _ in range(2))
        self.assertTrue(any("Cookie" in type(h).__name__ for h in one.handlers))
        self.assertIsNot(one, two)                                          # every employer has its own

    def test_only_the_marked_employers(self):
        seen = {}

        class Adapter:
            @staticmethod
            def fetch_source(source, out_root, *, fetch_fn, robots_fn, **kw):
                seen[source["id"]] = robots_fn
                return run.RunResult("ok")

        with mock.patch.dict(run.ADAPTERS, {"t": Adapter}):
            run.run_source({**OURS, "id": "plain"}, "/tmp")
            run.run_source({**OURS, "id": "marked", "read_anyway": "2026-12-25"}, "/tmp")
        self.assertIs(seen["plain"], fetch.robots_allows)
        with mock.patch.object(fetch, "urlopen", answers(b"User-agent: *\nDisallow: /\nCrawl-delay: 7")):
            self.assertTrue(seen["marked"](OURS["url"]))
            self.assertEqual(fetch.crawl_delay(OURS["url"]), 7)                 # the pause it asks for is kept
            self.assertFalse(seen["marked"]("https://elsewhere.example/jobs"))  # another host: its own robots.txt counts

    def test_a_robots_txt_that_is_refused_is_asked_once(self):
        calls = []
        with mock.patch.object(fetch, "urlopen", lambda r, timeout: calls.append(1) or refuses(r, timeout)):
            self.assertTrue(self.robots(OURS["url"]) and self.robots(OURS["url"] + "/2"))
        self.assertEqual(len(calls), 1)

    def test_a_plain_answer_needs_no_backup(self):
        with mock.patch.object(fetch, "urlopen", answers(JOBS)), mock.patch.object(sf, "backup_fetch") as b:
            self.assertEqual(self.fetch(OURS["url"], expect="html").body, JOBS)
        b.assert_not_called()

    def test_a_page_cut_off_on_its_way_is_asked_again(self):
        cut = mock.Mock(side_effect=[IncompleteRead(b"<html>"), answers(JOBS)(None, 20)])
        with mock.patch.object(fetch, "urlopen", cut), mock.patch.object(fetch.time, "sleep"):
            self.assertEqual(self.fetch(OURS["url"]).body, JOBS)
        with mock.patch.object(fetch, "urlopen", side_effect=IncompleteRead(b"<html>")), mock.patch.object(fetch.time, "sleep"), \
                self.assertRaises(fetch.FetchError):
            fetch.fetch(OURS["url"])

    def test_a_refusal_or_a_check_goes_to_scrapling(self):
        sf.reset_backup(on=True)
        ok = fetch.Fetched(OURS["url"], OURS["url"], 200, "text/html", JOBS, "h", "t")
        for site in (refuses, answers(CHECK)):
            anyway.forget()
            with mock.patch.object(fetch, "urlopen", side_effect=site) as asked, mock.patch.object(sf, "backup_fetch", return_value=ok) as b:
                self.assertIs(self.fetch(OURS["url"], expect="html"), ok)
                self.assertTrue(b.call_args[1]["anyway"])
                self.fetch(OURS["url"] + "/2", expect="html")
                self.assertEqual(asked.call_count, 1)            # the second page is not asked for the refused way again

    def test_not_safe_is_not_read(self):
        sf.reset_backup(on=True)
        broken = URLError("[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed")
        with mock.patch.object(fetch, "urlopen", side_effect=broken), mock.patch.object(sf, "backup_fetch") as b, \
                self.assertRaisesRegex(fetch.FetchError, "CERTIFICATE"):
            self.fetch(OURS["url"], retries=0)
        b.assert_not_called()
        with mock.patch.object(fetch, "urlopen", answers(JOBS, "https://strange.example/win")), \
                self.assertRaisesRegex(fetch.FetchError, "strange.example, which is not the employer's"):
            self.fetch(OURS["url"])

    def test_a_check_that_stays_counts_as_refused(self):
        sf.reset_backup(on=True)
        down, browser = Tool(Page(CHECK)), Tool(Page(CHECK))
        with self.assertRaisesRegex(fetch.FetchError, "download: a robot check; browser: a robot check"):
            sf.backup_fetch(OURS["url"], expect="html", downloader=down, browser=browser, install=lambda: True, anyway=True)
        self.assertIs(browser.calls[0][2]["additional_args"]["ignore_https_errors"], False)
        self.assertIs(browser.calls[0][2]["page_action"], sf._wait_out_check)

    def test_its_time_is_counted_apart(self):
        sf.reset_backup(on=True)
        t = iter([0.0, sf.ANYWAY_BUDGET + 1])
        kw = {"expect": "html", "downloader": Tool(Page(JOBS)), "browser": Tool(None), "install": lambda: True}
        sf.backup_fetch(OURS["url"], clock=lambda: next(t), anyway=True, **kw)
        with self.assertRaisesRegex(fetch.FetchError, "used its time"):
            sf.backup_fetch(OURS["url"], anyway=True, **kw)
        self.assertEqual(sf.backup_fetch(OURS["url"], **kw).body, JOBS)          # Workday and the others still have theirs

    def test_what_is_a_robot_check(self):
        self.assertTrue(sf.robot_check(CHECK))
        self.assertTrue(sf.robot_check(b"<title>Just a moment...</title><div id='cf-chl-widget'></div>"))
        self.assertFalse(sf.robot_check(JOBS))
        self.assertTrue(sf.robot_check(JOBS, "https://validate.perfdrive.com/?ssc=https%3A%2F%2Fwww.hospital.example"))
        self.assertFalse(sf.robot_check(JOBS, "https://www.hospital.example/?from=perfdrive.com"))
        self.assertFalse(sf.robot_check(b"<p>One moment, please. " + b"We hire nurses in many towns. " * 60 + b"</p>"))


class Installing(unittest.TestCase):
    def test_the_others_wait_until_the_browser_is_there_too(self):
        """2026-12-25: twelve sites were read at once; those that came while it was being installed gave up on the browser."""
        import threading
        sf.reset_backup(on=True)
        self.addCleanup(sf.reset_backup)
        state = {"pip": False, "browser": False}
        installing = threading.Event()

        def run(cmd, **kw):
            installing.set()
            state["pip" if "pip" in cmd else "browser"] = True
            threading.Event().wait(0.05)
        seen = []
        with mock.patch.object(sf, "available", lambda: state["pip"]), mock.patch.dict("os.environ", {"GITHUB_ACTIONS": "true"}):
            first = threading.Thread(target=lambda: sf.ensure_installed(run=run))
            first.start()
            installing.wait(2)
            second = threading.Thread(target=lambda: seen.append((sf.ensure_installed(run=run), state["browser"])))
            second.start()
            first.join(5), second.join(5)
        self.assertEqual(seen, [(True, True)])


if __name__ == "__main__":
    unittest.main()
