"""Tests for the City of Edmonton source.

Two kinds, labelled:
 REAL  - use the real pages your probe saved on 2026-10-14 (tests/fixtures/edmonton_*). They prove the reader
         works on those pages. They cannot prove anything about jobs not in the fixtures.
 LOGIC - use those real pages through a fake downloader, or small made-up snippets, to check the safety
         rules (keep old data on failure, only re-download what changed...). They never touch the internet."""
import json
import re
import tempfile
import unittest
from datetime import date
from pathlib import Path

from pipeline.fetch import FetchError, Fetched
from pipeline.normalize import normalize_all
from pipeline.run import run_source
from pipeline.sources import edmonton_phenom as ed
from pipeline.storage import read_json

FIX = Path(__file__).parent / "fixtures"
SM = "https://recruitment.edmonton.ca/sitemap.xml"
JOBS = {  # real job pages, with the sitemap time the real sitemap gave them
    "55777": "Customer-Service-Representative-Clerk-II", "56240": "Environmental-Engineer",
    "56236": "Engineering-Technologist-I-Revised"}
SOURCE = {"id": "edmonton", "company": "City of Edmonton", "adapter": "edmonton_phenom",
          "url": "https://recruitment.edmonton.ca/search-results", "sitemap_url": SM,
          "default_location": "Edmonton, AB"}


def page(jid):
    return (FIX / f"edmonton_job_{jid}.html").read_text(encoding="utf-8")


def real_lastmods():
    return {jid: lm for u, jid, lm in ed.parse_sitemap((FIX / "edmonton_sitemap.xml").read_text(encoding="utf-8"))}


def sitemap_xml(ids, lastmods=None, extra=""):
    lm = {**real_lastmods(), **(lastmods or {})}
    rows = "".join(f"<url><loc>https://recruitment.edmonton.ca/job/{i}/{JOBS[i]}</loc><lastmod>{lm[i]}</lastmod></url>"
                   for i in ids)
    return f'<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{rows}{extra}</urlset>'


class FakeSite:
    def __init__(self, ids=("55777", "56240", "56236"), lastmods=None):
        self.ids, self.lastmods, self.asked, self.broken = list(ids), lastmods, [], {}

    def fetch(self, url, **kw):
        self.asked.append(url)
        if url == SM:
            if "sitemap" in self.broken:
                raise self.broken["sitemap"]
            body = self.broken.get("sitemap_body") or sitemap_xml(self.ids, self.lastmods)
        else:
            jid = re.search(r"/job/(\d+)/", url).group(1)
            if jid in self.broken:
                raise self.broken[jid]
            body = self.broken.get("page_" + jid) or page(jid)
        b = body.encode()
        return Fetched(url, url, 200, "text/html", b, "sha", "2026-10-14T10:00:00+00:00")


def run(site, out, **kw):
    return run_source(SOURCE, out, fetch_fn=site.fetch, robots_fn=lambda u: True, sleep=lambda s: None, **kw)


class RealPageTests(unittest.TestCase):
    """REAL"""

    def test_clerk_ii(self):
        j = ed.parse_job_page(page("55777"))
        self.assertEqual(j["source_job_id"], "55777")
        self.assertEqual(j["title"], "Customer Service Representative - Clerk II")
        self.assertEqual(j["employment_status"], "Temporary Full-time")
        self.assertEqual(j["department"], "Community Services")
        self.assertEqual(j["closing_date"], "2026-10-20")
        self.assertEqual(j["closing_date_text"], "Oct 20, 2026 11:59:00 PM (MDT)")
        self.assertEqual(j["posted_date"], "2026-10-13")
        self.assertEqual(j["salary_text"], "$25.174 - $31.256 (Hourly); $52,563.310 - $65,262.530 (Annually)")
        self.assertIn("Animal Care", j["location"])
        self.assertTrue(j["application_url"].startswith("https://"))
        self.assertIn("What will you do?", j["text"])
        self.assertNotIn("<", j["text"])

    def test_engineer_single_annual_range(self):
        j = ed.parse_job_page(page("56240"))
        self.assertEqual(j["salary_text"], "$94,870.14 - $118,585.27 (Annually)")
        self.assertEqual(j["employment_status"], "Permanent Full-time")
        self.assertEqual(j["closing_date"], "2026-10-30")

    def test_summer_and_winter_ranges_are_both_kept(self):
        j = ed.parse_job_page(page("56236"))
        self.assertIn("$39.160 - $49.221 (Hourly)", j["salary_text"])
        self.assertIn("$41.437 - $52.085 (Hourly)", j["salary_text"])
        self.assertEqual(j["closing_date"], "2026-11-06")

    def test_no_longer_available_text_is_present_on_an_open_job_and_ignored(self):
        html = page("55777")
        self.assertIn("no longer available", html.lower())      # the real page has it...
        self.assertEqual(ed.parse_job_page(html)["closing_date"], "2026-10-20")   # ...yet the job is open

    def test_real_sitemap(self):
        rows = ed.parse_sitemap((FIX / "edmonton_sitemap.xml").read_text(encoding="utf-8"))
        self.assertEqual(len(rows), 36)
        self.assertTrue(all("/job/" in u and jid.isdigit() for u, jid, _ in rows))
        self.assertIn("55777", [r[1] for r in rows])


