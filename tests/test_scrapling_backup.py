"""The Scrapling backup for every job site (pipeline/scrapling_fetch.backup_fetch, used by fetch.fetch and Workday's job
search). Scrapling itself is never really called: stand-ins answer the way its downloader and browser do."""
import tempfile
import threading
import unittest
from unittest import mock
from urllib.error import HTTPError

from pipeline import fetch as fetch_mod
from pipeline import scrapling_fetch as sf
from pipeline import site_check
from pipeline.fetch import FetchError
from pipeline.sources import workday


class Page:
    def __init__(self, body, status=200, ctype="text/html; charset=utf-8", url=None):
        self.body, self.status, self.url = body, status, url
        self.headers = {"Content-Type": ctype}
        self.html_content = body.decode() if isinstance(body, bytes) else body


class Tool:
    """Stands in for Scrapling's Fetcher (get/post) and StealthyFetcher (fetch)."""
    def __init__(self, answer):
        self.answer, self.calls = answer, []

    def _go(self, kind, url, kw):
        self.calls.append((kind, url, kw))
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer

    def get(self, url, **kw):
        return self._go("get", url, kw)

    def post(self, url, **kw):
        return self._go("post", url, kw)

    def fetch(self, url, **kw):
        return self._go("browser", url, kw)


def refused(url, *a, **k):
    raise HTTPError(url, 403, "Forbidden", {}, None)


class BackupTest(unittest.TestCase):
    def setUp(self):
        sf.reset_backup(on=True)
        self.addCleanup(sf.reset_backup)

    def read(self, url="https://jobs.example.ca/list", expect="html", down=None, browser=None, **kw):
        browser = browser or Tool(RuntimeError("the browser was not expected here"))
        return sf.backup_fetch(url, expect=expect, downloader=down, browser=browser, install=lambda: True, **kw)

    def test_off_unless_collection_runs_as_a_program(self):
        sf.reset_backup(on=False)
        with self.assertRaisesRegex(FetchError, "off"):
            self.read(down=Tool(Page(b"<html>ok</html>")), browser=Tool(Page("<html/>")))
        with mock.patch.dict("os.environ", {"SCRAPLING_BACKUP": "0"}):
            sf.turn_on_backup()
        self.assertFalse(sf.backup_on())

    def test_download_first(self):
        down, browser = Tool(Page(b"<html>jobs</html>")), Tool(Page("<html>never</html>"))
        got = self.read(down=down, browser=browser)
        self.assertEqual(got.body, b"<html>jobs</html>")
        self.assertEqual(got.content_type, "text/html")
        self.assertEqual(browser.calls, [])
        self.assertEqual(down.calls[0][2]["impersonate"], "chrome")

    def test_browser_when_the_download_is_refused_too(self):
        down, browser = Tool(Page(b"denied", status=403)), Tool(Page("<html><h1>Jobs</h1></html>"))
        got = self.read(down=down, browser=browser)
        self.assertIn(b"<h1>Jobs</h1>", got.body)
        self.assertEqual(len(browser.calls), 1)

    def test_data_addresses_keep_their_bytes(self):
        got = self.read(expect=None, down=Tool(Page(b'{"jobs": []}', ctype="application/json")), browser=Tool(None))
        self.assertEqual(got.body, b'{"jobs": []}')
        self.assertEqual(got.content_type, "application/json")

    def test_pdfs_are_checked_and_never_opened_in_the_browser(self):
        browser = Tool(Page("<html/>"))
        with self.assertRaisesRegex(FetchError, "expected a PDF"):
            self.read(expect="pdf", down=Tool(Page(b"<html>login</html>")), browser=browser)
        self.assertEqual(browser.calls, [])
        got = self.read(url="https://jobs.example.ca/a.pdf", expect="pdf", down=Tool(Page(b"%PDF-1.7 x", ctype="application/pdf")))
        self.assertTrue(got.body.startswith(b"%PDF-"))

    def test_gives_up_on_a_site_after_repeated_failures(self):
        down, browser = Tool(RuntimeError("blocked")), Tool(RuntimeError("blocked"))
        for _ in range(sf.GIVE_UP_PER_HOST):
            with self.assertRaisesRegex(FetchError, "could not read it either"):
                self.read(down=down, browser=browser)
        with self.assertRaisesRegex(FetchError, "gave up"):
            self.read(down=down, browser=browser)
        # another site is still tried
        self.assertEqual(self.read(url="https://other.example.ca/", down=Tool(Page(b"<html/>"))).status, 200)

    def test_stops_when_the_run_budget_is_spent(self):
        t = iter([0.0, sf.RUN_BUDGET + 1])
        self.read(down=Tool(Page(b"<html/>")), clock=lambda: next(t))
        with self.assertRaisesRegex(FetchError, "used its time"):
            self.read(down=Tool(Page(b"<html/>")))

    def test_workday_has_its_own_time(self):
        t = iter([0.0, sf.RUN_BUDGET + 1, 0.0, 1.0])
        clock = lambda: next(t)
        self.read(down=Tool(Page(b"<html/>")), clock=clock)                     # another site used up the shared time
        with self.assertRaisesRegex(FetchError, "used its time"):
            self.read(url="https://a.wd3.myworkdayjobs.com.example.ca/", down=Tool(Page(b"<html/>")))
        self.assertEqual(self.read(url="https://a.wd3.myworkdayjobs.com/x", down=Tool(Page(b"<html/>")), clock=clock).status, 200)

    def test_each_workday_server_has_its_own_time(self):
        """2026-12-29: wd1, wd3 and wd5 are read side by side and emptied one shared purse in 24 minutes; 60 employers were skipped."""
        read = lambda url, *times: self.read(url=url, down=Tool(Page(b"<html/>")), clock=iter(times).__next__).status
        read("https://a.wd1.myworkdayjobs.com/x", 0.0, sf.WORKDAY_BUDGET + 1)
        with self.assertRaisesRegex(FetchError, "used its time"):
            read("https://b.wd1.myworkdayjobs.com/x", 0.0, 1.0)                 # the same server
        self.assertEqual(read("https://a.wd3.myworkdayjobs.com/x", 0.0, 1.0), 200)
        sf.reset_backup(on=True)
        self.assertEqual(read("https://b.wd1.myworkdayjobs.com/x", 0.0, 1.0), 200)

    def test_missing_browser_is_not_retried_for_every_page(self):
        browser = Tool(RuntimeError("Executable doesn't exist at /x/chrome"))
        for u in ("https://a.example.ca/", "https://b.example.ca/"):
            with self.assertRaises(FetchError):
                self.read(url=u, down=Tool(Page(b"no", status=403)), browser=browser)
        self.assertEqual(len(browser.calls), 1)

    def test_page_gone_is_not_backed_up(self):
        self.assertFalse(sf.worth_backing_up(FetchError("x: HTTP 404", status=404)))
        self.assertFalse(sf.worth_backing_up(FetchError("x: response larger than 5 bytes")))
        for status in (403, 429, 503, None):
            self.assertTrue(sf.worth_backing_up(FetchError("x", status=status)))


