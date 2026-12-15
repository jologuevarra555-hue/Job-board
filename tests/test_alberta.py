"""Tests for the Government of Alberta source.

 REAL  - use the real pages your probe saved on 2026-10-14 (tests/fixtures/alberta_*). They prove the reader works
         on those pages; they say nothing about jobs or wordings that are not in them.
 LOGIC - small made-up pages and a fake downloader (the 3 real job pages, a made-up listing) to check the safety
         rules. They never touch the internet."""
import json
import re
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest import mock

from pipeline.fetch import FetchError, Fetched
from pipeline.normalize import normalize_all
from pipeline.run import run_source
from pipeline.sources import goa_successfactors as g
from pipeline.storage import read_json

FIX = Path(__file__).parent / "fixtures"
BASE = "https://jobpostings.alberta.ca"
FIRST = BASE + "/search/"
SOURCE = {"id": "alberta", "company": "Government of Alberta", "adapter": "goa_successfactors", "url": FIRST,
          "default_location": "Alberta", "refresh_hours": 24}
# The fake downloader says every page was fetched at FETCHED_AT. The collector decides whether a saved copy is old enough
# to download again by comparing it with its own clock (refresh_hours, default 24). That clock is pinned in run() below,
# relative to FETCHED_AT, so these tests give the same result on any day; they used to fail once the real date passed
# FETCHED_AT + 24 hours.
FETCHED_AT = "2026-10-14T10:00:00+00:00"
CLOCK = datetime.fromisoformat(FETCHED_AT) + timedelta(hours=2)    # "now" for the collector: 2 hours after the downloads


def at(offset_hours=0):
    """The collector's clock, offset_hours after the default test time, in the format the collector uses."""
    return (CLOCK + timedelta(hours=offset_hours)).isoformat(timespec="seconds")


JOBS = [  # the three real job pages
    ("606490017", "Edmonton-Manager%2C-Financial-Operations", "Manager, Financial Operations", "Edmonton, AB", "2026-09-25"),
    ("606697817", "Edmonton-Manager%2C-Cloud-Ops", "Manager, Cloud Ops", "Edmonton, AB", "2026-10-02"),
    ("606704617", "Calgary-Policy-Advisor-Continuing-Care", "Policy Advisor - Continuing Care", "Calgary, AB", "2026-10-02"),
]


def job_html(jid):
    return (FIX / f"alberta_job_{jid}.html").read_text(encoding="utf-8")


def row(j):
    jid, slug, title, loc, posted = j
    y, m, d = posted.split("-")
    mon = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][int(m) - 1]
    return (f'<tr class="data-row"><td class="colTitle"><span class="jobTitle hidden-phone"><a href="/job/{slug}/{jid}/" '
            f'class="jobTitle-link">{title}</a></span></td><td class="colLocation hidden-phone"><span class="jobLocation">{loc}'
            f'</span></td><td class="colDate"><span class="jobDate">{mon} {int(d)}, {y}</span></td></tr>')


def search_html(rows, first, total, page2=True):
    link = ('<a href="?q=&amp;sortColumn=referencedate&amp;sortDirection=desc&amp;startrow=2" rel="nofollow" '
            'title="Page 2">2</a>' if page2 else "")
    return (f'<html><body><span class="paginationLabel">Results <b>{first} – {first + len(rows) - 1}</b> of <b>{total}</b>'
            f'</span><ul class="pagination">{link}</ul><table><tbody>{"".join(row(j) for j in rows)}</tbody></table></body></html>')


class FakeSite:
    """Listing of 3 jobs, 2 per page. total_says lets a test make the site announce a wrong total."""

    def __init__(self, jobs=JOBS, total_says=None):
        self.jobs, self.asked, self.broken, self.total_says = list(jobs), [], {}, total_says

    def fetch(self, url, **kw):
        self.asked.append(url)
        if url in self.broken:
            raise self.broken[url]
        total = self.total_says if self.total_says is not None else len(self.jobs)
        if url == FIRST:
            body = search_html(self.jobs[:2], 1, total, page2=total > 2)
        elif "startrow=2" in url:
            body = search_html(self.jobs[2:], 3, total, page2=False)
        else:
            jid = re.search(r"/job/[^/]+/(\d+)/", url).group(1)
            body = self.broken.get("page_" + jid) or job_html(jid)
        b = body.encode()
        return Fetched(url, url, 200, "text/html", b, "sha", FETCHED_AT)