class SnippetTests(unittest.TestCase):
    """LOGIC (made-up snippets)"""

    def test_expiry_parsing(self):
        self.assertEqual(ed.parse_expiry("Nov 06, 2026 11:59:00 PM (MDT)"), "2026-11-06")
        self.assertEqual(ed.parse_expiry("Dec 1, 2026"), "2026-12-01")
        self.assertIsNone(ed.parse_expiry("Until filled"))
        self.assertIsNone(ed.parse_expiry(None))
        self.assertIsNone(ed.parse_expiry("Feb 31, 2026"))

    def test_page_without_job_data_is_a_parse_error(self):
        for html in ("<html></html>", "<script>phApp.ddo = {\"jobDetail\": {\"data\": {}}}</script>",
                     "<script>phApp.ddo = {broken</script>"):
            with self.assertRaises(ed.ParseError):
                ed.parse_job_page(html)

    def test_braces_inside_strings_do_not_confuse_the_reader(self):
        data = {"jobDetail": {"data": {"job": {"jobId": "7", "title": "A {tricky} \"title\"", "description": "<p>Hi</p>"}}}}
        j = ed.parse_job_page("<script>phApp.ddo = " + json.dumps(data) + "; var x={};</script>")
        self.assertEqual(j["title"], 'A {tricky} "title"')
        self.assertIsNone(j["closing_date"])      # missing stays missing
        self.assertIsNone(j["salary_text"])

    def test_sitemap_not_xml(self):
        with self.assertRaises(ed.ParseError):
            ed.parse_sitemap("<html>nope")

    def test_apply_links_in_sitemap_are_ignored(self):
        xml = sitemap_xml(["55777"], extra="<url><loc>https://recruitment.edmonton.ca/job/1/x/apply</loc></url>"
                                           "<url><loc>https://recruitment.edmonton.ca/jobcart</loc></url>")
        urls = [r[0] for r in ed.parse_sitemap(xml)]
        self.assertTrue(all(not u.endswith("/apply") or "/job/1/" in u for u in urls))


