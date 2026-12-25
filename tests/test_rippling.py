"""Rippling job boards (pipeline/sources/rippling.py). The pages are shortened copies of nesto's of 2026-12-25."""
import json
import tempfile
import unittest
from pathlib import Path

from pipeline.fetch import FetchError, Fetched
from pipeline.sources import rippling

BOARD = "https://ats.rippling.com/nesto/jobs"
SRC = {"id": "nesto", "company": "nesto", "adapter": "rippling", "url": BOARD, "official_domain": "nesto.ca",
       "found_on": "https://www.nesto.ca/careers/"}
MONTREAL = {"name": "Montreal, Hybrid", "country": "Canada", "countryCode": "CA", "state": "Quebec", "stateCode": "QC", "city": "Montreal"}
REMOTE = {"name": "Remote (Canada)", "country": "Canada", "countryCode": "CA", "state": None, "stateCode": None, "city": None}
AUSTIN = {"name": "Austin, TX", "country": "United States", "countryCode": "US", "state": "Texas", "stateCode": "TX", "city": "Austin"}


def page(data):
    return f'<html><script id="__NEXT_DATA__" type="application/json">{json.dumps({"props": {"pageProps": data}})}</script></html>'


def listing(jobs, pages=1):
    items = [{"id": f"{n:036d}", "name": f"{title} ", "url": f"{BOARD}/{n:036d}", "locations": places} for n, title, places in jobs]
    return page({"dehydratedState": {"queries": [
        {"queryKey": ["board", "nesto"], "state": {"data": {"title": "nesto"}}},
        {"queryKey": ["board", "nesto", "job-posts", True, {"page": 0}, "en-US"], "state": {"data": {"items": items, "totalPages": pages}}}]}})


JOB = page({"apiData": {"jobPost": {
    "name": "Senior Product Manager", "createdOn": "2026-11-25T07:49:39.475000-08:00", "department": {"name": "Product"},
    "employmentType": {"label": "SALARIED_FT", "id": "Salaried, full-time"},
    "description": {"company": "<p>nesto offers mortgages to people in Canada.</p>", "role": "<p>" + "You lead the product team. " * 20 + "</p>"}}}})


def run(pages):
    asked = []

    def fetch(url, expect=None):
        asked.append(url)
        got = pages.get(url, JOB)
        if isinstance(got, int):
            raise FetchError(f"{url}: HTTP {got}", status=got)
        return Fetched(url, url, 200, "text/html", got.encode(), "sha", "2026-12-25T00:00:00Z")

    with tempfile.TemporaryDirectory() as out:
        r = rippling.fetch_source(SRC, out, fetch_fn=fetch, robots_fn=lambda u: True, sleep=lambda s: None)
        file = Path(out) / "raw" / "nesto" / "postings.json"
        return r, json.loads(file.read_text(encoding="utf-8"))["postings"] if file.exists() else [], asked


class Rippling(unittest.TestCase):
    def test_all_pages_are_read_and_jobs_abroad_are_not_opened(self):
        r, saved, asked = run({BOARD: listing([(1, "Senior Product Manager", [MONTREAL, REMOTE]), (2, "Clerk", [AUSTIN])], pages=2),
                               BOARD + "?page=1": listing([(3, "Underwriter", [AUSTIN, REMOTE])], pages=2)})
        self.assertEqual(r.status, "ok", r.message)
        self.assertEqual(asked, [BOARD, BOARD + "?page=1", f"{BOARD}/{1:036d}", f"{BOARD}/{3:036d}"])
        self.assertEqual([p["structured"]["location"] for p in saved], ["Montreal, QC; Remote (Canada)", "Remote (Canada)"])
        self.assertIn("mortgages", saved[0]["document_text"])
        self.assertIn("lead the product team", saved[0]["document_text"])
        self.assertEqual(saved[0]["structured"]["posted_date"], "2026-11-25")

    def test_a_list_that_cannot_be_read_in_full_changes_nothing(self):
        first = listing([(1, "Clerk", [MONTREAL])], pages=2)
        self.assertEqual(run({BOARD: first, BOARD + "?page=1": 403})[0].status, "fetch_failed")
        self.assertEqual(run({BOARD: first, BOARD + "?page=1": listing([], pages=2)})[0].status, "parse_failed")
        self.assertEqual(run({BOARD: "<title>Just a moment...</title>"})[0].status, "parse_failed")
        self.assertEqual(run({BOARD: listing([(1, "Clerk", [AUSTIN])])})[0].status, "no_postings_found")


if __name__ == "__main__":
    unittest.main()