def run(site, out, source=SOURCE, now=None, **kw):
    """Run the Alberta collector against the fake site, with its clock pinned (default: 2 hours after the downloads)."""
    with mock.patch.object(g, "utcnow", lambda: now or at()):
        return run_source(source, out, fetch_fn=site.fetch, robots_fn=lambda u: True, sleep=lambda s: None, **kw)


def job_url(j):
    return f"{BASE}/job/{j[1]}/{j[0]}/"


class RealPageTests(unittest.TestCase):
    """REAL"""

    def test_search_page_1(self):
        r = g.parse_search_page((FIX / "alberta_search_1.html").read_text(encoding="utf-8"), FIRST)
        self.assertEqual((len(r["rows"]), r["total"], r["first"]), (25, 137, 1))
        self.assertIn("startrow=25", r["page2"])
        self.assertTrue(r["page2"].startswith(BASE))
        first = r["rows"][0]
        self.assertEqual((first["job_id"], first["location"], first["posted"]), ("605716417", "Calgary, AB", "2026-10-14"))
        self.assertTrue(all("/job/" in x["url"] for x in r["rows"]))
        self.assertEqual(len({x["url"] for x in r["rows"]}), 25)

    def test_search_page_2_does_not_overlap_page_1(self):
        a = g.parse_search_page((FIX / "alberta_search_1.html").read_text(encoding="utf-8"), FIRST)
        b = g.parse_search_page((FIX / "alberta_search_2.html").read_text(encoding="utf-8"), FIRST)
        self.assertEqual((len(b["rows"]), b["first"], b["total"]), (25, 26, 137))
        self.assertFalse({x["url"] for x in a["rows"]} & {x["url"] for x in b["rows"]})

    def test_page_url_replaces_startrow(self):
        t = "https://jobpostings.alberta.ca/search/?q=&sortColumn=referencedate&sortDirection=desc&startrow=25"
        self.assertTrue(g.page_url(t, 50).endswith("startrow=50"))
        self.assertEqual(g.page_url(t, 50).count("startrow"), 1)

    def test_manager_financial_operations(self):
        j = g.parse_job_page(job_html("606490017"))
        self.assertEqual(j["source_job_id"], "87957")
        self.assertEqual(j["title"], "Manager, Financial Operations")
        self.assertEqual(j["department"], "Technology and Innovation")
        self.assertEqual(j["classification"], "Manager Zone 2")
        self.assertEqual(j["employment_status"], "Permanent, Full Time")
        self.assertEqual(j["closing_date"], "2026-10-14")
        self.assertEqual(j["closing_date_text"], "October 14, 2026")
        self.assertEqual(j["posted_date"], "2026-09-25")
        self.assertEqual(j["salary_text"], "$3,920.66 to $5,276.07 bi-weekly ($102,329 - $137,705/year)")
        self.assertEqual(j["location"], "Edmonton")
        self.assertIn("Role Responsibilities", j["text"])
        self.assertNotIn("<", j["text"])

    def test_policy_advisor_two_cities(self):
        j = g.parse_job_page(job_html("606704617"))
        self.assertEqual(j["location"], "Calgary or Edmonton")
        self.assertEqual(j["header_location"], "Calgary, AB")
        self.assertEqual(j["closing_date"], "2026-10-15")
        self.assertEqual(j["source_job_id"], "87184")

    def test_cloud_ops_title_comes_from_the_page_header(self):
        j = g.parse_job_page(job_html("606697817"))
        self.assertEqual(j["title"], "Manager, Cloud Ops")      # the 'Job Title:' line says "Manager, CloudOps"
        self.assertEqual(j["closing_date"], "2026-10-20")

    def test_valid_through_agrees_with_closing_date(self):
        # valid-through is kept only as a cross-check: 06:00 UTC on the next day is midnight at the end of the closing day
        j = g.parse_job_page(job_html("606490017"))
        self.assertEqual(j["valid_through_text"], "Thu Oct 15 06:00:00 UTC 2026")


