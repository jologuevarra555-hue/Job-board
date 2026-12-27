"""City of Grande Prairie postings read through Firecrawl (pipeline/firecrawl.py) or its backup Scrapling
(pipeline/scrapling_fetch.py), in pipeline/sources/grandeprairie_listing.py. Neither is really called here: their answers
are stand-ins built from a real posting saved on 2026-12-14."""
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.error import HTTPError

from pipeline import storage
from pipeline import firecrawl, scrapling_fetch
from pipeline.fetch import FetchError, Fetched
from pipeline.normalize import normalize_all
from pipeline.sources import grandeprairie_listing as gp
from pipeline.sources import html_pages as hp
from pipeline.storage import read_json
from tests.test_new_employers import SOURCES, Site, at, fx

FIX = Path(__file__).resolve().parent / "fixtures"
MD = (FIX / "grandeprairie_job1445.md").read_text(encoding="utf-8")
MD_SCRAPLING = (FIX / "grandeprairie_job1445.scrapling.md").read_text(encoding="utf-8")
LISTING = SOURCES["grandeprairie"]["url"]
JOB_1428 = "https://cityofgp.startdate.ca/#/career/info/public/1428?language=en"
KEY = {"FIRECRAWL_API_KEY": "test-key"}


class Parse(unittest.TestCase):
    def test_posting_fields_and_text(self):
        j = gp.parse_job_page(MD, "u")
        text = j.pop("text")
        self.assertEqual(j["title"], "Arborist")
        self.assertEqual(j["source_job_id"], "1445")
        self.assertEqual(j["employment_status"], "Permanent, Full-time")
        self.assertEqual(j["location"], "Grande Prairie, AB")
        self.assertEqual(j["salary_text"], "Starting salary $39.71 per hour as per the CUPE Collective Agreement.")
        self.assertEqual(j["closing_date_text"], "Dec 18, 2026 06:00 PM Eastern Standard Time")
        self.assertTrue(text.startswith("Positions Available: 1\nEmployee Group: CUPE\nRemote Option: On-Site\nThe City of Grande"))
        self.assertIn("\nQualifications\n- Valid Alberta Driver’s License Class 3 with Air Brake Endorsement.\n", text)
        # a bullet wrapped onto a second line is one bullet again
        self.assertIn("- ISA Arborist Certification along with ISA approved courses in Technical and Hazard Safe Tree "
                      "Rigging/Felling and Aerial Lift Pruning\n", text)
        for gone in ("](", "**", "Recruiter Login", "Sorry, but the page", "Application Method", "About Us"):
            self.assertNotIn(gone, text)

    def test_a_page_still_loading_is_a_parse_error(self):
        with self.assertRaises(gp.ParseError):
            gp.parse_job_page("**Loading / Chargement...**\n\n# Arborist\n", "u")
        with self.assertRaises(gp.ParseError):
            gp.parse_job_page("**Loading / Chargement...**\n", "u")


class Answer:
    def __init__(self, doc):
        self.doc = doc

    def __enter__(self):
        return io.BytesIO(json.dumps(self.doc).encode())

    def __exit__(self, *a):
        return False


_usage_dir = tempfile.TemporaryDirectory()


def setUpModule():                       # never count test calls against the real monthly ceiling
    mock.patch.object(firecrawl, "USAGE", Path(_usage_dir.name) / "usage.json").start()


def tearDownModule():
    mock.patch.stopall()


class Ceiling(unittest.TestCase):
    def test_stops_at_the_monthly_ceiling(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"FIRECRAWL_MONTHLY_CAP": "2"}):
            f = Path(tmp) / "u.json"
            firecrawl._take_credit(f)
            firecrawl._take_credit(f)
            with self.assertRaises(FetchError):
                firecrawl._take_credit(f)
            self.assertEqual(list(json.loads(f.read_text()).values()), [2])

    def test_raw_page(self):
        with mock.patch.dict(os.environ, KEY):
            got = firecrawl.scrape("https://cfseu.bc.ca/wp-json/x", raw=True,
                                   opener=lambda req, timeout: Answer({"success": True, "data": {"rawHtml": "[]"}}))
        self.assertEqual((got.body, got.content_type), (b"[]", "text/html"))


