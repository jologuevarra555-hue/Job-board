"""Gem job boards (Index Exchange, 2026-12-25) and Phenom sites that write Canada as "CAN" (OpenText)."""
import json
import tempfile
import unittest
from pathlib import Path

from pipeline.fetch import Fetched
from pipeline.sources import job_board_api as jb, phenom


def page(url, body):
    return Fetched(url, url, 200, "text/html", body.encode(), "sha", "2026-12-25T00:00:00Z")


def gem_job(n, *places):
    offices = [{"name": p.split(",")[0], "location": {"name": p}} for p in places]
    return {"id": f"am9i{n}", "title": f" Engineer {n} ", "absolute_url": f"https://jobs.gem.com/index-exchange/am9i{n}",
            "content": "<p>" + "Build the exchange. " * 20 + "</p>", "location": {"name": places[0]}, "offices": offices,
            "departments": [{"name": "Services"}], "employment_type": "full_time", "first_published_at": "2026-03-16T16:39:13.066Z"}


class Gem(unittest.TestCase):
    def test_address_and_board(self):
        self.assertEqual(jb.board_from_url("https://jobs.gem.com/index-exchange"), ("gem", "index-exchange"))
        self.assertEqual(jb.api_url("gem", "index-exchange"), "https://api.gem.com/job_board/v0/index-exchange/job_posts/")

    def test_only_jobs_with_an_office_in_canada(self):
        jobs = [gem_job(1, "Toronto, Canada"), gem_job(2, "New York, United States"),
                gem_job(3, "London, United Kingdom", "Kitchener, Canada", "Toronto, Canada")]
        source = {"id": "x", "company": "X", "platform": "gem", "board": "index-exchange", "url": "https://jobs.gem.com/index-exchange",
                  "canada_only": True, "canadian_places_only": True}
        with tempfile.TemporaryDirectory() as out:
            r = jb.fetch_source(source, out, fetch_fn=lambda u, **k: page(u, json.dumps(jobs)), robots_fn=lambda u: True, sleep=lambda s: None)
            saved = json.loads((Path(out) / "raw" / "x" / "postings.json").read_text(encoding="utf-8"))["postings"]
        self.assertEqual(r.status, "ok", r.message)
        self.assertEqual(sorted(p["structured"]["location"] for p in saved), ["Kitchener, Canada; Toronto, Canada", "Toronto, Canada"])
        self.assertEqual({p["structured"]["employment_status"] for p in saved}, {"Full time"})
        self.assertIn("Build the exchange.", saved[0]["document_text"])

    def test_another_answer_is_an_error(self):
        with self.assertRaises(jb.ParseError):
            jb.parse_board("gem", b'{"error": "Application Error"}')


class CountryWord(unittest.TestCase):
    def test_a_site_that_writes_can(self):
        source = {"id": "ot", "company": "OT", "url": "https://careers.ot.com/us/en", "search_url": "https://careers.ot.com/us/en/search-results",
                  "country_word": "CAN", "countries": ["Canada", "CAN"]}
        job = {"jobId": "53693", "title": "Developer", "country": "CAN", "cityStateCountry": "Waterloo, Ontario, CAN"}
        found = {"status": 200, "totalHits": 1, "data": {"jobs": [job]}}
        asked = []

        def get(url, **k):
            asked.append(url)
            return page(url, "<script>phApp.ddo = " + json.dumps({"eagerLoadRefineSearch": found}) + "; phApp.x = 1;</script>")

        rows, complete, _ = phenom.read_search(source, get)
        self.assertEqual(asked, ["https://careers.ot.com/us/en/search-results?qcountry=CAN&size=100&from=0"])
        self.assertEqual([r["location"] for r in rows], ["Waterloo, Ontario, CAN"])
        self.assertTrue(complete)


if __name__ == "__main__":
    unittest.main()