class SnippetTests(unittest.TestCase):
    """LOGIC (made-up snippets)"""

    def test_dates(self):
        self.assertEqual(g.parse_long_date("October 14, 2026"), "2026-10-14")
        self.assertEqual(g.parse_long_date("Oct 2, 2026"), "2026-10-02")
        self.assertEqual(g.parse_long_date("14 October 2026"), "2026-10-14")
        self.assertEqual(g.parse_long_date("Sept 3, 2026"), "2026-09-03")
        for bad in ("Open until suitable candidate found", "Until filled", "", None, "Feb 30, 2026", "Octopus 4, 2026"):
            self.assertIsNone(g.parse_long_date(bad), bad)

    def test_labels_sharing_a_line_are_split(self):
        t = "Job Information\nJob Title: Clerk Job Requisition ID: 12 Ministry: Health\nClosing Date: Open until suitable candidate found"
        lab = g.read_labels(t)
        self.assertEqual((lab["Job Title"], lab["Job Requisition ID"], lab["Ministry"]), ("Clerk", "12", "Health"))
        self.assertEqual(lab["Closing Date"], "Open until suitable candidate found")

    def test_only_the_first_value_of_a_label_counts(self):
        self.assertEqual(g.read_labels("Location: Edmonton\nLocation: Elsewhere")["Location"], "Edmonton")

    def test_open_ended_closing_text_stays_text(self):
        html = job_html("606490017").replace("Closing Date:\xa0October 14, 2026", "Closing Date:\xa0Open until suitable candidate found")
        j = g.parse_job_page(html)
        self.assertIsNone(j["closing_date"])
        self.assertEqual(j["closing_date_text"], "Open until suitable candidate found")

    def test_missing_closing_date_is_none(self):
        html = job_html("606490017").replace("Closing Date:", "Deadline:")
        j = g.parse_job_page(html)
        self.assertIsNone(j["closing_date"])
        self.assertIsNone(j["closing_date_text"])

    def test_not_a_job_page(self):
        for html in ("<html></html>", "<h1 id='job-title'>X</h1><span class='jobdescription'>just words</span>"):
            with self.assertRaises(g.ParseError):
                g.parse_job_page(html)