class EverySiteTest(unittest.TestCase):
    """fetch.fetch, which every reader uses, falls back to Scrapling on its own."""
    def setUp(self):
        sf.reset_backup(on=True)
        self.addCleanup(sf.reset_backup)

    def test_refused_download_is_read_by_the_backup(self):
        ok = fetch_mod.Fetched("u", "u", 200, "text/html", b"<html/>", "h", "t")
        with mock.patch("pipeline.fetch.urlopen", refused), mock.patch.object(sf, "backup_fetch", return_value=ok) as b:
            got = fetch_mod.fetch("https://jobs.example.ca/", expect="html", retries=0)
        self.assertIs(got, ok)
        b.assert_called_once()

    def test_both_failing_keeps_the_original_error(self):
        with mock.patch("pipeline.fetch.urlopen", refused), \
                mock.patch.object(sf, "backup_fetch", side_effect=FetchError("Scrapling backup could not read it either")):
            with self.assertRaises(FetchError) as c:
                fetch_mod.fetch("https://jobs.example.ca/", retries=0)
        self.assertEqual(c.exception.status, 403)
        self.assertIn("HTTP 403", str(c.exception))
        self.assertIn("Scrapling", str(c.exception))

    CHECK = b"<html><title>One moment, please...</title><p>Please wait while your request is being verified...</p></html>"

    def through(self, down, browser, url="https://jobs.example.ca/careers", plain=CHECK, **kw):
        """fetch.fetch() for a site that answers 200 with this plain page; the backup's two tools stand in."""
        real = sf.backup_fetch
        direct = lambda u, **k: fetch_mod.Fetched(u, u, 200, "text/html", plain, "h", "t")
        with mock.patch.object(fetch_mod, "_fetch_direct", direct), mock.patch.object(
                sf, "backup_fetch", lambda u, **k: real(u, downloader=down, browser=browser, install=lambda: True, **k)):
            return fetch_mod.fetch(url, **kw)

    def test_a_robot_check_is_sent_to_the_backup(self):
        """2026-12-29: overnight some 220 employers' sites began to show one, with "200 OK", and their jobs were no longer read."""
        jobs = "<html><h1>Careers</h1><a href='/cook'>Cook</a></html>"
        browser = Tool(Page(jobs))
        with site_check.reading({"id": "town", "url": "https://jobs.example.ca/careers"}):
            got = self.through(Tool(Page(self.CHECK)), browser, expect="html")
        self.assertEqual(got.body, jobs.encode())
        self.assertIn("page_action", browser.calls[0][2])                       # it waits until the check is over
        self.assertEqual(sf.behind_check, {"town"})
        self.assertEqual(sf._state["spent"], 0.0)                               # its own time, not the other sites'

    def test_a_check_that_stays_is_no_page(self):
        with self.assertRaisesRegex(FetchError, "showed a robot check.*browser: a robot check") as c:
            self.through(Tool(Page(self.CHECK)), Tool(Page(self.CHECK.decode())))
        self.assertEqual(c.exception.status, 403)

    def test_a_check_may_not_lead_somewhere_else(self):
        site_check.turn_on()
        self.addCleanup(site_check.reset)
        with mock.patch.object(site_check, "known_bad"), site_check.reading({"id": "town", "url": "https://jobs.example.ca/careers"}):
            with self.assertRaisesRegex(FetchError, site_check.UNSAFE):
                self.through(Tool(Page("<html>Prizes</html>", url="https://prizes.example.net/")), Tool(Page("<html/>")))

    def test_what_is_not_sent_to_the_backup(self):
        nobody = Tool(RuntimeError("not expected"))
        self.assertEqual(self.through(nobody, nobody, plain=b"<html>Jobs</html>").body, b"<html>Jobs</html>")
        self.assertEqual(self.through(nobody, nobody, url="https://jobs.example.ca/robots.txt").body, self.CHECK)
        sf.reset_backup(on=False)
        self.assertEqual(self.through(nobody, nobody).body, self.CHECK)          # outside a collection nothing changes
        self.assertEqual(nobody.calls, [])

    def test_waiting_for_a_browser_is_not_counted(self):
        with mock.patch.object(sf, "BROWSERS", 1), mock.patch.object(sf, "_browser_lock", threading.BoundedSemaphore(1)) as one:
            one.acquire()
            threading.Timer(0.3, one.release).start()
            self.through(Tool(Page(self.CHECK)), Tool(Page("<html>Jobs</html>")))
        self.assertLess(sf._state["spent_check"], 0.2)

    def test_robot_checks_have_their_own_time(self):
        sf._state["spent_check"] = sf.CHECK_BUDGET
        with self.assertRaisesRegex(FetchError, "used its time"):
            self.through(Tool(Page("<html/>")), Tool(Page("<html/>")))
        self.assertEqual(sf.behind_check, set())                                 # not tried, so it goes first in the next run

    def test_off_means_no_backup(self):
        sf.reset_backup(on=False)
        with mock.patch("pipeline.fetch.urlopen", refused), mock.patch.object(sf, "backup_fetch") as b:
            with self.assertRaises(FetchError):
                fetch_mod.fetch("https://jobs.example.ca/", retries=0)
        b.assert_not_called()

    def test_workday_search_is_sent_again_through_the_backup(self):
        ok = fetch_mod.Fetched("u", "u", 200, "application/json", b'{"total": 0}', "h", "t")
        with mock.patch("pipeline.sources.workday.urlopen", refused), \
                mock.patch.object(sf, "backup_fetch", return_value=ok) as b:
            got = workday.post_json("https://x.wd3.myworkdayjobs.com/wday/cxs/x/y/jobs", {"limit": 20}, retries=0)
        self.assertIs(got, ok)
        self.assertEqual(b.call_args.kwargs["payload"], {"limit": 20})

    def test_workday_does_not_wait_before_asking_the_backup(self):
        """2026-12-28: 15 + 30 + 45 seconds for robots.txt and again for the list, at almost every employer."""
        source = {"id": "x", "company": "X", "host": "x.wd3.myworkdayjobs.com", "tenant": "x", "site": "y", "url": "https://x.wd3.myworkdayjobs.com/y"}
        busy = lambda url, *a, **k: (_ for _ in ()).throw(HTTPError(getattr(url, "full_url", url), 429, "Too many", {}, None))
        body = lambda url: (b"User-agent: *" if url.endswith("robots.txt") else b'{"total": 1, "jobPostings": [{"title": "T", "externalPath": "/job/x_R1"}]}'
                            if url.endswith("/jobs") else b'{"jobPostingInfo": {"title": "T", "jobDescription": "Work"}}')
        pauses, waits = [], []
        with tempfile.TemporaryDirectory() as tmp, mock.patch("pipeline.fetch.urlopen", busy), mock.patch.object(workday, "urlopen", busy), \
                mock.patch.dict(fetch_mod._robots_cache, clear=True), mock.patch("time.sleep", waits.append), mock.patch.object(
                sf, "backup_fetch", lambda url, **k: fetch_mod.Fetched(url, url, 200, "application/json", body(url), "h", "2026-12-29T00:00:00+00:00")):
            result = workday.fetch_source(source, tmp, sleep=pauses.append)
        self.assertEqual((result.status, waits), ("ok", []), result.message)

    def test_workday_answer_behind_too_many_requests(self):
        """Semtech, 2026-12-28: the plain request got 429, the backup got 400 (a filter name the site does not know). Only the 400
        lets the reader look up the right name, so it must not be reported as 429."""
        class Tool:
            status = 400
        with mock.patch.object(sf, "_download", lambda url, tool, payload=None: (Tool.status, "application/json", b"{}", url)):
            for status, reported in ((400, 400), (422, 422), (429, 403)):
                Tool.status = status
                sf.reset_backup(on=True)
                real = sf.backup_fetch
                with mock.patch("pipeline.sources.workday.urlopen", refused), mock.patch.object(
                        sf, "backup_fetch", lambda url, **k: real(url, downloader=Tool, **k)), mock.patch.object(sf, "ensure_installed", lambda: True):
                    with self.assertRaises(FetchError) as c:
                        workday.post_json("https://x.wd3.myworkdayjobs.com/wday/cxs/x/y/jobs", {"limit": 20}, retries=0)
                self.assertEqual(c.exception.status, reported)
                self.assertEqual("HTTP 429" in str(c.exception), status == 429)

    def test_installs_itself_only_on_githubs_runner(self):
        calls = []
        with mock.patch.object(sf, "available", lambda: False), mock.patch.dict("os.environ", {"GITHUB_ACTIONS": ""}):
            self.assertFalse(sf.ensure_installed(run=lambda *a, **k: calls.append(a)))
        self.assertEqual(calls, [])
        with mock.patch.object(sf, "available", lambda: False), mock.patch.dict("os.environ", {"GITHUB_ACTIONS": "true"}):
            sf.ensure_installed(run=lambda *a, **k: calls.append(a[0]))
            sf.ensure_installed(run=lambda *a, **k: calls.append(a[0]))      # once per run
        self.assertEqual(len(calls), 2)
        self.assertIn("pip", calls[0])
        self.assertIn("patchright", calls[1])


