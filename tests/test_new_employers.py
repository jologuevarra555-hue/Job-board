"""Tests for the four sources added on 2026-11-29: Bissell Centre, Strathcona County, City of Beaumont (JazzHR) and City of
Grande Prairie (the City's own job table).

 REAL  - the real pages saved by capture_sources.py on 2026-11-29 (tests/fixtures/<source>_*.html, trimmed to the part each
         collector reads). They prove the readers work on those pages; they say nothing about wordings not in them.
 LOGIC - fake downloaders built from those pages check the shared fetch rules (html_pages.py): robots.txt for every page,
         pauses, re-reading, jobs leaving a listing, failures. They never touch the internet.
 MATCH - the matcher's own self-checks over the jobs these sources produce, so a new source cannot reintroduce the kind of
         contradiction that stopped collection in November 2026."""
import json
import os
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest import mock

from pipeline import storage
from pipeline import board, scrapling_fetch
from pipeline.cli import load_sources
from pipeline.fetch import FetchError, Fetched
from pipeline.normalize import normalize_all
from pipeline.run import run_source
from pipeline.sources import (ADAPTERS, beaumont_jazzhr as bj, bissell_wordpress as bw, grandeprairie_listing as gp,
                              html_pages as hp, strathcona_careers as sc)
from pipeline.storage import read_json

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).parent / "fixtures"
FETCHED_AT = "2026-11-29T10:00:00+00:00"
CLOCK = datetime.fromisoformat(FETCHED_AT) + timedelta(hours=2)
SOURCES = load_sources(ROOT)


def fx(name):
    return (FIX / name).read_text(encoding="utf-8")


def at(h=0):
    return (CLOCK + timedelta(hours=h)).isoformat(timespec="seconds")


class Site:
    """A fake downloader: pages by address; anything else is a 404. Records every address asked for."""
    def __init__(self, pages, fail=()):
        self.pages, self.fail, self.asked = dict(pages), set(fail), []

    def fetch(self, url, **kw):
        self.asked.append(url)
        if url in self.fail or url not in self.pages:
            raise FetchError(f"{url}: HTTP 500" if url in self.fail else f"{url}: HTTP 404", status=500 if url in self.fail else 404)
        return Fetched(url, url, 200, "text/html", self.pages[url].encode("utf-8"), "sha", FETCHED_AT)


def run(source, site, out, now=None, sleep=None, robots=None, **kw):
    # without FIRECRAWL_API_KEY, as the tests step of Collect jobs runs (Grande Prairie postings: tests/test_firecrawl.py)
    with mock.patch.object(hp, "utcnow", lambda: now or at()), mock.patch.dict(os.environ, {"FIRECRAWL_API_KEY": ""}), \
            mock.patch.object(scrapling_fetch, "available", lambda: False):
        return run_source(source, out, fetch_fn=site.fetch, robots_fn=robots or (lambda u: True),
                          sleep=sleep or (lambda s: None), **kw)


BISSELL_JOBS = {
    "https://bissellcentre.org/career/team-lead-service-navigation/": fx("bissell_job1.html"),
    "https://bissellcentre.org/career/team-lead-employment-readiness/": fx("bissell_job2.html"),
}


def bissell_site(listing=None):
    pages = {SOURCES["bissell"]["url"]: listing if listing is not None else fx("bissell_listing.html")}
    rows = bw.parse_listing(fx("bissell_listing.html"), SOURCES["bissell"]["url"])
    for r in rows:      # jobs without a saved page get the first real one with its title swapped in
        pages[r["url"]] = BISSELL_JOBS.get(r["url"]) or fx("bissell_job1.html").replace("Team Lead, Service Navigation", r["title"])
    return Site(pages)