class FetchStepTests(unittest.TestCase):
    """LOGIC"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.out = Path(self.tmp.name)
        self.raw = self.out / "raw" / "alberta" / "postings.json"

    def test_first_run_follows_the_sites_own_page_links(self):
        site = FakeSite()
        r = run(site, self.out)
        self.assertEqual(r.status, "ok")
        self.assertEqual(site.asked[0], FIRST)
        self.assertTrue(site.asked[1].endswith("startrow=2"))
        self.assertEqual(len(site.asked), 5)                       # 2 listing pages + 3 job pages
        self.assertFalse(any(re.search(r"talentcommunity|applybutton|services", u) for u in site.asked))
        doc = read_json(self.raw)
        self.assertTrue(doc["listing_complete"])
        self.assertEqual({p["source_job_id"] for p in doc["postings"]}, {"87957", "88224", "87184"})
        self.assertTrue(all(p["listed_now"] for p in doc["postings"]))

    def test_second_run_only_rereads_the_listing(self):
        run(FakeSite(), self.out)
        site = FakeSite()
        run(site, self.out)
        self.assertEqual(len(site.asked), 2)

    def test_old_copy_is_refreshed(self):
        run(FakeSite(), self.out)
        site = FakeSite()
        run(site, self.out, source={**SOURCE, "refresh_hours": 0})
        self.assertEqual(len(site.asked), 5)

    def test_saved_copies_are_downloaded_again_once_older_than_refresh_hours(self):
        run(FakeSite(), self.out)                       # downloads at FETCHED_AT; refresh_hours is 24
        site = FakeSite()
        run(site, self.out, now=at(21))                 # 23 hours later: only the listing is read again
        self.assertEqual(len(site.asked), 2)
        site = FakeSite()
        run(site, self.out, now=at(23))                 # 25 hours later: every job page is downloaded again
        self.assertEqual(len(site.asked), 5)

    def test_changed_listing_date_forces_a_reread(self):
        run(FakeSite(), self.out)
        jobs = [JOBS[0], JOBS[1], (*JOBS[2][:4], "2026-10-12")]
        site = FakeSite(jobs=jobs)
        run(site, self.out)
        self.assertEqual(len(site.asked), 3)

    def test_job_leaving_a_complete_listing_is_marked_not_deleted(self):
        run(FakeSite(), self.out)
        run(FakeSite(jobs=JOBS[:2]), self.out)
        posts = {p["source_job_id"]: p for p in read_json(self.raw)["postings"]}
        self.assertEqual(len(posts), 3)
        self.assertFalse(posts["87184"]["listed_now"])
        self.assertTrue(posts["87957"]["listed_now"])
        self.assertIsNotNone(posts["87184"]["document_text"])

    def test_incomplete_listing_marks_nothing_as_gone(self):
        run(FakeSite(), self.out)
        r = run(FakeSite(jobs=JOBS[:2], total_says=5), self.out)
        self.assertIn("WARNING", r.message)
        doc = read_json(self.raw)
        self.assertFalse(doc["listing_complete"])
        self.assertTrue(all(p["listed_now"] for p in doc["postings"]))

    def test_listing_page_failure_keeps_everything(self):
        run(FakeSite(), self.out)
        before = self.raw.read_bytes()
        site = FakeSite()
        site.broken[next(u for u in [FIRST + "?q=&sortColumn=referencedate&sortDirection=desc&startrow=2"])] = FetchError("HTTP 503", 503)
        self.assertEqual(run(site, self.out).status, "fetch_failed")
        self.assertEqual(self.raw.read_bytes(), before)

    def test_first_page_failure_keeps_everything(self):
        run(FakeSite(), self.out)
        before = self.raw.read_bytes()
        site = FakeSite()
        site.broken[FIRST] = FetchError("HTTP 500", 500)
        self.assertEqual(run(site, self.out).status, "fetch_failed")
        self.assertEqual(self.raw.read_bytes(), before)

    def test_empty_or_changed_listing_is_not_all_closed(self):
        run(FakeSite(), self.out)
        before = self.raw.read_bytes()
        for jobs in ([],):
            site = FakeSite(jobs=jobs)
            r = run(site, self.out)
            self.assertIn(r.status, ("no_postings_found", "parse_failed"))
            self.assertEqual(self.raw.read_bytes(), before)

    def test_page_without_results_line_is_a_parse_failure(self):
        run(FakeSite(), self.out)
        before = self.raw.read_bytes()

        class Odd(FakeSite):
            def fetch(self, url, **kw):
                self.asked.append(url)
                return Fetched(url, url, 200, "text/html", b"<html><body>maintenance</body></html>", "s", "t")

        self.assertEqual(run(Odd(), self.out).status, "parse_failed")
        self.assertEqual(self.raw.read_bytes(), before)

    def test_one_bad_job_page_keeps_old_data_and_title_comes_from_listing(self):
        site = FakeSite()
        site.broken["page_606490017"] = "<html>layout changed</html>"
        run(site, self.out)
        p = next(p for p in read_json(self.raw)["postings"] if p["canonical_url"].endswith("606490017/"))
        self.assertEqual(p["title"], "Manager, Financial Operations")       # no "Job 123" placeholder
        self.assertTrue(p["retrieval_error"])
        self.assertTrue(p["listed_now"])
        self.assertTrue((self.out / "raw" / "alberta" / "failed" / "606490017.html").exists())

    def test_http_410_rules(self):
        site = FakeSite()
        site.broken[job_url(JOBS[0])] = FetchError("HTTP 410", 410)
        run(site, self.out)
        doc = read_json(self.raw)
        self.assertEqual(len(doc["postings"]), 2)                       # never read: no record
        self.assertIn(job_url(JOBS[0]), doc["gone"])
        site2 = FakeSite()
        run(site2, self.out)
        self.assertFalse(any(u == job_url(JOBS[0]) for u in site2.asked))   # not asked again while unchanged
        # read earlier, then 410: data kept, marked removed
        run(FakeSite(), Path(self.tmp.name) / "b")
        site3 = FakeSite()
        site3.broken[job_url(JOBS[1])] = FetchError("HTTP 410", 410)
        run(site3, Path(self.tmp.name) / "b", source={**SOURCE, "refresh_hours": 0})
        p = next(p for p in read_json(Path(self.tmp.name) / "b" / "raw" / "alberta" / "postings.json")["postings"]
                 if p["source_job_id"] == "88224")
        self.assertFalse(p["listed_now"])
        self.assertIsNotNone(p["document_text"])
        self.assertIsNone(p["retrieval_error"])

    def test_other_errors_are_never_closed(self):
        for status in (404, 500, None):
            with tempfile.TemporaryDirectory() as d:
                site = FakeSite()
                site.broken[job_url(JOBS[0])] = FetchError("boom", status)
                run(site, Path(d))
                doc = read_json(Path(d) / "raw" / "alberta" / "postings.json")
                p = next(p for p in doc["postings"] if p["canonical_url"] == job_url(JOBS[0]))
                self.assertTrue(p["listed_now"])
                self.assertTrue(p["retrieval_error"])
                self.assertEqual(doc["gone"], {})


class EndToEndTests(unittest.TestCase):
    """LOGIC (real job pages through the real normalize and filter code)"""

    def test_normalize_and_filter(self):
        from pipeline.filtering import evaluate, load_filters
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            run(FakeSite(), out)
            res = normalize_all(out, [SOURCE])
            self.assertEqual((res.total, res.rejected, res.problems), (3, [], []))
            jobs = {j["source_job_id"]: j for j in read_json(out / "normalized" / "jobs.json")["jobs"]}
            j = jobs["87957"]
            self.assertEqual((j["company"], j["division"], j["unit"]), ("Government of Alberta", "Technology and Innovation", "Manager Zone 2"))
            self.assertEqual(j["closing_date"], "2026-10-14")
            self.assertEqual(j["employment_status"], "Permanent, Full Time")
            self.assertEqual(j["location"], "Edmonton")
            self.assertEqual(j["location_basis"], "structured")
            f = Path(d) / "f.toml"
            f.write_text('[keywords]\ninclude=["manager"]\n[closing]\ntimezone="America/Edmonton"\n')
            cfg = load_filters(f)
            self.assertTrue(evaluate(j, cfg, date(2026, 10, 14))["match"])          # closes today: still open
            gone = evaluate(j, cfg, date(2026, 10, 15))
            self.assertFalse(gone["match"])
            self.assertTrue(any("closed" in r for r in gone["reasons"]))


class SaveScriptTests(unittest.TestCase):
    """LOGIC: the data-saving script must pick up this source's records, and only the intended files."""

    def test_alberta_files_are_in_the_save_list(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("save_data", Path(__file__).parent.parent / "scripts" / "save_data.py")
        sd = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sd)
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            run(FakeSite(), out / "data")
            (out / "data" / "raw" / "alberta" / "failed").mkdir(parents=True, exist_ok=True)
            (out / "data" / "raw" / "alberta" / "failed" / "1.html").write_text("x")
            (out / "data" / "normalized").mkdir(parents=True, exist_ok=True)
            (out / "data" / "normalized" / "jobs.json").write_text("{}")
            files = sd.output_files(out)
            self.assertIn("data/raw/alberta/postings.json", files)
            self.assertNotIn("data/raw/alberta/listing.latest.html", files)
            self.assertFalse(any("/failed/" in f for f in files))


if __name__ == "__main__":
    unittest.main()
