"""Tests for the City of Calgary source.

 REAL  - use the real pages your probe saved on 2026-10-15 (tests/fixtures/calgary_*): the careers page (only its
         "Job opportunities" section kept) and job 315418 on recruiting.calgary.ca (only the posting kept, session
         fields removed). They prove the reader works on those pages; they say nothing about wordings not in them.
 LOGIC - a made-up careers page and a fake downloader (job pages made from the real one) to check the safety rules.
         They never touch the internet."""
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest import mock

from pipeline import board
from pipeline.fetch import FetchError, Fetched
from pipeline.normalize import normalize_all
from pipeline.run import run_source
from pipeline.sources import calgary_peoplesoft as c
from pipeline.storage import read_json

FIX = Path(__file__).parent / "fixtures"
LISTING = "https://www.calgary.ca/careers.html"
SOURCE = {"id": "calgary", "company": "City of Calgary", "adapter": "calgary_peoplesoft", "url": LISTING,
          "default_location": "Calgary, AB", "refresh_hours": 24}
JOB_URL = ("https://recruiting.calgary.ca/psc/hcm/EMPLOYEE/HRMS/c/HRS_HRAM_FL.HRS_CG_SEARCH_FL.GBL?FOCUS=Applicant"
           "&Page=HRS_APP_JBPST_FL&JobOpeningId={}&PostingSeq=1&SiteId=1")
# The collector's clock is pinned relative to FETCHED_AT (see test_alberta.py for why), so results never depend on today's date.
FETCHED_AT = "2026-10-15T10:00:00+00:00"
CLOCK = datetime.fromisoformat(FETCHED_AT) + timedelta(hours=2)
REAL_JOB = (FIX / "calgary_job_315418.html").read_text(encoding="utf-8")
COOKIE_ERROR = ("<html><head><title>An error has occurred.</title></head><body><h1>PeopleSoft</h1><p>You must have cookies "
                "enabled in order to sign in to your PeopleSoft application.</p></body></html>")


def at(offset_hours=0):
    return (CLOCK + timedelta(hours=offset_hours)).isoformat(timespec="seconds")


def listing_html(jobs, heading=True):
    """jobs: [(id, title, category, 'YYYY/MM/DD')] in one table per category, like the real page."""
    out = ["<html><body>", "<h2>Job opportunities</h2>" if heading else "<h2>Something else</h2>"]
    for cat in dict.fromkeys(j[2] for j in jobs):
        out.append(f"<h3>{cat}</h3><table class='cui mb-responsive'><thead><tr><th>Job title</th><th>Closing date</th></tr>"
                   "</thead><tbody>")
        for jid, title, cat2, closing in (j for j in jobs if j[2] == cat):
            href = JOB_URL.format(jid).replace("&", "&amp;")
            out.append(f"<tr><td><span class='table-label'>Job title: </span><a class='job-title' href='{href}' mms1='{cat2}'>"
                       f"{title}</a></td><td class='job-closing-date'><span class='table-label'>Closing date: </span>{closing}"
                       "</td></tr>")
        out.append("</tbody></table>")
    return "".join(out) + "</body></html>"


def job_html(jid, title):
    return REAL_JOB.replace("Capital Grant Consultant", title).replace("315418", jid)


JOBS = [("315418", "Capital Grant Consultant", "Accounting/Finance", "2026/10/26"),
        ("315441", "Capital Consultant", "Accounting/Finance", "2026/10/23"),
        ("315500", "Traffic Engineer", "Engineering and Geoscience", "2026/10/30")]


class FakeSite:
    def __init__(self, jobs=JOBS, listing=None, fail=(), status=None, pages=None):
        self.jobs, self.listing, self.fail, self.status = list(jobs), listing, set(fail), status
        self.pages = pages or {}
        self.asked = []

    def fetch(self, url, **kw):
        self.asked.append(url)
        if url in self.fail:
            raise FetchError(f"{url}: HTTP {self.status or 500}", status=self.status or 500)
        if url == LISTING:
            body = self.listing if self.listing is not None else listing_html(self.jobs)
        else:
            jid = url.split("JobOpeningId=")[1].split("&")[0]
            title = next((t for i, t, _, _ in self.jobs if i == jid), "Old Job")
            body = self.pages.get(jid, job_html(jid, title))
        return Fetched(url, url, 200, "text/html", body.encode("utf-8"), "sha", FETCHED_AT)