class ScraplingBeforeFirecrawlTest(unittest.TestCase):
    """Firecrawl's free pages are limited, so Scrapling (free, no limit) always goes first and Firecrawl is the last
    resort (owner's request, 2026-12-21)."""
    def setUp(self):
        sf.reset_backup(on=True)
        self.addCleanup(sf.reset_backup)

    def test_government_of_canada_department_page(self):
        from pipeline.sources import gc_jobs
        calls = []
        thin = fetch_mod.Fetched("u", "u", 200, "text/html", b"<html><body>Loading...</body></html>", "h", "t")
        text = ("Job posting " * 60).encode()

        def render(url, **k):
            calls.append("scrapling")
            return fetch_mod.Fetched(url, url, 200, "text/markdown", text, "h", "t")
        with mock.patch.object(sf, "render_backup", render), mock.patch.dict("os.environ", {"FIRECRAWL_API_KEY": "k"}), \
                mock.patch("pipeline.firecrawl.scrape", lambda u: calls.append("firecrawl")):
            got = gc_jobs.read_outside_page("https://dept.example.ca/job", lambda u, **k: thin)
        self.assertEqual(calls, ["scrapling"])
        self.assertIn("Job posting", got)

    def test_cfseu_robot_check(self):
        import html as htmlmod
        import tempfile
        from pipeline.sources import cfseu_wordpress
        from tests.test_more_employers import SOURCES, answer, fx
        check = b'<html><head><meta http-equiv="refresh" content="0;/.well-known/sgcaptcha/"></head></html>'
        calls = []

        def render(url, **k):
            calls.append("scrapling")
            return answer(b"<html><body><pre>" + htmlmod.escape(fx("cfseu_posts.json").decode()).encode() + b"</pre></body></html>", url)
        with tempfile.TemporaryDirectory() as d, mock.patch.object(sf, "render_backup", render), \
                mock.patch.dict("os.environ", {"FIRECRAWL_API_KEY": "k"}), \
                mock.patch("pipeline.firecrawl.scrape", lambda *a, **k: calls.append("firecrawl")):
            r = cfseu_wordpress.fetch_source(SOURCES["cfseu"], d, fetch_fn=lambda u, **k: answer(check, u),
                                             robots_fn=lambda u: True, sleep=lambda s: None)
        self.assertEqual(r.status, "ok", r.message)
        self.assertEqual(calls, ["scrapling"])
        self.assertEqual(len(r.postings), 2)


if __name__ == "__main__":
    unittest.main()
