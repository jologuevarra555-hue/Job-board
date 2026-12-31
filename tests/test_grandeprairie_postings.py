"""City of Grande Prairie postings read with Scrapling (pipeline/scrapling_fetch.py), in
pipeline/sources/grandeprairie_listing.py. It is not really called here: its answers are stand-ins built from a real
posting saved on 2026-12-14."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pipeline import storage
from pipeline import scrapling_fetch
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


class RobotCheck(unittest.TestCase):
    PAGE = "<html><body>One moment, please... Please wait while your request is being verified...</body></html>"

    def read(self, shown):
        site, asked = Site({LISTING: self.PAGE}), []

        def render(url, raw=False):
            asked.append((url, raw))
            return Fetched(url, url, 200, "text/html", shown.encode(), "sha", "2026-12-16T00:00:00+00:00")
        scrapling_fetch.reset_backup(on=True)
        self.addCleanup(scrapling_fetch.reset_backup)
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(scrapling_fetch, "ready", lambda: False), \
                mock.patch.object(scrapling_fetch, "render_backup", render):
            r = gp.fetch_source(SOURCES["grandeprairie"], Path(tmp), fetch_fn=site.fetch, robots_fn=lambda u: True,
                                sleep=lambda s: None)
        self.assertEqual(asked, [(LISTING, True)])
        return r

    def test_verifying_page_is_read_with_scrapling(self):
        r = self.read(fx("grandeprairie_listing.html"))
        self.assertEqual(r.status, "ok", r.message)
        self.assertGreater(len(r.postings), 0)

    def test_still_the_verifying_page_is_a_failure(self):
        r = self.read(self.PAGE)
        self.assertEqual(r.status, "fetch_failed")
        self.assertIn("robot check", r.message)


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
        with mock.patch.object(hp, "utcnow", lambda: when), \
                mock.patch.object(scrapling_fetch, "scrape", self.scrape), mock.patch.object(scrapling_fetch, "available", lambda: True):
            return gp.fetch_source(SOURCES["grandeprairie"], self.out, fetch_fn=self.site.fetch,
                                   robots_fn=lambda u: True, sleep=lambda s: None)

    def saved(self):
        return {p["canonical_url"]: p for p in read_json(self.out / "raw" / "grandeprairie" / "postings.json")["postings"]}

    def test_postings_read_with_scrapling_and_not_again_within_a_week(self):
        res = self.run_once(at())
        self.assertTrue(res.ok, res.message)
        self.assertEqual(self.site.asked, [LISTING])                 # the portal is only ever asked through Scrapling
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

    def test_without_scrapling_nothing_is_scraped(self):
        with mock.patch.object(hp, "utcnow", lambda: at()), \
                mock.patch.object(scrapling_fetch, "scrape", self.scrape), mock.patch.object(scrapling_fetch, "available", lambda: False):
            res = gp.fetch_source(SOURCES["grandeprairie"], self.out, fetch_fn=self.site.fetch,
                                  robots_fn=lambda u: True, sleep=lambda s: None)
        self.assertTrue(res.ok)
        self.assertEqual(self.scraped, [])
        self.assertIsNone(self.saved()[JOB_1428]["document_text"])


class Reader(unittest.TestCase):
    URL = "https://cityofgp.startdate.ca/#/career/info/public/1445?language=en"

    def page(self, md):
        return Fetched(self.URL, self.URL, 200, "text/markdown", md.encode(), "sha", "2026-12-14T00:00:00+00:00")

    def test_the_same_posting_read_either_way(self):
        a, b = gp.parse_job_page(MD, "u"), gp.parse_job_page(MD_SCRAPLING, "u")
        self.assertEqual(a, b)

    def test_without_scrapling_the_reason_is_given(self):
        with mock.patch.object(scrapling_fetch, "available", lambda: False), \
                mock.patch.object(scrapling_fetch, "scrape", side_effect=AssertionError("must not be called")), \
                self.assertRaisesRegex(FetchError, "Scrapling is not installed"):
            gp.read_posting(self.URL)

    def test_collection_runs_on_scrapling_alone(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        site = Site({LISTING: fx("grandeprairie_listing.html")})
        sc = lambda url: self.page(MD_SCRAPLING.replace("#1445", "#" + url.split("/")[-1].split("?")[0]))
        with mock.patch.object(hp, "utcnow", lambda: at()), \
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