class FetchStepTests(unittest.TestCase):
    """LOGIC (real pages through a fake downloader)"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.out = Path(self.tmp.name)
        self.raw = self.out / "raw" / "edmonton" / "postings.json"

    def test_first_run(self):
        site = FakeSite()
        r = run(site, self.out)
        self.assertEqual(r.status, "ok")
        self.assertEqual(len(site.asked), 4)                         # sitemap + 3 pages, nothing else
        self.assertFalse(any(re.search(r"apply|jobcart|chatbot|search", u) for u in site.asked))
        doc = read_json(self.raw)
        self.assertEqual({p["source_job_id"] for p in doc["postings"]}, set(JOBS))
        p = next(p for p in doc["postings"] if p["source_job_id"] == "55777")
        self.assertTrue(p["listed_now"])
        self.assertEqual(p["structured"]["closing_date"], "2026-10-20")
        self.assertEqual(p["company"], "City of Edmonton")

    def test_second_run_downloads_only_the_sitemap(self):
        run(FakeSite(), self.out)
        site = FakeSite()
        run(site, self.out)
        self.assertEqual(site.asked, [SM])

    def test_changed_lastmod_redownloads_only_that_job(self):
        run(FakeSite(), self.out)
        site = FakeSite(lastmods={"56240": "2026-10-14T12:00:00+00:00"})
        run(site, self.out)
        self.assertEqual([u.split("/")[4] for u in site.asked[1:]], ["56240"])

    def test_job_leaving_the_sitemap_is_marked_not_deleted(self):
        run(FakeSite(), self.out)
        run(FakeSite(ids=["55777", "56240"]), self.out)
        posts = {p["source_job_id"]: p for p in read_json(self.raw)["postings"]}
        self.assertEqual(len(posts), 3)
        self.assertFalse(posts["56236"]["listed_now"])
        self.assertTrue(posts["55777"]["listed_now"])
        self.assertIsNotNone(posts["56236"]["document_text"])

    def test_sitemap_failure_keeps_everything(self):
        run(FakeSite(), self.out)
        before = self.raw.read_bytes()
        site = FakeSite()
        site.broken["sitemap"] = FetchError("HTTP 503", status=503)
        self.assertEqual(run(site, self.out).status, "fetch_failed")
        self.assertEqual(self.raw.read_bytes(), before)

    def test_empty_or_garbled_sitemap_is_not_treated_as_all_closed(self):
        run(FakeSite(), self.out)
        before = self.raw.read_bytes()
        for body, status in ((sitemap_xml([]), "no_postings_found"), ("<html>maintenance", "parse_failed")):
            site = FakeSite()
            site.broken["sitemap_body"] = body
            self.assertEqual(run(site, self.out).status, status)
            self.assertEqual(self.raw.read_bytes(), before)

    def test_one_bad_page_keeps_that_jobs_old_data(self):
        run(FakeSite(), self.out)
        site = FakeSite(lastmods={"56240": "2026-10-14T12:00:00+00:00", "55777": "2026-10-14T12:00:00+00:00"})
        site.broken["56240"] = FetchError("HTTP 500", status=500)
        site.broken["page_55777"] = "<html>layout changed</html>"
        r = run(site, self.out)
        self.assertEqual(r.status, "ok")
        posts = {p["source_job_id"]: p for p in read_json(self.raw)["postings"]}
        for jid in ("56240", "55777"):
            self.assertTrue(posts[jid]["retrieval_error"])
            self.assertTrue(posts[jid]["listed_now"])               # a failed page is never "closed"
            self.assertIsNotNone(posts[jid]["document_text"])
            self.assertEqual(posts[jid]["sitemap_lastmod"], real_lastmods()[jid])   # so it is retried next run
        self.assertIsNone(posts["56236"]["retrieval_error"])

    def test_page_for_a_different_job_is_rejected(self):
        site = FakeSite(ids=["55777"])
        site.broken["page_55777"] = page("56240")
        run(site, self.out)
        p = read_json(self.raw)["postings"][0]
        self.assertIn("not 55777", p["retrieval_error"])
        self.assertIsNone(p["document_text"])


class GoneTests(unittest.TestCase):
    """LOGIC: HTTP 410 (the site says the page was removed on purpose). Modelled on the 55929 /Planner-I case
    you reported, where the saved error was 'HTTP 410'. The page itself was never seen, so this proves only how the
    code reacts to a 410."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.out = Path(self.tmp.name)
        self.raw = self.out / "raw" / "edmonton" / "postings.json"

    def gone_site(self):
        site = FakeSite()
        site.broken["55777"] = FetchError("HTTP 410", status=410)
        return site

    def test_never_read_job_that_is_gone_gets_no_placeholder(self):
        r = run(self.gone_site(), self.out)
        doc = read_json(self.raw)
        self.assertEqual({p["source_job_id"] for p in doc["postings"]}, {"56240", "56236"})
        self.assertIn(next(u for u in doc["gone"] if "55777" in u), doc["gone"])
        self.assertIn("1 removed by the site", r.message)

    def test_gone_job_is_not_asked_for_again_while_unchanged(self):
        run(self.gone_site(), self.out)
        site = FakeSite()
        run(site, self.out)
        self.assertEqual(site.asked, [SM])

    def test_old_placeholder_is_cleaned_up(self):
        # what your repo holds today: a 'Job N' record with a 410 error and no data
        run(FakeSite(ids=["56240"]), self.out)
        doc = read_json(self.raw)
        doc["postings"].append({"canonical_url": "https://recruitment.edmonton.ca/job/55777/" + JOBS["55777"],
                                "source_job_id": "55777", "title": "Job 55777", "section": None, "company": "x",
                                "posting_url": "https://recruitment.edmonton.ca/job/55777/" + JOBS["55777"],
                                "listing_url": "u", "application_url": None, "first_seen": "t", "last_seen": "t",
                                "listed_now": True, "document_text": None, "document_sha256": None,
                                "document_pages": None, "document_fetched_at": None,
                                "retrieval_error": "x: HTTP 410", "sitemap_lastmod": None, "structured": None})
        self.raw.write_text(json.dumps(doc))
        run(self.gone_site(), self.out)
        ids = {p["source_job_id"] for p in read_json(self.raw)["postings"]}
        self.assertNotIn("55777", ids)

    def test_job_read_earlier_then_410_keeps_data_and_is_marked_removed(self):
        run(FakeSite(), self.out)
        site = self.gone_site()
        site.lastmods = {"55777": "2026-10-14T12:00:00+00:00"}
        run(site, self.out)
        p = next(p for p in read_json(self.raw)["postings"] if p["source_job_id"] == "55777")
        self.assertFalse(p["listed_now"])
        self.assertEqual(p["removed_by_site"]["status"], 410)
        self.assertIsNone(p["retrieval_error"])
        self.assertIsNotNone(p["document_text"])
        site2 = FakeSite(lastmods={"55777": "2026-10-14T12:00:00+00:00"})
        run(site2, self.out)                     # unchanged: stays removed, no new download
        p = next(p for p in read_json(self.raw)["postings"] if p["source_job_id"] == "55777")
        self.assertFalse(p["listed_now"])
        self.assertEqual(site2.asked, [SM])

    def test_other_errors_are_not_treated_as_closed(self):
        for status in (404, 500, None):
            with tempfile.TemporaryDirectory() as d:
                site = FakeSite(ids=["55777"])
                site.broken["55777"] = FetchError("boom", status=status)
                run(site, Path(d))
                p = read_json(Path(d) / "raw" / "edmonton" / "postings.json")
                self.assertEqual(len(p["postings"]), 1)
                self.assertTrue(p["postings"][0]["listed_now"])
                self.assertTrue(p["postings"][0]["retrieval_error"])
                self.assertEqual(p["gone"], {})

    def test_unparseable_page_is_saved_for_inspection(self):
        site = FakeSite(ids=["55777"])
        site.broken["page_55777"] = "<html>new layout</html>"
        run(site, self.out)
        self.assertEqual((self.out / "raw" / "edmonton" / "failed" / "55777.html").read_text(), "<html>new layout</html>")


