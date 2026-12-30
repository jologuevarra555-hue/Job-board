"""pipeline/sources/hiring_platform.py, on real City of Barrie pages (2026-12-22, trimmed), and ATB's automatic deadline
(schema_jobs "automatic_deadline_days")."""
import json
import tempfile
import unittest
from pathlib import Path

from pipeline.fetch import Fetched
from pipeline.sources import hiring_platform as hp, schema_jobs

FIX = Path(__file__).parent / "fixtures"
page = lambda name: (FIX / f"hiring_platform_barrie_{name}.html").read_text(encoding="utf-8")
SITE = "https://barrie.hiringplatform.ca"
SRC = {"id": "barrie", "company": "City of Barrie", "url": SITE + "/list/external"}
NOINDEX = "<head><meta name='robots' content='noindex,nofollow,nosnippet,noarchive' />"


class HiringPlatform(unittest.TestCase):
    def test_list(self):
        rows = hp.parse_listing(page("list"), SITE + "/list/Careers")
        self.assertEqual([(r["title"], r["employment_status"]) for r in rows],
                         [("Wastewater Operations Co-op Student", "Co-op Student - 2 vacancies"),
                          ("Parks Programming Summer Student", "Summer Student - 2 Vacancies"),
                          ("Supervisor, Recreation Programs (Active Living)", "City of Barrie")])
        self.assertEqual(rows[0]["url"], SITE + "/processes/308216a8-0620-4a15-99cf-96d0201333de?locale=en")

    def test_job(self):
        job = hp.parse_job_page(page("job"), SITE + "/processes/1")
        self.assertEqual((job["title"], job["source_job_id"], job["location"]),
                         ("Wastewater Operations Co-op Student", "COOP-26-31", "Barrie, Ontario"))
        self.assertEqual((job["employment_status"], job["salary_text"]),
                         ("Co-op, Temporary Full-time, Up to 8 Months, Union", "$21.09 to $28.73 per hour"))
        self.assertEqual((job["closing_date"], job["closing_date_text"]),
                         ("2026-12-22", "Tuesday, December 22, 2026 at 11:59 pm"))
        self.assertTrue(job["text"].startswith("Posting Number"))
        self.assertTrue(job["text"].endswith("making our community great."))      # not the "Apply Now" button after it

    def test_changed_pages_are_reported(self):
        for parse in (hp.parse_listing, hp.parse_job_page):
            with self.assertRaises(hp.ParseError):
                parse("<html><body><h1>Careers</h1></body></html>", SITE)
        with self.assertRaises(hp.ParseError):         # a second page of jobs must not look like closed jobs
            hp.parse_listing(page("list").replace('class="paginate">', 'class="paginate"><a href="?page=2">2</a>'), SITE)

    def run_with(self, listing, job, **more):
        def fetch(url, **kw):
            body = listing if "/list/" in url else job
            return Fetched(url, url, 200, "text/html", body.encode(), "sha", "2026-12-22T04:00:00+00:00")
        with tempfile.TemporaryDirectory() as tmp:
            r = hp.fetch_source({**SRC, **more}, tmp, fetch_fn=fetch, robots_fn=lambda u: True, sleep=lambda s: None)
            return r, list(Path(tmp).rglob("*.html"))

    def test_the_kind_of_job_and_the_closing_date_on_one_line(self):
        for line in ("Regular Full-Time (CUPE) - Closing January 3, 2027", "Regular Full-Time (CUPE) (Closing January 3, 2027)"):
            row = hp.parse_listing(page("list").replace("Co-op Student - 2 vacancies", line), SITE + "/list/Careers")[0]
            self.assertEqual((row["employment_status"], row["closing_date"]), ("Regular Full-Time (CUPE)", "2027-01-03"))

    def test_a_noindex_tag_is_followed(self):
        r, _ = self.run_with(page("list"), page("job"))
        self.assertEqual((r.status, len(r.postings), sum(bool(p["document_text"]) for p in r.postings)), ("ok", 3, 3))
        r, saved = self.run_with(page("list").replace("<head>", NOINDEX), page("job"))
        self.assertEqual((r.status, saved), ("blocked_by_robots", []))
        r, _ = self.run_with(page("list"), page("job").replace("<head>", NOINDEX))
        self.assertFalse(any(p["document_text"] for p in r.postings))
        self.assertTrue(all("noindex" in p["retrieval_error"] for p in r.postings))
        r, _ = self.run_with(page("list").replace("<head>", NOINDEX), page("job").replace("<head>", NOINDEX), read_anyway="2026-12-24")
        self.assertEqual((r.status, sum(bool(p["document_text"]) for p in r.postings)), ("ok", 3))       # the owner's rule: Maple Ridge


class AutomaticDeadline(unittest.TestCase):
    def job(self, until, **kw):
        data = {"@type": "JobPosting", "title": "Client Service Representative", "description": "<p>Text</p>",
                "datePosted": "2026-12-21T19:06:18", "validThrough": until, "jobLocation": {"@type": "Place", "address": {
                    "@type": "PostalAddress", "addressLocality": "Crossfield", "addressRegion": "AB,CA"}}}
        return schema_jobs.parse_job_page(f'<script type="application/ld+json">{json.dumps(data)}</script>', **kw)

    def test_only_the_systems_own_date_is_left_out(self):
        automatic, chosen = "2027-06-19T19:06:18", "2027-01-15T23:59:59"
        self.assertIsNone(self.job(automatic, automatic_deadline_days=180)["closing_date"])
        self.assertIsNone(self.job(automatic, automatic_deadline_days=180)["closing_date_text"])
        self.assertEqual(self.job(chosen, automatic_deadline_days=180)["closing_date"], "2027-01-15")
        self.assertIsNone(self.job(chosen, automatic_deadline_days="always")["closing_date"])          # Enterprise: made anew at every visit
        self.assertEqual(self.job(automatic)["closing_date"], "2027-06-19")      # only where sources.json says so
        self.assertEqual(self.job(None, automatic_deadline_days=180)["closing_date"], None)

    def test_a_type_given_to_every_job_is_left_out(self):
        url = "https://careers.example.ca/job/1"
        data = {"@type": "JobPosting", "title": "Client Service Representative (Part-Time)", "description": "Text",
                "employmentType": "FULL_TIME"}
        page = f'<script type="application/ld+json">{json.dumps(data)}</script>'
        sitemap = f"<urlset><url><loc>{url}</loc><lastmod>2026-12-21</lastmod></url></urlset>"
        fetch = lambda u, **kw: Fetched(u, u, 200, "", (page if u == url else sitemap).encode(), "sha", "2026-12-22T04:00:00+00:00")
        src = {"id": "atb", "company": "ATB Financial", "url": "https://careers.example.ca/", "job_path": "/job/",
               "sitemap_url": "https://careers.example.ca/sitemap.xml"}
        with tempfile.TemporaryDirectory() as tmp:
            read = lambda s: schema_jobs.fetch_source(s, tmp, fetch_fn=fetch, robots_fn=lambda u: True, sleep=lambda t: None)
            self.assertEqual(read(src).postings[0]["structured"]["employment_status"], "Full Time")
            again = read(dict(src, employment_type_unreliable=True))          # saved before, not read again
            self.assertIn("0 pages downloaded", again.message)
            self.assertIsNone(again.postings[0]["structured"]["employment_status"])

    def test_the_country_is_not_part_of_the_province(self):
        self.assertEqual(self.job(None)["location"], "Crossfield, AB")


if __name__ == "__main__":
    unittest.main()
