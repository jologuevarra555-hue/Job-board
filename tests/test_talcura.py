"""pipeline/sources/talcura.py, on real Sunnybrook pages (2026-12-22, trimmed)."""
import tempfile
import unittest
from pathlib import Path

from pipeline.fetch import Fetched, FetchError
from pipeline.sources import talcura as t

FIX = Path(__file__).parent / "fixtures"
LIST, JOB = ((FIX / f"talcura_{n}.html").read_text(encoding="utf-8") for n in ("list", "job"))
SRC = {"id": "sunnybrook", "company": "Sunnybrook", "url": "https://sunnybrook.talcura.com/cands/jobs.aspx?view=1&reset=1&lang=en",
       "page_url": "https://sunnybrook.ca/join-our-team/current-opportunities/"}
PAGE = "https://sunnybrook.talcura.com/Cands/Job.aspx?JobId="


class Talcura(unittest.TestCase):
    def test_list(self):
        rows, total = t.parse_listing(LIST, SRC["url"])
        self.assertEqual((total, [r["job_id"] for r in rows]), (455, ["15651", "16410"]))
        self.assertEqual(rows[1], {"url": PAGE + "16410", "job_id": "16410", "employment_status": "Casual", "posted_date": "2026-12-21",
                                   "title": "Registered Practical Nurse - St. John's Rehab: A2 Trauma, Burns and Complex Care "
                                            "Rehab Program - Casual"})
        self.assertNotIn("Featured", rows[0]["title"])
        with self.assertRaises(t.ParseError):
            t.parse_listing("<html>Sign in</html>", SRC["url"])

    def test_job_page(self):
        job = t.parse_job_page(JOB)
        text = job.pop("text")
        self.assertEqual(job, {"title": "Respiratory Therapist - Adult Respiratory Therapy - Tory Trauma Program - Regular Full-Time",
                               "location": "Toronto, ON", "department": "Adult Respiratory Therapy", "posted_date": "2026-07-27",
                               "employment_status": "Regular full-time", "salary_text": "$45.87 to $58.98 per hour"})
        self.assertIn("Union Status: ONA Respiratory Therapists", text)
        self.assertIn("interprofessional model of care", text)
        with self.assertRaises(t.ParseError):
            t.parse_job_page("<html>This job is closed</html>")

    def test_pay_is_only_rewritten_when_clear(self):
        self.assertEqual([t._pay(x) for x in ("$41.150 - $58.980/hr", "As per collective agreement", "$1, $2 and $3/hr", None)],
                         ["$41.15 to $58.98 per hour", "As per collective agreement", "$1, $2 and $3/hr", None])

    def run_it(self, render):
        def fetch(url, **kw):
            return Fetched(url, url, 200, "text/html", (JOB if "Job.aspx" in url else LIST).encode(), "abc", "2026-12-22T00:00:00+00:00")
        with tempfile.TemporaryDirectory() as tmp:
            return t.fetch_source(SRC, tmp, fetch_fn=fetch, robots_fn=lambda u: True, sleep=lambda s: None, render=render)

    def test_the_browser_adds_the_other_pages(self):
        second = LIST.replace("JobId=15651", "JobId=20001").replace("JobId=16410", "JobId=20002")
        asked = {}
        got = self.run_it(lambda url, **kw: asked.update(kw, url=url) or [LIST, second])
        self.assertEqual((got.status, len(got.postings), asked["url"]), ("ok", 4, SRC["page_url"]))
        self.assertTrue(asked["frame"].search("https://sunnybrook.talcura.com/cands/jobs.aspx?view=1"))
        self.assertIn("4 of 455 listed jobs were found", got.message)

    def test_a_strange_page_keeps_what_was_read_and_is_named(self):
        second = LIST.replace("JobId=15651", "JobId=20001").replace("JobId=16410", "JobId=20002")
        got = self.run_it(lambda url, **kw: [LIST, second, "<html><p>Please wait</p></html>"])
        self.assertEqual((got.status, len(got.postings)), ("ok", 4))
        self.assertIn("Page 3 in the browser was not a job list, but: 'Please wait'", got.message)

    def test_without_the_browser_the_first_page_is_kept(self):
        def broken(url, **kw):
            raise FetchError("no browser here")
        got = self.run_it(broken)
        self.assertEqual((got.status, len(got.postings)), ("ok", 2))
        self.assertIn("could not read the rest of the list", got.message)


if __name__ == "__main__":
    unittest.main()