class MissingTextFilterTests(unittest.TestCase):
    """LOGIC: a job whose text could not be read must not be dropped for 'no keyword found'."""

    def cfg(self, text):
        from pipeline.filtering import load_filters
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        f = Path(d.name) / "f.toml"
        f.write_text(text)
        return load_filters(f)

    JOB = {"job_key": "k", "source_id": "s", "title": "Job 1", "company": "c", "description": None,
           "closing_date": None, "listed_now": True, "employment_status": None, "location": None}

    def test_no_text_is_flagged_not_dropped(self):
        from pipeline.filtering import evaluate
        d = evaluate(self.JOB, self.cfg('[keywords]\ninclude=["planner"]\nexclude_anywhere=["intern"]\n'), date(2026, 10, 14))
        self.assertTrue(d["match"], d["reasons"])
        self.assertIn("keywords_unchecked_no_text", d["flags"])
        self.assertIn("exclusions_unchecked_no_text", d["flags"])
        self.assertIn("no_document_text", d["flags"])

    def test_title_match_still_matches_and_real_mismatch_with_text_still_drops(self):
        from pipeline.filtering import evaluate
        cfg = self.cfg('[keywords]\ninclude=["planner"]\n')
        self.assertTrue(evaluate({**self.JOB, "title": "Planner I"}, cfg, date(2026, 10, 14))["match"])
        d = evaluate({**self.JOB, "description": "Some text about cooking"}, cfg, date(2026, 10, 14))
        self.assertFalse(d["match"])

    def test_title_only_scope_is_unchanged(self):
        from pipeline.filtering import evaluate
        d = evaluate(self.JOB, self.cfg('[keywords]\ninclude=["planner"]\ninclude_in=["title"]\n'), date(2026, 10, 14))
        self.assertFalse(d["match"])


class NormalizeAndFilterTests(unittest.TestCase):
    """LOGIC (real pages through the real normalize and filter code)"""

    def test_end_to_end(self):
        from pipeline.filtering import evaluate, load_filters
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            run(FakeSite(), out)
            res = normalize_all(out, [SOURCE])
            self.assertEqual((res.total, res.rejected, res.problems), (3, [], []))
            jobs = {j["source_job_id"]: j for j in read_json(out / "normalized" / "jobs.json")["jobs"]}
            j = jobs["55777"]
            self.assertEqual(j["company"], "City of Edmonton")
            self.assertEqual(j["closing_date"], "2026-10-20")
            self.assertEqual(j["employment_status"], "Temporary Full-time")
            self.assertEqual(j["division"], "Community Services")
            self.assertEqual(j["location_basis"], "structured")
            self.assertIsNone(j["application_email"])               # the only address on the page is a general one
            self.assertEqual(j["extracted_by"]["closing_date"], "structured")
            self.assertEqual(j["gaps"], ["application_email"])
            cfg_path = Path(d) / "f.toml"
            cfg_path.write_text('[keywords]\ninclude=["engineer"]\n[closing]\ntimezone="America/Edmonton"\n')
            cfg = load_filters(cfg_path)
            keep = evaluate(jobs["56240"], cfg, date(2026, 10, 14))
            self.assertTrue(keep["match"], keep["reasons"])
            gone = evaluate(jobs["56240"], cfg, date(2026, 11, 1))
            self.assertTrue(any("closed" in r for r in gone["reasons"]))


if __name__ == "__main__":
    unittest.main()
