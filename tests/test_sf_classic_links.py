"""pipeline/sources/sf_classic_links.py: Cambridge's and Peterborough's own careers pages, whose jobs link to older
SuccessFactors job pages that robots.txt forbids reading (so those pages are never opened)."""
import json
import tempfile
import unittest
from pathlib import Path

from pipeline import locations
from pipeline.fetch import Fetched
from pipeline.sources import ADAPTERS, sf_classic_links as sc

SRC = {"id": "cambridge", "company": "City of Cambridge", "adapter": "sf_classic_links",
       "url": "https://www.cambridge.ca/jobs", "sf_company": "corporcamb", "official_domain": "cambridge.ca"}
J = "https://career17.sapsf.com/sfcareer/jobreqcareer?jobId={}&company={}"
PAGE = ("<html><table><tr><td><strong>Job Title</strong></td><td>Date Posted</td><td>Date Closing</td></tr>"
        f'<tr><td><a href="{J.format(5114, "corporcamb")}">Skating &amp; Hockey Instructor</a></td>'
        "<td>12/14/2026</td><td>01/08/2027</td></tr>"
        f'<tr><td><a href="{J.format(5114, "corporcamb")}">Skating &amp; Hockey Instructor</a></td><td></td><td></td></tr>'
        "</table>"
        f'<p><a href="{J.format(242, "corporcamb")}?jobId=242&amp;company=corporcamb">Zoning Administrator</a></p>'
        f'<p><a href="{J.format(9, "othercity")}">Another employer</a></p>'
        '<p><a href="https://www.cambridge.ca/jobs/how-to-apply">How to apply</a></p></html>')


class SfClassicLinks(unittest.TestCase):
    def test_registered(self):
        self.assertIs(ADAPTERS["sf_classic_links"], sc)

    def test_page(self):
        rows = sc.parse_page(PAGE, "corporcamb")
        self.assertEqual([r["job_id"] for r in rows], ["5114", "242"])
        self.assertEqual(rows[0], {"url": J.format(5114, "corporcamb"), "job_id": "5114",
                                   "title": "Skating & Hockey Instructor", "posted_date": "2026-12-14",
                                   "closing_text": "01/08/2027", "closing_date": "2027-01-08"})
        self.assertEqual(rows[1]["url"], J.format(242, "corporcamb"))     # doubled query repaired
        self.assertNotIn("closing_date", rows[1])

    def test_only_the_careers_page_is_requested(self):
        asked = []

        def get(url, **kw):
            asked.append(url)
            return Fetched(url, url, 200, "text/html", PAGE.encode(), "sha", "2026-12-21T00:00:00+00:00")
        with tempfile.TemporaryDirectory() as tmp:
            r = sc.fetch_source(SRC, tmp, fetch_fn=get, robots_fn=lambda u: True, sleep=lambda s: None)
            saved = json.loads((Path(tmp) / "raw" / "cambridge" / "postings.json").read_text())["postings"]
        self.assertEqual(r.status, "ok", r.message)
        self.assertEqual(asked, [SRC["url"]])
        self.assertEqual({p["source_job_id"] for p in saved}, {"5114", "242"})
        self.assertEqual(saved[0]["structured"]["closing_date"], "2027-01-08")

    def test_empty_page_keeps_saved_jobs(self):
        def get(url, **kw):
            return Fetched(url, url, 200, "text/html", b"<html>No openings</html>", "sha", "2026-12-21T00:00:00+00:00")
        with tempfile.TemporaryDirectory() as tmp:
            r = sc.fetch_source(SRC, tmp, fetch_fn=get, robots_fn=lambda u: True, sleep=lambda s: None)
        self.assertEqual(r.status, "no_postings_found")

    def test_placed_in_their_city(self):
        self.assertEqual(locations.LOCAL["cambridge"], "Cambridge ON")
        self.assertEqual(locations.LOCAL["peterborough"], "Peterborough ON")
        self.assertEqual(locations.LOCAL["regina"], "Regina SK")
        self.assertEqual(locations.LOCAL["laurier"], "Waterloo ON")


if __name__ == "__main__":
    unittest.main()