def run(site, out, now=None, **kw):
    with mock.patch.object(c, "utcnow", lambda: now or at()):
        return run_source(SOURCE, out, fetch_fn=site.fetch, robots_fn=lambda u: True, sleep=lambda s: None, **kw)


class RealPages(unittest.TestCase):
    def test_careers_page(self):
        rows = c.parse_listing((FIX / "calgary_listing.html").read_text(encoding="utf-8"), LISTING)
        self.assertEqual(len(rows), 58)
        self.assertEqual(len({r["job_id"] for r in rows}), 58)
        self.assertEqual(rows[0], {"url": JOB_URL.format("315418"), "job_id": "315418", "title": "Capital Grant Consultant",
                                   "category": "Accounting/Finance", "closing_date": "2026-10-26", "closing_text": "2026/10/26"})
        self.assertEqual(len({r["category"] for r in rows}), 13)
        self.assertTrue(all(r["closing_date"] for r in rows))
        self.assertIn("Journeyperson 1 Parts Technician - Rover", [r["title"] for r in rows])

    def test_job_315418(self):
        j = c.parse_job_page(REAL_JOB)
        text = j.pop("text")
        self.assertEqual((j["source_job_id"], j["title"]), ("315418", "Capital Grant Consultant"))
        self.assertEqual(j["employment_status"], "Regular, Full-Time")
        self.assertEqual(j["department"], "Capital Planning and Business Services")
        self.assertEqual(j["union"], "CUPE Local 38")
        self.assertEqual(j["salary_text"], "Pay Grade 12 $48.54 - 64.88 per hour")
        self.assertEqual((j["location"], j["work_address"]), ("Calgary, Alberta, Canada", "800 Macleod Trail SE"))
        self.assertEqual((j["closing_date"], j["closing_date_text"]), ("2026-10-26", "October 26th, 2026"))
        self.assertIn("A degree in Business, Public Administration, Economics, Law, Finance, Engineering, Planning or related "
                      "discipline.", text)
        self.assertTrue(text.startswith("If you are committed to public service"))
        self.assertTrue(text.rstrip().endswith("Job ID: 315418"))
        self.assertNotIn("Search Results", text)                         # the site's search panel is not part of the posting

    def test_fixtures_hold_no_session_codes(self):
        for f in ("calgary_job_315418.html", "calgary_listing.html"):
            page = (FIX / f).read_text(encoding="utf-8")
            for code in ("ICSID", "ICStateNum", "PS_TOKEN", "PSJSESSIONID"):
                self.assertNotIn(code, page, f)
            self.assertNotRegex(page, r"ptnbsid=(?!REMOVED)")


class Reading(unittest.TestCase):
    def test_cookie_error_page_is_a_session_problem(self):
        with self.assertRaises(c.SessionRefused):
            c.parse_job_page(COOKIE_ERROR)

    def test_not_a_job_page(self):
        with self.assertRaises(c.ParseError):
            c.parse_job_page("<html><title>Careers</title><body><p>Search Results</p></body></html>")

    def test_only_job_pages_on_the_recruiting_site_are_followed(self):
        self.assertEqual(c.job_link(JOB_URL.format("1"), LISTING), (JOB_URL.format("1"), "1"))
        for href in (JOB_URL.format("1").replace("recruiting.calgary.ca", "example.com"),
                     JOB_URL.format("1").replace("HRS_APP_JBPST_FL", "HRS_APP_SCHJOB"),       # search / sign-in page
                     JOB_URL.format("abc"), JOB_URL.format("1").replace("https:", "http:"), "/careers/hiring.html"):
            self.assertIsNone(c.job_link(href, LISTING), href)

    def test_missing_heading_is_a_parse_error_and_no_links_is_empty(self):
        with self.assertRaises(c.ParseError):
            c.parse_listing(listing_html(JOBS, heading=False), LISTING)
        self.assertEqual(c.parse_listing(listing_html([]), LISTING), [])

    def test_dates(self):
        self.assertEqual(c.slash_date(" 2026/10/26 "), "2026-10-26")
        for bad in ("2026/13/01", "26/10/2026", "", None, "Open until filled"):
            self.assertIsNone(c.slash_date(bad), bad)
        self.assertEqual(c.read_labels("Apply By: October 26th, 2026\nApply By: later\nUnion:\n"), {"Apply By": "October 26th, 2026"})