# ------------------------------------------------------------------ REAL pages
class RealPages(unittest.TestCase):
    def test_sources_are_registered_and_enabled(self):
        for sid, adapter in (("bissell", "bissell_wordpress"), ("strathcona", "strathcona_careers"),
                             ("beaumont", "beaumont_jazzhr"), ("grandeprairie", "grandeprairie_listing")):
            self.assertEqual(SOURCES[sid]["adapter"], adapter)
            self.assertIn(adapter, ADAPTERS)
            self.assertIs(SOURCES[sid]["enabled"], True)
        self.assertEqual(SOURCES["strathcona"]["crawl_delay"], 4)       # its robots.txt asks for 4 seconds

    def test_bissell(self):
        rows = bw.parse_listing(fx("bissell_listing.html"), SOURCES["bissell"]["url"])
        self.assertEqual(len(rows), 16)
        r = rows[0]
        self.assertEqual((r["title"], r["employment_status"], r["category"], r["closing_date"], r["closing_text"]),
                         ("Team Lead, Service Navigation", "Contract", "Service Navigation", "2026-11-27", "November 27th, 2026"))
        self.assertTrue(all(u["url"].startswith("https://bissellcentre.org/career/") for u in rows))   # never the apply form
        j = bw.parse_job_page(fx("bissell_job2.html"), rows[1]["url"])
        self.assertEqual((j["title"], j["employment_status"], j["department"], j["salary_text"], j["closing_date"]),
                         ("Team Lead, Employment Readiness", "Full Time", "Programs", "$30.00/hour", "2026-11-27"))
        self.assertIn("Who We Are?", j["text"])
        self.assertNotIn("Apply For This Position", j["text"])

    def test_strathcona(self):
        rows = sc.parse_listing(fx("strathcona_listing.html"), SOURCES["strathcona"]["url"])
        self.assertEqual([r["job_id"] for r in rows], ["13053", "13055", "13051", "13050", "13035", "13041", "13024", "12910"])
        self.assertEqual((rows[0]["title"], rows[0]["employment_status"], rows[0]["closing_date"]),
                         ("Department Purchasing and Contract Administrator", "Permanent", "2026-12-10"))
        self.assertEqual(rows[5]["closing_date"], None)                  # no "Apply Before" on that card: no date, not a guess
        j = sc.parse_job_page(fx("strathcona_job3.html"), rows[2]["url"])
        self.assertEqual((j["source_job_id"], j["title"], j["department"], j["employment_status"], j["salary_text"]),
                         ("13051", "Business and Financial Systems Senior Advisor", "Finance Taxation and Assessment",
                          "Permanent, Full time", "$105,378.00 - $131,713.40"))
        self.assertTrue(j["text"].startswith("Job Description"))
        self.assertNotIn("Back to Careers", j["text"])

    def test_beaumont(self):
        rows = bj.parse_listing(fx("beaumont_listing.html"), SOURCES["beaumont"]["url"])
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["job_id"], rows[0]["department"], rows[0]["location"]),
                         ("LQ3go5k3XZ", "Infrastructure & Engineering", "Beaumont, AB, Canada"))
        j = bj.parse_job_page(fx("beaumont_job1.html"), rows[0]["url"])
        self.assertEqual((j["title"], j["employment_status"], j["location"]),
                         ("Project Manager, Infrastructure Project Design and Delivery", "Full-time", "Beaumont, AB"))
        self.assertEqual((j["closing_date"], j["closing_date_text"]), ("2026-12-18", "December 18, 2026"))   # from the text,
        self.assertNotEqual(j["closing_date"], "2027-02-25")             # never JazzHR's automatic validThrough
        self.assertIn("104,631.80", j["salary_text"])

    def test_beaumont_reads_only_public_job_pages(self):
        base = SOURCES["beaumont"]["url"]
        self.assertIsNotNone(bj.job_link("/apply/LQ3go5k3XZ/Project-Manager", base))
        for href in ("/apply", "/apply/", "/apply/LQ3go5k3XZ/Project-Manager/apply", "/apply/LQ3go5k3XZ/Project-Manager?step=2",
                     "/apply/jobs/details/x", "https://example.com/apply/LQ3go5k3XZ/Project-Manager", "/cb/LQ3go5k3XZ/x"):
            self.assertIsNone(bj.job_link(href, base), href)

    def test_jazzhr_reader_serves_other_employers_on_their_own_host_only(self):
        base = "https://parklandcounty.applytojob.com/apply"
        self.assertEqual(bj.job_link("/apply/AbC123xyZ9/Utility-Operator", base),
                         ("https://parklandcounty.applytojob.com/apply/AbC123xyZ9/Utility-Operator", "AbC123xyZ9"))
        self.assertIsNone(bj.job_link("https://cityofbeaumont.applytojob.com/apply/AbC123xyZ9/x", base))
        self.assertEqual(bj.site_host("https://evil.example.com/apply"), bj.HOST)

    def test_grande_prairie(self):
        rows = gp.parse_listing(fx("grandeprairie_listing.html"), SOURCES["grandeprairie"]["url"])
        self.assertEqual(len(rows), 10)
        r = rows[0]
        self.assertEqual((r["job_id"], r["title"], r["employment_status"], r["closing_date"]),
                         ("1428", "Logistics Worker I", "Temporary, Part-time", "2026-12-04"))
        self.assertEqual(r["url"], "https://cityofgp.startdate.ca/#/career/info/public/1428?language=en")
        self.assertEqual(len({x["url"] for x in rows}), 10)              # the id survives in the address (it is in the #part)
        self.assertFalse(gp.JOB_PAGES)

    def test_layout_changes_are_parse_errors_not_closures(self):
        for mod in (sc, bj, gp):
            with self.assertRaises(mod.ParseError):
                mod.parse_listing("<html><body><p>Nothing here</p></body></html>", "https://example.org/")
        for mod in (bw, sc, bj):
            with self.assertRaises(mod.ParseError):
                mod.parse_job_page("<html><body><p>Not a job</p></body></html>", "https://example.org/")