class Client(unittest.TestCase):
    def call(self, doc=None, error=None):
        sent = []

        def opener(req, timeout):
            sent.append(req)
            if error:
                raise error
            return Answer(doc)
        with mock.patch.dict(os.environ, KEY):
            return firecrawl.scrape("https://cityofgp.startdate.ca/#/x", opener=opener), sent

    def test_markdown_and_request(self):
        got, sent = self.call({"success": True, "data": {"markdown": "# Hi", "metadata": {"statusCode": 200}}})
        self.assertEqual((got.body, got.status, got.content_type), (b"# Hi", 200, "text/markdown"))
        self.assertEqual(sent[0].get_header("Authorization"), "Bearer test-key")
        self.assertEqual(json.loads(sent[0].data)["url"], "https://cityofgp.startdate.ca/#/x")

    def test_failures_are_fetch_errors(self):
        for doc, err in (({"success": True, "data": {"markdown": "gone", "metadata": {"statusCode": 404}}}, None),
                         ({"success": False, "error": "no credits"}, None),
                         (None, HTTPError("u", 402, "Payment Required", {}, None))):
            with self.assertRaises(FetchError):
                self.call(doc, err)

    def test_needs_the_key(self):
        with mock.patch.dict(os.environ, {"FIRECRAWL_API_KEY": ""}), self.assertRaises(FetchError):
            firecrawl.scrape("https://cityofgp.startdate.ca/#/x")


class RobotCheck(unittest.TestCase):
    def test_verifying_page_is_read_through_firecrawl(self):
        site = Site({LISTING: "<html><body>One moment, please... Please wait while your request is being verified...</body></html>"})
        asked = []

        def scrape(url, raw=False):
            asked.append((url, raw))
            return Fetched(url, url, 200, "text/html", fx("grandeprairie_listing.html").encode(), "sha", "2026-12-16T00:00:00+00:00")
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"FIRECRAWL_API_KEY": ""}), \
                mock.patch.object(scrapling_fetch, "available", lambda: False):
            r = gp.fetch_source(SOURCES["grandeprairie"], Path(tmp), fetch_fn=site.fetch, robots_fn=lambda u: True,
                                sleep=lambda s: None, scrape_fn=scrape)
        self.assertEqual(r.status, "ok", r.message)
        self.assertEqual(asked, [(LISTING, True)])
        self.assertGreater(len(r.postings), 0)


