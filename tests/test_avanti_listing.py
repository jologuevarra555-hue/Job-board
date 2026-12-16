"""pipeline/sources/avanti_listing.py on the City of Spruce Grove's careers page (saved 2026-12-16)."""
import tempfile
import unittest
from pathlib import Path

from pipeline.fetch import Fetched
from pipeline.sources import avanti_listing
from pipeline.sources.listed_jobs import ParseError

FX = Path(__file__).resolve().parent / "fixtures"
PAGE = "https://www.sprucegrove.org/careers"
SRC = {"id": "sprucegrove", "company": "City of Spruce Grove", "adapter": "avanti_listing", "url": PAGE,
       "official_domain": "sprucegrove.org"}


class Avanti(unittest.TestCase):
    def test_table_rows(self):
        rows = avanti_listing.parse_listing((FX / "sprucegrove_careers.html").read_text(encoding="utf-8"), PAGE)
        self.assertEqual(len(rows), 10)
        r = next(x for x in rows if x["job_id"] == "RR2026086")
        self.assertEqual(r["title"], "Access and Privacy Advisor")
        self.assertEqual(r["closing_date"], "2027-01-15")
        self.assertEqual(r["url"], "https://sprucegrove.myavanti.ca/careers/Job/Details/RR2026086")
        self.assertIn("City Clerk's Office", r["text"])

    def test_page_without_the_table_is_a_parse_error(self):
        with self.assertRaises(ParseError):
            avanti_listing.parse_listing("<html><p>Careers</p></html>", PAGE)

    def test_only_the_city_page_is_requested(self):
        asked = []

        def fetch(url, **kw):
            asked.append(url)
            body = (FX / "sprucegrove_careers.html").read_bytes()
            return Fetched(url, url, 200, "text/html", body, "sha", "2026-12-16T00:00:00+00:00")
        with tempfile.TemporaryDirectory() as tmp:
            r = avanti_listing.fetch_source(SRC, tmp, fetch_fn=fetch, robots_fn=lambda u: True, sleep=lambda s: None)
        self.assertEqual(r.status, "ok", r.message)
        self.assertEqual(asked, [PAGE])                 # Avanti itself is never asked (its robots.txt says no)
        self.assertEqual(len(r.postings), 10)


if __name__ == "__main__":
    unittest.main()