class Fetching(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def saved(self):
        return {p["source_job_id"]: p for p in read_json(self.out / "raw" / "calgary" / "postings.json")["postings"]}

    def test_first_run_reads_the_listing_then_each_job_with_a_pause(self):
        site, pauses = FakeSite(), []
        with mock.patch.object(c, "utcnow", lambda: at()):
            res = run_source(SOURCE, self.out, fetch_fn=site.fetch, robots_fn=lambda u: True, sleep=pauses.append)
        self.assertTrue(res.ok, res.message)
        self.assertEqual(site.asked, [LISTING] + [JOB_URL.format(j[0]) for j in JOBS])
        self.assertEqual(pauses, [1.0] * 3)
        p = self.saved()["315500"]
        self.assertEqual((p["title"], p["section"], p["listed_now"]), ("Traffic Engineer", "Engineering and Geoscience", True))
        self.assertEqual(p["structured"]["closing_date"], "2026-10-30")       # the careers page's date is the current one
        self.assertEqual(p["structured"]["category"], "Engineering and Geoscience")
        self.assertIn("Qualifications", p["document_text"])

    def test_real_runs_keep_guest_cookies_tests_do_not(self):
        calls = []
        with mock.patch.object(c, "cookie_session", lambda: calls.append(1) or FakeSite().fetch), \
                mock.patch.object(c, "default_fetch", FakeSite().fetch):
            c.fetch_source(SOURCE, self.out, fetch_fn=c.default_fetch, robots_fn=lambda u: True, sleep=lambda s: None)
        self.assertEqual(calls, [1])
        run(FakeSite(), self.out)
        self.assertEqual(calls, [1])

    def test_robots_is_checked_for_every_page(self):
        checked = []
        site = FakeSite()
        with mock.patch.object(c, "utcnow", lambda: at()):
            run_source(SOURCE, self.out, fetch_fn=site.fetch, robots_fn=lambda u: checked.append(u) or True,
                       sleep=lambda s: None)
        self.assertEqual(checked, site.asked)
        res = run_source(SOURCE, self.out / "x", fetch_fn=FakeSite().fetch, robots_fn=lambda u: False, sleep=lambda s: None)
        self.assertEqual(res.status, "blocked_by_robots")

    def test_second_run_only_rereads_the_listing(self):
        run(FakeSite(), self.out)
        site = FakeSite()
        run(site, self.out, now=at(3))
        self.assertEqual(site.asked, [LISTING])

    def test_saved_copies_are_downloaded_again_once_older_than_refresh_hours(self):
        run(FakeSite(), self.out)
        site = FakeSite()
        run(site, self.out, now=at(21))
        self.assertEqual(len(site.asked), 1)
        site = FakeSite()
        run(site, self.out, now=at(23))
        self.assertEqual(len(site.asked), 4)

    def test_a_changed_closing_date_forces_a_reread(self):
        run(FakeSite(), self.out)
        changed = [JOBS[0], (JOBS[1][0], JOBS[1][1], JOBS[1][2], "2026/11/06"), JOBS[2]]
        site = FakeSite(jobs=changed)
        run(site, self.out, now=at(1))
        self.assertEqual(site.asked, [LISTING, JOB_URL.format("315441")])
        self.assertEqual(self.saved()["315441"]["structured"]["closing_date"], "2026-11-06")

    def test_job_leaving_the_listing_is_marked_not_deleted(self):
        run(FakeSite(), self.out)
        run(FakeSite(jobs=JOBS[:2]), self.out, now=at(1))
        saved = self.saved()
        self.assertEqual(len(saved), 3)
        self.assertFalse(saved["315500"]["listed_now"])
        self.assertTrue(saved["315418"]["listed_now"])

    def test_a_sudden_drop_marks_nothing_as_gone(self):
        many = [(str(400000 + i), f"Job {i}", "Trades", "2026/10/30") for i in range(12)]
        run(FakeSite(jobs=many), self.out)
        res = run(FakeSite(jobs=many[:5]), self.out, now=at(1))
        self.assertIn("WARNING", res.message)
        self.assertTrue(all(p["listed_now"] for p in self.saved().values()))
        res = run(FakeSite(jobs=many[:11]), self.out, now=at(2))              # a normal change is trusted again
        self.assertEqual(sum(not p["listed_now"] for p in self.saved().values()), 1)
        self.assertNotIn("WARNING", res.message)

    def test_listing_failures_keep_everything(self):
        run(FakeSite(), self.out)
        before = (self.out / "raw" / "calgary" / "postings.json").read_bytes()
        for site, status in ((FakeSite(fail=[LISTING]), "fetch_failed"),
                             (FakeSite(listing=listing_html(JOBS, heading=False)), "parse_failed"),
                             (FakeSite(listing=listing_html([])), "no_postings_found")):
            res = run(site, self.out, now=at(30))
            self.assertEqual(res.status, status)
            self.assertIn("Kept 3 existing postings unchanged", res.message)
            self.assertEqual((self.out / "raw" / "calgary" / "postings.json").read_bytes(), before)

    def test_a_refused_session_keeps_the_old_text_and_is_never_closed(self):
        run(FakeSite(), self.out)
        old_text = self.saved()["315441"]["document_text"]
        site = FakeSite(pages={"315441": COOKIE_ERROR})
        run(site, self.out, now=at(30))
        p = self.saved()["315441"]
        self.assertIn("cookies", p["retrieval_error"])
        self.assertEqual(p["document_text"], old_text)
        self.assertTrue(p["listed_now"])
        self.assertFalse((self.out / "raw" / "calgary" / "failed").exists())  # the error page is not kept as evidence

    def test_other_errors_are_never_closed(self):
        for status in (404, 410, 500):
            with tempfile.TemporaryDirectory() as d:
                site = FakeSite(fail=[JOB_URL.format("315441")], status=status)
                res = run(site, Path(d))
                p = {x["source_job_id"]: x for x in res.postings}["315441"]
                self.assertTrue(p["listed_now"], status)
                self.assertIn(str(status), p["retrieval_error"])
                self.assertEqual(p["title"], "Capital Consultant")             # from the careers page

    def test_a_changed_job_page_is_kept_for_checking(self):
        site = FakeSite(pages={"315441": "<html><title>Careers</title><body>new layout</body></html>"})
        run(site, self.out)
        self.assertTrue((self.out / "raw" / "calgary" / "failed" / "315441.html").exists())
        self.assertIn("layout", self.saved()["315441"]["retrieval_error"])

    def test_limit_marks_nothing_as_gone(self):
        run(FakeSite(), self.out)
        site = FakeSite(jobs=JOBS[:1])
        run(site, self.out, now=at(30), limit=1)
        self.assertTrue(all(p["listed_now"] for p in self.saved().values()))


class Downstream(unittest.TestCase):
    def test_normalize_and_location_filter(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            run(FakeSite(), out)
            res = normalize_all(out, [SOURCE])
            self.assertEqual((res.total, res.rejected, res.problems), (3, [], []))
            j = {x["source_job_id"]: x for x in read_json(out / "normalized" / "jobs.json")["jobs"]}["315418"]
            self.assertEqual((j["company"], j["division"]), ("City of Calgary", "Capital Planning and Business Services"))
            self.assertEqual((j["closing_date"], j["closing_date_text"]), ("2026-10-26", "October 26th, 2026"))
            self.assertEqual(j["employment_status"], "Regular, Full-Time")
            self.assertEqual(j["salary_text"], "Pay Grade 12 $48.54 - 64.88 per hour")
            self.assertEqual((j["location"], j["location_basis"]), ("Calgary, Alberta, Canada", "structured"))
            self.assertEqual(j["listing_section"], "Accounting/Finance")
            self.assertEqual(board.split_places(j["location"], "calgary"), ["Calgary"])

    def test_the_page_names_the_source(self):
        self.assertEqual(board.NAMES["calgary"], "City of Calgary")


if __name__ == "__main__":
    unittest.main()
