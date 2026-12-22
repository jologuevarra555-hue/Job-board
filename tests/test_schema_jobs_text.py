"""pipeline/sources/schema_jobs.py: "text_selector" and "crawl_delay", on a real City of Lethbridge page (2026-12-21, trimmed)."""
import tempfile
import unittest
from pathlib import Path

from pipeline.fetch import Fetched
from pipeline.normalize import build_job
from pipeline.sources import schema_jobs

JOB = (Path(__file__).parent / "fixtures" / "schema_jobs_lethbridge_job.html").read_text(encoding="utf-8")
SITE = "https://careers.lethbridge.ca/en"
SITEMAP = "<urlset>" + "".join(f"<url><loc>{SITE}/annonce/{n}-job</loc></url>" for n in (1, 2)) + "</urlset>"
SRC = {"id": "lethbridge", "company": "City of Lethbridge", "url": SITE + "/annonces", "sitemap_url": SITE + "/sitemap.xml",
       "job_path": "/annonce/", "text_selector": ".blockList .html-block", "crawl_delay": 10}


class SchemaJobsText(unittest.TestCase):
    def test_the_whole_posting_is_read_from_the_page(self):
        short = schema_jobs.parse_job_page(JOB)
        full = schema_jobs.parse_job_page(JOB, SRC["text_selector"])
        self.assertNotIn("Politically astute", short["text"])       # the page's job data has only the overview
        self.assertIn("Politically astute", full["text"])
        self.assertEqual((full["title"], full["location"]), ("Manager, External Relations", "Lethbridge, Alberta"))
        self.assertIsNone(full["salary_text"])                      # the data names a currency but no amount

    def test_a_selector_that_finds_nothing_keeps_the_job_data(self):
        self.assertEqual(schema_jobs.parse_job_page(JOB, ".gone")["text"], schema_jobs.parse_job_page(JOB)["text"])

    def test_a_blank_employment_type_is_not_given(self):
        blank = JOB.replace('"employmentType":', '"employmentType": [""], "was":').replace('"employmentType" :', '"employmentType": [""], "was":')
        self.assertNotEqual(blank, JOB)
        self.assertIsNone(schema_jobs.parse_job_page(blank)["employment_status"])

    def test_saved_blank_fields_do_not_reject_the_job(self):      # Red Deer Polytechnic, 2026-12-21: 19 jobs rejected
        job = build_job({"canonical_url": "https://example.ca/1", "posting_url": "https://example.ca/1", "title": "Librarian",
                         "company": "X", "listing_url": "https://example.ca/", "document_text": "Text of the job.",
                         "first_seen": "2026-12-21T23:00:00+00:00", "last_seen": "2026-12-21T23:00:00+00:00", "listed_now": True,
                         "structured": {"employment_status": "", "location": "Red Deer"}},
                        {"id": "x", "company": "X", "url": "https://example.ca/"}, {})
        self.assertIsNone(job["employment_status"])

    def test_crawl_delay_is_kept(self):
        waits = []

        def fetch(url, **kw):
            body = SITEMAP if url.endswith("sitemap.xml") else JOB
            return Fetched(url=url, final_url=url, status=200, body=body.encode(), content_type="text/html",
                           fetched_at="2026-12-21T22:00:00+00:00", sha256="x")
        with tempfile.TemporaryDirectory() as tmp:
            r = schema_jobs.fetch_source(SRC, tmp, fetch_fn=fetch, robots_fn=lambda u: True, sleep=waits.append)
        self.assertEqual((r.status, waits), ("ok", [10.0, 10.0]))


if __name__ == "__main__":
    unittest.main()
