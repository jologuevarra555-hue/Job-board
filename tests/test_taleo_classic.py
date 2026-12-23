"""pipeline/sources/taleo_classic.py, on a real Hamilton Health Sciences job page (2026-12-22, trimmed)."""
import json
import tempfile
import unittest
from pathlib import Path

from pipeline.fetch import Fetched
from pipeline.sources import taleo_classic as t

JOB = (Path(__file__).parent / "fixtures" / "taleo_classic_job.html").read_text(encoding="utf-8")
SRC = {"id": "hhs", "company": "Hamilton Health Sciences", "url": "https://x.taleo.net/careersection/2/jobsearch.ftl",
       "host": "x.taleo.net", "section": "2"}
ADDRESS = "https://x.taleo.net/careersection/{}/jobdetail.ftl?{}"
SITEMAP = "<urlset>" + "".join(f"<url><loc>{ADDRESS.format(*x)}</loc></url>" for x in (
    ("2", "job=127822&amp;lang=en"), ("2", "lang=en&amp;job=127822"), ("internal", "job=5&amp;lang=en"), ("2", "lang=en"))) + "</urlset>"


class TaleoClassic(unittest.TestCase):
    def test_job_page(self):
        job = t.parse_job_page(JOB, "127822")
        text = job.pop("text")
        self.assertEqual(job, {"title": "Clinical Coding Specialist", "location": "Hamilton, Ontario", "department": "HEALTH RECORDS CORP",
                               "category": "Technician/Technologist", "employment_status": "Full-time",
                               "salary_text": "$34.00 to $34.69 per hour", "posted_date": "2026-12-18", "closing_date": "2026-12-24",
                               "closing_date_text": "Dec 24, 2026, 11:59:00 PM"})
        self.assertIn("coding and abstracting of records", text)
        self.assertNotIn("%3C", text)
        self.assertNotIn("Submission for the position", text)

    def test_short_values_are_decoded_too(self):
        page = JOB.replace("'Clinical Coding Specialist'", "'McMaster Children%27s Hospital, 50% nights'")
        self.assertEqual(t.parse_job_page(page, "127822")["title"], "McMaster Children's Hospital, 50% nights")

    def test_another_job_or_no_job_is_never_accepted(self):
        for page, number in ((JOB, "999"), ("<html>This job is no longer available</html>", "127822")):
            with self.assertRaises(t.ParseError):
                t.parse_job_page(page, number)

    def test_a_changed_layout_is_reported(self):
        with self.assertRaises(t.ParseError):
            t.parse_job_page(JOB.replace("'reqlistitem.title',", "", 1), "127822")

    def test_only_this_sections_jobs_are_listed_once(self):
        self.assertEqual([r["job_id"] for r in t.parse_list(SITEMAP, SRC)], ["127822"])
        with self.assertRaises(t.ParseError):
            t.parse_list("<html>Sign in</html>", SRC)

    def test_places(self):
        self.assertEqual([t.place(x) for x in ("Canada-Alberta-Edmonton", "Ontario-Sault Ste. Marie", "Head Office", "")],
                         ["Edmonton, Alberta", "Sault Ste. Marie, Ontario", "Head Office", None])

    def test_canada_only(self):          # Bell Textron
        self.assertEqual([t.place(x) for x in ("CA-Quebec-Mirabel", "CA-ON-Toronto City Centre", "CA-TBD-TBD")],
                         ["Mirabel, Quebec", "Toronto City Centre, ON", None])
        places = ("CA-Quebec-Mirabel", "Canada", "Ontario-Hamilton", "", "US-Texas-Fort Worth", "Philippines")
        self.assertEqual([t.in_canada(x) for x in places], [True] * 4 + [False] * 2)
        for where, shown in (("CA-Quebec-Mirabel", "Mirabel, Quebec"), ("US-Texas-Fort Worth", None)):
            page = JOB.replace("'Ontario-Hamilton'", f"'{where}'")
            self.assertNotEqual(page, JOB)
            get = lambda url, **kw: Fetched(url, url, 200, "text/html", (SITEMAP if "sitemap" in url else page).encode(), "x",      # noqa: E731
                                            "2026-12-22T00:00:00+00:00")
            with tempfile.TemporaryDirectory() as tmp:
                t.fetch_source(dict(SRC, canada_only=True), tmp, fetch_fn=get, robots_fn=lambda u: True, sleep=lambda s: None)
                saved = Path(tmp) / "raw" / "hhs" / "postings.json"
                jobs = json.loads(saved.read_text())["postings"] if saved.exists() else []
                self.assertEqual([j["structured"]["location"] for j in jobs], [shown] if shown else [])

    def test_fetch(self):
        def fetch(url, **kw):
            body = SITEMAP if "sitemap.jss" in url else JOB
            return Fetched(url, url, 200, "text/html", body.encode(), "abc", "2026-12-22T00:00:00+00:00")
        with tempfile.TemporaryDirectory() as tmp:
            got = t.fetch_source(SRC, tmp, fetch_fn=fetch, robots_fn=lambda u: True, sleep=lambda s: None)
            self.assertEqual((got.status, len(got.postings), got.postings[0]["title"]), ("ok", 1, "Clinical Coding Specialist"))
            again = t.fetch_source(SRC, tmp, fetch_fn=fetch, robots_fn=lambda u: True, sleep=lambda s: None)     # the page is not read again
            self.assertEqual(again.postings[0]["title"], "Clinical Coding Specialist")       # Bayshore: it became "Job 26000583"
            saved = Path(tmp, "raw", SRC["id"], "postings.json")
            saved.write_text(saved.read_text(encoding="utf-8").replace("Clinical Coding Specialist", "Job 127822"), encoding="utf-8")
            mended = t.fetch_source(SRC, tmp, fetch_fn=fetch, robots_fn=lambda u: True, sleep=lambda s: None)
            self.assertEqual(mended.postings[0]["title"], "Clinical Coding Specialist")      # titles lost before are read again at once
            refused = t.fetch_source(SRC, tmp, fetch_fn=fetch, robots_fn=lambda u: False, sleep=lambda s: None)
            self.assertEqual(refused.status, "blocked_by_robots")


if __name__ == "__main__":
    unittest.main()