# ------------------------------------------------------------------ the shared fetch rules
class Fetching(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def saved(self, sid="bissell"):
        return {p["canonical_url"]: p for p in read_json(self.out / "raw" / sid / "postings.json")["postings"]}

    def test_first_run_reads_the_listing_then_each_job_with_robots_and_pauses(self):
        site, pauses, checked = bissell_site(), [], []
        res = run(SOURCES["bissell"], site, self.out, sleep=pauses.append, robots=lambda u: checked.append(u) or True)
        self.assertTrue(res.ok, res.message)
        self.assertEqual(len(site.asked), 17)
        self.assertEqual(checked, site.asked)
        self.assertEqual(pauses, [1.0] * 16)
        self.assertFalse(any("/careers/apply" in u for u in site.asked))
        p = self.saved()["https://bissellcentre.org/career/team-lead-employment-readiness/"]
        self.assertEqual((p["structured"]["closing_date"], p["structured"]["salary_text"], p["listed_now"]), ("2026-11-27", "$30.00/hour", True))

    def test_crawl_delay_is_respected(self):
        listing = SOURCES["strathcona"]["url"]
        rows = sc.parse_listing(fx("strathcona_listing.html"), listing)
        pages = {listing: fx("strathcona_listing.html")}
        for r in rows:
            pages[r["url"]] = fx("strathcona_job1.html").replace("13053", r["job_id"])
        pauses = []
        res = run(SOURCES["strathcona"], Site(pages), self.out, sleep=pauses.append)
        self.assertTrue(res.ok, res.message)
        self.assertEqual(pauses, [4.0] * 8)

    def test_robots_refusal_and_listing_failure_keep_everything(self):
        res = run(SOURCES["bissell"], bissell_site(), self.out, robots=lambda u: False)
        self.assertEqual(res.status, "blocked_by_robots")
        run(SOURCES["bissell"], bissell_site(), self.out)
        before = self.saved()
        site = bissell_site(); site.fail.add(SOURCES["bissell"]["url"])
        self.assertEqual(run(SOURCES["bissell"], site, self.out, now=at(30)).status, "fetch_failed")
        self.assertEqual(self.saved(), before)
        self.assertEqual(run(SOURCES["bissell"], bissell_site(listing="<html><body></body></html>"), self.out, now=at(30)).status,
                         "no_postings_found")
        self.assertEqual(self.saved(), before)

    def test_second_run_only_rereads_the_listing_until_refresh_or_a_changed_date(self):
        run(SOURCES["bissell"], bissell_site(), self.out)
        site = bissell_site()
        run(SOURCES["bissell"], site, self.out, now=at(3))
        self.assertEqual(site.asked, [SOURCES["bissell"]["url"]])
        changed = fx("bissell_listing.html").replace("December 11th, 2026", "December 18th, 2026", 1)
        site = bissell_site(listing=changed)
        run(SOURCES["bissell"], site, self.out, now=at(4))
        self.assertEqual(len(site.asked), 2)                              # the amended job only
        site = bissell_site(listing=changed)
        run(SOURCES["bissell"], site, self.out, now=at(100))
        self.assertEqual(site.asked, [SOURCES["bissell"]["url"]])         # days later, nothing changed: still the list only
        site = bissell_site()
        run(SOURCES["bissell"], site, self.out, now=at(170))
        self.assertEqual(len(site.asked), 17)                             # older than refresh_hours (a week): all again

    def test_a_job_leaving_the_listing_is_kept_and_marked(self):
        run(SOURCES["bissell"], bissell_site(), self.out)
        soup_less = fx("bissell_listing.html").replace("https://bissellcentre.org/career/team-lead-service-navigation/",
                                                       "https://bissellcentre.org/about/")
        run(SOURCES["bissell"], bissell_site(listing=soup_less), self.out, now=at(3))
        gone = self.saved()["https://bissellcentre.org/career/team-lead-service-navigation/"]
        self.assertFalse(gone["listed_now"])
        self.assertTrue(gone["document_text"])

    def test_a_list_made_shorter_on_purpose_is_counted_anew_once(self):
        """Terra Centre (2026-12-26) had been read from another charity's list: its 12 jobs would have stayed for ever."""
        run(SOURCES["bissell"], bissell_site(), self.out)
        short = fx("bissell_listing.html")
        for url in sorted(self.saved())[2:]:
            short = short.replace(url, "https://bissellcentre.org/about/")
        listed = lambda: sum(p["listed_now"] for p in self.saved().values())
        self.assertEqual(listed(), 16)
        run(SOURCES["bissell"], bissell_site(listing=short), self.out, now=at(3))
        self.assertEqual(listed(), 16)                                    # not trusted: less than half
        changed = {**SOURCES["bissell"], "list_changed": at(3.5)}
        run(changed, bissell_site(listing=short), self.out, now=at(4))
        self.assertEqual(listed(), 2)
        run(changed, bissell_site(), self.out, now=at(5))
        run(changed, bissell_site(listing=short), self.out, now=at(6))
        self.assertEqual(listed(), 16)                                    # from then on compared again

    def test_a_failed_job_page_keeps_its_text_and_is_never_closed(self):
        run(SOURCES["bissell"], bissell_site(), self.out)
        url = "https://bissellcentre.org/career/team-lead-employment-readiness/"
        site = bissell_site(); site.fail.add(url)
        run(SOURCES["bissell"], site, self.out, now=at(170))
        p = self.saved()[url]
        self.assertTrue(p["listed_now"])
        self.assertIn("HTTP 500", p["retrieval_error"])
        self.assertIn("Who We Are?", p["document_text"])

    def test_beaumont_requests_only_the_list_and_job_description_pages(self):
        listing = SOURCES["beaumont"]["url"]
        job = "https://cityofbeaumont.applytojob.com/apply/LQ3go5k3XZ/Project-Manager-Infrastructure-Project-Design-And-Delivery"
        site = Site({listing: fx("beaumont_listing.html"), job: fx("beaumont_job1.html")})
        self.assertTrue(run(SOURCES["beaumont"], site, self.out).ok)
        self.assertEqual(site.asked, [listing, job])

    def test_grande_prairie_reads_the_city_table_only(self):
        listing = SOURCES["grandeprairie"]["url"]
        site = Site({listing: fx("grandeprairie_listing.html")})
        res = run(SOURCES["grandeprairie"], site, self.out)
        self.assertTrue(res.ok, res.message)
        self.assertEqual(site.asked, [listing])                           # the portal is never requested
        p = self.saved("grandeprairie")["https://cityofgp.startdate.ca/#/career/info/public/1428?language=en"]
        self.assertEqual((p["title"], p["document_text"], p["structured"]["closing_date"]), ("Logistics Worker I", None, "2026-12-04"))


# ------------------------------------------------------------------ normalize, the job list, and the matcher's self-checks
def collect_all(out):
    pages = {}
    for sid, fixture in (("bissell", "bissell_listing.html"), ("strathcona", "strathcona_listing.html"),
                         ("beaumont", "beaumont_listing.html"), ("grandeprairie", "grandeprairie_listing.html")):
        pages[SOURCES[sid]["url"]] = fx(fixture)
    pages.update(bissell_site().pages)
    for r in sc.parse_listing(fx("strathcona_listing.html"), SOURCES["strathcona"]["url"]):
        pages[r["url"]] = fx("strathcona_job3.html" if r["job_id"] == "13051" else "strathcona_job1.html").replace(
            "Competition number 13053", f"Competition number {r['job_id']}")
    pages["https://cityofbeaumont.applytojob.com/apply/LQ3go5k3XZ/Project-Manager-Infrastructure-Project-Design-And-Delivery"] = \
        fx("beaumont_job1.html")
    site = Site(pages)
    for sid in ("bissell", "strathcona", "beaumont", "grandeprairie"):
        res = run(SOURCES[sid], site, out)
        assert res.ok, (sid, res.message)
    srcs = [SOURCES[s] for s in ("bissell", "strathcona", "beaumont", "grandeprairie")]
    return normalize_all(out, srcs), storage.read_jobs(out / "normalized" / "jobs.json")["jobs"]


class Downstream(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.res, cls.jobs = collect_all(Path(cls.tmp.name))
        cls.by = {}
        for j in cls.jobs:
            cls.by.setdefault(j["source_id"], []).append(j)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_every_job_is_valid_and_kept(self):
        self.assertEqual((self.res.rejected, self.res.problems), ([], []))
        self.assertEqual({k: len(v) for k, v in self.by.items()}, {"bissell": 16, "strathcona": 8, "beaumont": 1, "grandeprairie": 10})

    def test_fields(self):
        s = {j["source_job_id"]: j for j in self.by["strathcona"]}["13051"]
        self.assertEqual((s["company"], s["division"], s["salary_text"], s["closing_date"], s["location"]),
                         ("Strathcona County", "Finance Taxation and Assessment", "$105,378.00 - $131,713.40", "2026-12-07",
                          "Sherwood Park, AB"))
        b = self.by["beaumont"][0]
        self.assertEqual((b["division"], b["location"], b["closing_date"]), ("Infrastructure & Engineering", "Beaumont, AB", "2026-12-18"))
        g = {j["source_job_id"]: j for j in self.by["grandeprairie"]}["1428"]
        self.assertEqual((g["description"], g["closing_date"], g["employment_status"]), (None, "2026-12-04", "Temporary, Part-time"))
        self.assertIn("no_document_text", g["warnings"])

    def test_board_names_and_places(self):
        for sid, name in (("bissell", "Bissell Centre"), ("strathcona", "Strathcona County"), ("beaumont", "City of Beaumont"),
                          ("grandeprairie", "City of Grande Prairie")):
            self.assertEqual(board.NAMES[sid], name)
        self.assertEqual(board.split_places("Sherwood Park, AB", "strathcona"), ["Sherwood Park"])
        self.assertEqual(board.split_places("Grande Prairie, AB", "grandeprairie"), ["Grande Prairie"])

if __name__ == "__main__":
    unittest.main()
