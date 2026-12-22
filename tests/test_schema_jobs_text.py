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

    def test_only_the_rows_that_name_canada(self):                # Uline: every job in North America on one page
        row = '<li><a href="/JobDetails?culture=en&jobid=R{0}&jobtitle=Driver"><span class="jobLocation">{1}</span></a></li>'
        page = "<ul>" + row.format(1, "Milton, Ontario, Canada") + row.format(2, "Ontario, California") + "</ul>"
        got = Fetched("https://www.uline.jobs/x", "https://www.uline.jobs/x", 200, "text/html", page.encode(), "s", "2026-12-22T00:00:00+00:00")
        src = {"url": "https://www.uline.jobs/x", "job_path": "/JobDetails", "list_selector": 'li:has(.jobLocation:-soup-contains(", Canada"))'}
        rows, _ = schema_jobs.list_jobs(src, lambda u, **k: got, lambda u: True)
        self.assertEqual(rows, [("https://www.uline.jobs/JobDetails?culture=en&jobid=R1&jobtitle=Driver", None)])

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

    def test_interior_health_writes_dates_and_job_numbers_its_own_way(self):
        job = schema_jobs.parse_job_page('<script type="application/ld+json">{"@type": "JobPosting", "title": "Nurse", "datePosted": '
                                         '"2026-12-1", "identifer": 2491408, "description": "Text"}</script>')
        self.assertEqual((job["posted_date"], job["source_job_id"]), ("2026-12-01", "2491408"))

    def test_page_limit_reads_new_jobs_first_and_the_pattern_picks_addresses(self):
        towns, lastmod, asked = ["calgary-ab", "leeds-gbr", "regina-sk", "halifax-ns", "denver-co"], {}, []
        address = lambda t: f"https://x.jobs/{t}/engineer/job/"
        src = {"id": "x", "company": "X", "url": "https://x.jobs/", "sitemap_url": "https://x.jobs/sitemap.xml", "job_path": "/job/",
               "job_pattern": r"^https://x\.jobs/[^/]*-(ab|sk|ns)/", "max_pages_per_run": 2}

        def fetch(url, **kw):
            if url.endswith(".xml"):
                body = "<urlset>" + "".join(f"<url><loc>{address(t)}</loc><lastmod>{lastmod.get(t, '2026-12-01')}</lastmod></url>"
                                            for t in towns) + "</urlset>"
            else:
                asked.append(url.split("/")[3])
                body = '<script type="application/ld+json">{"@type": "JobPosting", "title": "Engineer", "description": "Text"}</script>'
            return Fetched(url, url, 200, "text/html", body.encode(), "", f"2026-12-22T00:00:{len(asked):02d}+00:00")
        with tempfile.TemporaryDirectory() as tmp:
            read = lambda: schema_jobs.fetch_source(src, tmp, fetch_fn=fetch, robots_fn=lambda u: True, sleep=lambda t: None)
            first = read()
            self.assertEqual((asked, len(first.postings)), (["calgary-ab", "regina-sk"], 2))
            self.assertIn("1 job pages wait for the next run", first.message)
            lastmod.update({"calgary-ab": "2026-12-20", "regina-sk": "2026-12-20"})     # both changed, but Halifax is new
            asked.clear()
            second = read()
            self.assertEqual((asked[:1], len(asked), len(second.postings)), (["calgary-ab"], 2, 3))
            self.assertIn("halifax-ns", asked)
            self.assertTrue(all(q["document_text"] == "Text" and q["listed_now"] for q in second.postings))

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
