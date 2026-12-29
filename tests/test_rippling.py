"""Rippling job boards (pipeline/sources/rippling.py). The answers are shortened copies of nesto's and D-Wave's of 2026-12-25."""
import json
import tempfile
import unittest
from pathlib import Path

from pipeline.fetch import FetchError, Fetched
from pipeline.sources import rippling

BOARD = "https://ats.rippling.com/nesto/jobs"
LIST = "https://api.rippling.com/platform/api/ats/v1/board/nesto/jobs"
SRC = {"id": "nesto", "company": "nesto", "adapter": "rippling", "url": BOARD, "official_domain": "nesto.ca",
       "found_on": "https://www.nesto.ca/careers/"}


def row(n, title, place):
    key = f"{n:08d}-5ba1-435e-9a35-c6bd82cf221f"
    return {"uuid": key, "name": f"{title} ", "department": {"id": "Product", "label": "Product"}, "url": f"{BOARD}/{key}",
            "workLocation": {"label": place, "id": place}}


JOB = {"uuid": "1", "name": "Senior Product Manager", "createdOn": "2026-11-25T07:49:39.475000-08:00", "department": {"name": "Product"},
       "workLocations": ["Canada"], "employmentType": {"label": "SALARIED_FT", "id": "Salaried, full-time"},
       "description": {"company": "<p>nesto offers mortgages to people in Canada.</p>", "role": "<p>" + "You lead the product team. " * 20 + "</p>"},
       "activeJobApplication": {"additionalQuestions": [{"form": {"questions": [{"title": "Are you bilingual?"}]}}]}}


def run(listing, job=JOB):
    asked = []

    def fetch(url, expect=None):
        asked.append(url)
        got = listing if url == LIST else job
        if isinstance(got, int):
            raise FetchError(f"{url}: HTTP {got}", status=got)
        body = got if isinstance(got, str) else json.dumps(got)
        return Fetched(url, url, 200, "application/json", body.encode(), "sha", "2026-12-25T00:00:00Z")

    with tempfile.TemporaryDirectory() as out:
        r = rippling.fetch_source(SRC, out, fetch_fn=fetch, robots_fn=lambda u: True, sleep=lambda s: None)
        file = Path(out) / "raw" / "nesto" / "postings.json"
        return r, json.loads(file.read_text(encoding="utf-8"))["postings"] if file.exists() else [], asked


class Rippling(unittest.TestCase):
    def test_a_job_stands_once_with_its_places_in_canada_and_jobs_abroad_are_not_opened(self):
        rows = [row(1, "Senior Product Manager", "Montreal, Hybrid"), row(1, "Senior Product Manager", "Remote (Canada)"),
                row(1, "Senior Product Manager", "Hybrid (New Haven, Connecticut, US)"), row(2, "Clerk", "Boca Raton, FL"),
                row(3, "Physicist", "Hybrid (Burnaby, British Columbia, CA)"), row(4, "Analyst", "United Kingdom")]
        r, saved, asked = run(rows)
        self.assertEqual(r.status, "ok", r.message)
        self.assertEqual(asked, [LIST, f"{LIST}/{rows[0]['uuid']}", f"{LIST}/{rows[4]['uuid']}"])
        self.assertEqual([p["structured"]["location"] for p in saved], ["Montreal, Hybrid; Remote (Canada)", "Hybrid (Burnaby, British Columbia, CA)"])
        self.assertEqual(saved[0]["canonical_url"], rows[0]["url"])
        self.assertIn("mortgages", saved[0]["document_text"])
        self.assertIn("lead the product team", saved[0]["document_text"])
        self.assertNotIn("bilingual", saved[0]["document_text"])
        self.assertEqual(saved[0]["structured"]["posted_date"], "2026-11-25")

    def test_an_answer_that_is_not_the_list_changes_nothing(self):
        self.assertEqual(run(403)[0].status, "fetch_failed")
        self.assertEqual(run("<title>Just a moment...</title>")[0].status, "parse_failed")
        self.assertEqual(run({"error": "no such board"})[0].status, "parse_failed")
        self.assertEqual(run([row(1, "Clerk", "Boca Raton, FL")])[0].status, "no_postings_found")


if __name__ == "__main__":
    unittest.main()
