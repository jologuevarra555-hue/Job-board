"""Maple Leaf Foods: the jobs its own website carries as data in its pages (samples of 2026-12-22, shortened)."""
import tempfile
import unittest
from pathlib import Path

from pipeline.fetch import Fetched
from pipeline.sources import maple_leaf as m

FIX = Path(__file__).parent / "fixtures"
LIST = (FIX / "maple_leaf_list.html").read_text(encoding="utf-8")
JOB = (FIX / "maple_leaf_job.html").read_text(encoding="utf-8")
SRC = {"id": "mapleleaf", "company": "Maple Leaf Foods", "url": "https://www.mapleleaffoods.com/careers/job-search/"}


class MapleLeaf(unittest.TestCase):
    def test_the_list_keeps_jobs_in_canada(self):
        rows = {r["job_id"]: r for r in m.parse_listing(LIST, SRC["url"])}
        self.assertEqual(len(rows), 3)                                     # the fourth is in Seattle
        self.assertEqual(rows["7000000000022389"], {
            "url": SRC["url"] + "job-details/7000000000022389-junior-mechanical-designer/", "job_id": "7000000000022389",
            "title": "Junior Mechanical Designer", "location": "Burlington, ON", "posted_date": "2026-12-21"})
        self.assertEqual(rows["7000000000006982"]["title"], "Préventionniste Santé-Sécurité")
        self.assertEqual(rows["7000000000007153"]["location"], "Remote, BC")

    def test_a_job_page(self):
        got = m.parse_job_page(JOB)
        self.assertEqual((got["title"], got["location"], got["posted_date"]),
                         ("Junior Mechanical Designer", "Burlington, ON", "2026-12-21"))
        self.assertEqual(got["salary_text"], "$59,000 – $87,000 CAD base pay annually")
        self.assertTrue(got["application_url"].startswith("https://jobs.smartrecruiters.com/MapleLeafFoodsInc/"))
        self.assertIn("Working under the guidance of senior designers", got["text"])
        self.assertNotIn("<p>", got["text"])

    def test_a_changed_page_is_reported_and_nothing_is_closed(self):
        for page in ("<html><body><h1>Careers</h1></body></html>", LIST.replace("data-jobs=\"[", "data-jobs=\"", 1)):
            with self.assertRaises(m.ParseError):
                m.parse_listing(page, SRC["url"])
        with self.assertRaises(m.ParseError):
            m.parse_job_page("<html><body>This job is closed</body></html>")

    def test_a_whole_run(self):
        def fetch(url, **kw):
            body = (LIST if url == SRC["url"] else JOB).encode()
            return Fetched(url, url, 200, "text/html", body, "sha", "2026-12-22T12:00:00+00:00")
        with tempfile.TemporaryDirectory() as tmp:
            got = m.fetch_source(SRC, tmp, fetch_fn=fetch, robots_fn=lambda u: True, sleep=lambda s: None)
            self.assertEqual((got.status, len(got.postings)), ("ok", 3))
            refused = m.fetch_source(SRC, tmp, fetch_fn=fetch, robots_fn=lambda u: False, sleep=lambda s: None)
            self.assertEqual(refused.status, "blocked_by_robots")

    def test_a_list_page_without_its_list_is_asked_for_once_more(self):
        for bad, status in ((1, "ok"), (2, "parse_failed")):
            lists, waited = [], []

            def fetch(url, **kw):
                body = JOB
                if url == SRC["url"]:
                    lists.append(url)
                    body = "<html><title>Jobs</title></html>" if len(lists) <= bad else LIST
                return Fetched(url, url, 200, "text/html", body.encode(), "sha", "2026-12-22T12:00:00+00:00")
            with tempfile.TemporaryDirectory() as tmp:
                got = m.fetch_source(SRC, tmp, fetch_fn=fetch, robots_fn=lambda u: True, sleep=waited.append)
            self.assertEqual((got.status, len(lists)), (status, 2))
            self.assertIn(m.PAUSE, waited)


if __name__ == "__main__":
    unittest.main()