class Collect(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name)
        self.site = Site({LISTING: fx("grandeprairie_listing.html")})
        self.scraped = []

    def tearDown(self):
        self.tmp.cleanup()

    def scrape(self, url):
        self.scraped.append(url)
        if url != JOB_1428:
            raise FetchError(f"{url}: HTTP 404", status=404)
        body = MD.replace("Job ID#1445", "Job ID#1428").replace("# Arborist", "# Logistics Worker I").encode()
        return Fetched(url, url, 200, "text/markdown", body, "sha", "2026-12-14T00:00:00+00:00")

    def run_once(self, when):
        with mock.patch.object(hp, "utcnow", lambda: when), mock.patch.dict(os.environ, KEY), \
                mock.patch.object(gp.firecrawl, "scrape", self.scrape), mock.patch.object(scrapling_fetch, "available", lambda: False):
            return gp.fetch_source(SOURCES["grandeprairie"], self.out, fetch_fn=self.site.fetch,
                                   robots_fn=lambda u: True, sleep=lambda s: None)

    def saved(self):
        return {p["canonical_url"]: p for p in read_json(self.out / "raw" / "grandeprairie" / "postings.json")["postings"]}

    def test_postings_read_through_firecrawl_and_not_again_within_a_week(self):
        res = self.run_once(at())
        self.assertTrue(res.ok, res.message)
        self.assertEqual(self.site.asked, [LISTING])                 # the portal is only ever asked through Firecrawl
        self.assertEqual(len(self.scraped), 10)
        p = self.saved()[JOB_1428]
        self.assertIn("ISA Arborist Certification", p["document_text"])
        self.assertEqual(p["structured"]["closing_date"], "2026-12-04")      # the City's table decides the date
        self.assertIsNone(p["retrieval_error"])
        self.assertIn("HTTP 404", self.saved()["https://cityofgp.startdate.ca/#/career/info/public/1452?language=en"]["retrieval_error"])
        self.assertFalse(gp.JOB_PAGES)                                # only during a run

        self.scraped.clear()
        res = self.run_once(_later(at(), hours=30))
        self.assertTrue(res.ok, res.message)
        self.assertNotIn(JOB_1428, self.scraped)                      # read 30 hours ago: kept (refresh_hours 168)
        self.assertIn("ISA Arborist Certification", self.saved()[JOB_1428]["document_text"])

    def test_normalized_job_has_the_posting_text(self):
        self.run_once(at())
        normalize_all(self.out, [SOURCES["grandeprairie"]])
        jobs = {j["job_key"]: j for j in storage.read_jobs(self.out / "normalized" / "jobs.json")["jobs"]}
        g = jobs[JOB_1428]
        self.assertIn("Qualifications", g["description"])
        self.assertEqual((g["title"], g["closing_date"], g["salary_text"]),
                         ("Logistics Worker I", "2026-12-04", "Starting salary $39.71 per hour as per the CUPE Collective Agreement."))
        self.assertNotIn("no_document_text", g["warnings"])

    def test_with_neither_reader_nothing_is_scraped(self):
        with mock.patch.object(hp, "utcnow", lambda: at()), mock.patch.dict(os.environ, {"FIRECRAWL_API_KEY": ""}), \
                mock.patch.object(gp.firecrawl, "scrape", self.scrape), mock.patch.object(scrapling_fetch, "available", lambda: False):
            res = gp.fetch_source(SOURCES["grandeprairie"], self.out, fetch_fn=self.site.fetch,
                                  robots_fn=lambda u: True, sleep=lambda s: None)
        self.assertTrue(res.ok)
        self.assertEqual(self.scraped, [])
        self.assertIsNone(self.saved()[JOB_1428]["document_text"])


