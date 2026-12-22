"""pipeline/sources/cornerstone.py: University of Saskatchewan's Cornerstone careers site, read in one browser visit
(a fake visit stands in for the browser here)."""
import json
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path

from pipeline import locations
from pipeline.sources import ADAPTERS, cornerstone as cs

SRC = {"id": "usask", "company": "University of Saskatchewan", "adapter": "cornerstone",
       "url": "https://usask.csod.com/ux/ats/careersite/14/home?c=usask", "official_domain": "usask.ca"}


def link(jid, title):
    return f'<a data-tag="displayJobTitle" href="/ux/ats/careersite/14/home/requisition/{jid}?c=usask">{title}</a>'


def job(jid, title):
    return (f'<div data-tag="ReqTitle">{title}</div><div data-tag="displayLocationMessage">Saskatoon, SK, Canada</div>'
            f'<div data-tag="ReqId">req{jid}</div><div data-tag="postingDates">Posted on: 12/21/2026</div>'
            '<div class="p-view-jobdetailsad"><div class="p-htmlviewer"><p>Summary: coordinate co-op.</p>'
            '<p>Closing Date: January 9, 2027</p></div></div>')


class FakeVisit:
    def __init__(self):
        self.asked = []

    def pages(self, url, **kw):
        self.asked.append(("list", url, kw))
        return [link(1, "Co-op Coordinator") + link(2, "Coach"), link(2, "Coach") + link(3, "Lecturer")]

    def html(self, url, **kw):
        self.asked.append(("job", url, kw))
        jid = url.split("/requisition/")[1].split("?")[0]
        return job(jid, {"1": "Co-op Coordinator", "2": "Coach"}.get(jid, "Other")) if jid != "3" else "<html></html>"


class Cornerstone(unittest.TestCase):
    def test_registered(self):
        self.assertIs(ADAPTERS["cornerstone"], cs)
        self.assertEqual(locations.LOCAL["usask"], "Saskatoon SK")

    def test_one_visit(self):
        v = FakeVisit()

        @contextmanager
        def opener():
            yield v
        waits = []
        with tempfile.TemporaryDirectory() as tmp:
            r = cs.fetch_source(SRC, tmp, robots_fn=lambda u: True, sleep=waits.append, visit=opener)
            saved = {p["source_job_id"]: p for p in
                     json.loads((Path(tmp) / "raw" / "usask" / "postings.json").read_text())["postings"]}
        self.assertEqual(r.status, "ok", r.message)
        self.assertEqual(set(saved), {"1", "2", "3"})
        one = saved["1"]
        self.assertEqual(one["posting_url"], "https://usask.csod.com/ux/ats/careersite/14/home/requisition/1?c=usask")
        self.assertIn("coordinate co-op", one["document_text"])
        self.assertEqual(one["structured"]["closing_date"], "2027-01-09")
        self.assertEqual(one["structured"]["posted_date"], "2026-12-21")
        self.assertTrue(saved["3"]["retrieval_error"])                  # empty page: kept, error recorded
        self.assertEqual(v.asked[0][2]["next_button"], cs.NEXT_BUTTON)
        self.assertEqual(len(waits), 3)                                   # a pause before every job page

    def test_robots_refusal_opens_nothing(self):
        v = FakeVisit()

        @contextmanager
        def opener():
            yield v
        with tempfile.TemporaryDirectory() as tmp:
            r = cs.fetch_source(SRC, tmp, robots_fn=lambda u: False, sleep=lambda s: None, visit=opener)
        self.assertEqual(r.status, "blocked_by_robots")
        self.assertEqual(v.asked, [])

    def test_only_the_jobs_in_canada(self):                       # CN also hires in the US
        class Rail(FakeVisit):
            def html(self, url, **kw):
                page = super().html(url, **kw)
                return page.replace("Saskatoon, SK, Canada", "Homewood, IL, United States") if "/2?" in url else page
        v = Rail()

        @contextmanager
        def opener():
            yield v
        with tempfile.TemporaryDirectory() as tmp:
            for _ in range(2):
                v.asked.clear()
                r = cs.fetch_source(dict(SRC, canada_only=True), tmp, robots_fn=lambda u: True, sleep=lambda s: None, visit=opener)
        self.assertEqual([(p["source_job_id"], p["structured"]["location"]) for p in r.postings], [("1", "Saskatoon, SK")])
        self.assertIn("1 could not be read and are not shown yet", r.message)
        self.assertEqual([u.split("/")[-1] for kind, u, _ in v.asked if kind == "job"], ["3?c=usask"])   # not 1, not 2


if __name__ == "__main__":
    unittest.main()