class Backup(unittest.TestCase):
    """Scrapling (free, no limit) reads each posting first; Firecrawl only when Scrapling is missing or cannot read it, so
    Firecrawl's monthly pages are kept for the rare failure (owner's request, 2026-12-21). A posting that is gone (404) is
    not asked again."""
    URL = "https://cityofgp.startdate.ca/#/career/info/public/1445?language=en"

    def page(self, md):
        return Fetched(self.URL, self.URL, 200, "text/markdown", md.encode(), "sha", "2026-12-14T00:00:00+00:00")

    def read(self, key, scrapling_result=None, installed=True, firecrawl_ok=True):
        calls = []

        def fc(url):
            calls.append("firecrawl")
            if not firecrawl_ok:
                raise FetchError("u: Firecrawl answered HTTP 402", status=402)
            return self.page(MD)

        def sc(url):
            calls.append("scrapling")
            if isinstance(scrapling_result, Exception):
                raise scrapling_result
            return self.page(MD_SCRAPLING)
        with mock.patch.dict(os.environ, {"FIRECRAWL_API_KEY": key}), mock.patch.object(gp.firecrawl, "scrape", fc), \
                mock.patch.object(scrapling_fetch, "scrape", sc), mock.patch.object(scrapling_fetch, "available", lambda: installed):
            try:
                return gp.read_posting(self.URL), calls
            except FetchError as e:
                return e, calls

    def test_the_same_posting_read_either_way(self):
        a, b = gp.parse_job_page(MD, "u"), gp.parse_job_page(MD_SCRAPLING, "u")
        self.assertEqual(a, b)

    def test_scrapling_first_even_with_a_firecrawl_key(self):
        got, calls = self.read("k")
        self.assertEqual((calls, got.body.decode()), (["scrapling"], MD_SCRAPLING))

    def test_firecrawl_only_when_scrapling_fails(self):
        got, calls = self.read("k", FetchError("u: Scrapling could not load the page (TimeoutError)"))
        self.assertEqual((calls, got.body.decode()), (["scrapling", "firecrawl"], MD))

    def test_firecrawl_when_scrapling_is_not_installed(self):
        got, calls = self.read("k", installed=False)
        self.assertEqual(calls, ["firecrawl"])

    def test_no_key_uses_scrapling_alone(self):
        got, calls = self.read("", FetchError("u: Scrapling could not load the page (TimeoutError)"))
        self.assertIsInstance(got, FetchError)
        self.assertEqual(calls, ["scrapling"])

    def test_a_posting_that_is_gone_is_not_retried(self):
        got, calls = self.read("k", FetchError("u: HTTP 404", status=404))
        self.assertIsInstance(got, FetchError)
        self.assertEqual(calls, ["scrapling"])

    def test_both_failing_names_both(self):
        got, calls = self.read("k", FetchError("u: Scrapling could not load the page (TimeoutError)"), firecrawl_ok=False)
        self.assertIsInstance(got, FetchError)
        self.assertIn("HTTP 402", str(got))
        self.assertIn("Scrapling", str(got))

    def test_collection_runs_on_scrapling_alone(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        site = Site({LISTING: fx("grandeprairie_listing.html")})
        sc = lambda url: self.page(MD_SCRAPLING.replace("#1445", "#" + url.split("/")[-1].split("?")[0]))
        with mock.patch.object(hp, "utcnow", lambda: at()), mock.patch.dict(os.environ, {"FIRECRAWL_API_KEY": ""}), \
                mock.patch.object(scrapling_fetch, "scrape", sc), mock.patch.object(scrapling_fetch, "available", lambda: True):
            res = gp.fetch_source(SOURCES["grandeprairie"], Path(tmp.name), fetch_fn=site.fetch,
                                  robots_fn=lambda u: True, sleep=lambda s: None)
        self.assertTrue(res.ok, res.message)
        saved = read_json(Path(tmp.name) / "raw" / "grandeprairie" / "postings.json")["postings"]
        self.assertTrue(all("ISA Arborist Certification" in p["document_text"] for p in saved))
        self.assertEqual({p["source_job_id"] for p in saved}, {"1428", "1452", "1455", "1453", "1454", "1450", "1451", "1448", "1445", "1348"})


try:
    import markdownify  # noqa: F401   (installed with Scrapling; the merge check may not have it)
    HAS_MARKDOWNIFY = True
except ImportError:
    HAS_MARKDOWNIFY = False


@unittest.skipUnless(HAS_MARKDOWNIFY, "markdownify is not installed")
class ScraplingPage(unittest.TestCase):
    def test_rendered_page_to_markdown(self):
        class Page:
            status, url = 200, "https://jobs.example.ca/"
            html_content = "<html><script>var a</script><h1>Arborist</h1><p>Job ID</p><p>#1445</p><ul><li>One</li></ul></html>"

        class Browser:
            @staticmethod
            def fetch(url, **kw):
                Browser.kw = kw
                return Page()
        got = scrapling_fetch.scrape("https://jobs.example.ca/", fetcher=Browser)
        md = got.body.decode()
        self.assertIn("# Arborist", md)
        self.assertIn("* One", md)
        self.assertNotIn("var a", md)
        self.assertEqual((Browser.kw["headless"], Browser.kw["network_idle"]), (True, True))

    def test_failures_are_fetch_errors(self):
        class Gone:
            status, url, html_content = 404, "u", "<h1>Not found</h1>"

        class Broken:
            @staticmethod
            def fetch(url, **kw):
                raise RuntimeError("browser did not start")
        for fetcher in (type("F", (), {"fetch": staticmethod(lambda url, **kw: Gone())}), Broken):
            with self.assertRaises(FetchError):
                scrapling_fetch.scrape("u", fetcher=fetcher)


def _later(iso, hours):
    from datetime import datetime, timedelta
    return (datetime.fromisoformat(iso) + timedelta(hours=hours)).isoformat(timespec="seconds")


if __name__ == "__main__":
    unittest.main()
