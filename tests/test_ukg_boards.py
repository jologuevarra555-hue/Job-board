"""An employer that only links to its UKG job board: the board's own list (pipeline/sources/ukg_jobs.py)."""
import json
import tempfile
import unittest
from pathlib import Path

from pipeline.fetch import Fetched
from pipeline.sources import ukg_jobs

BOARD = "https://recruiting.ultipro.ca/ABC5000ABCD/JobBoard/9b41e3e2-b762-4958-ab22-a39a7f758b0b"
SRC = {"id": "u", "company": "U", "adapter": "ukg_jobs", "url": BOARD + "/?q=&o=postedDateDesc"}


def job(n, *countries, title=None):
    return {"Id": f"d9a12f5c-161e-4e55-b0b7-{n:012d}", "Title": title or f"Welder {n}",
            "Locations": [{"Address": {"City": "Rosenort", "State": {"Code": "MB"}, "Country": {"Code": c}} if c else None}
                          for c in countries]}


def got(url, body):
    return Fetched(url, url, 200, "text/html", body, "sha", "2026-12-24T00:00:00Z")


def run(jobs, *, robots=lambda url: True, total=None):
    asked, opened = [], []

    def post(url, payload):
        q = payload["opportunitySearch"]
        asked.append((url, q["Skip"]))
        return got(url, json.dumps({"opportunities": jobs[q["Skip"]:q["Skip"] + q["Top"]],
                                    "totalCount": len(jobs) if total is None else total}).encode())

    def fetch(url, expect=None):
        opened.append(url[-3:])
        data = {"Title": "Welder", "Description": "<p>" + "Welds and grinds steel parts for grain bins. " * 12 + "</p>",
                "Locations": [{"Address": {"City": "Rosenort", "State": {"Code": "MB"}, "Country": {"Code": "CAN"}}}]}
        return got(url, f"<script>new US.Opportunity.CandidateOpportunityDetail({json.dumps(data)});</script>".encode())

    with tempfile.TemporaryDirectory() as out:
        r = ukg_jobs.fetch_source(SRC, out, fetch_fn=fetch, post_fn=post, robots_fn=robots, sleep=lambda s: None)
        file = Path(out) / "raw" / "u" / "postings.json"
        return r, json.loads(file.read_text(encoding="utf-8"))["postings"] if file.exists() else [], asked, opened


class Boards(unittest.TestCase):
    def test_every_page_of_the_list_is_asked_for_and_jobs_abroad_are_not_opened(self):
        jobs = [job(n, "USA") for n in range(1, 50)] + [job(50, "CAN"), job(51, "USA", "CAN"), job(52, None), job(53)]
        r, saved, asked, opened = run(jobs)
        self.assertEqual(r.status, "ok", r.message)
        self.assertEqual(asked, [(BOARD + "/JobBoardView/LoadSearchResults", 0), (BOARD + "/JobBoardView/LoadSearchResults", 50)])
        self.assertEqual(sorted(opened), ["050", "051", "052", "053"])          # a job without a country is looked at
        self.assertEqual(len(saved), 4)
        self.assertEqual(saved[0]["structured"]["location"], "Rosenort, MB")
        self.assertTrue(saved[0]["posting_url"].startswith(BOARD + "/OpportunityDetail?opportunityId="))

    def test_the_list_is_not_read_where_robots_txt_still_counts(self):
        r, saved, asked, opened = run([job(1, "CAN")], robots=lambda url: "JobBoardView" not in url)
        self.assertEqual((r.status, saved, asked, opened), ("blocked_by_robots", [], [], []))

    def test_a_short_or_changed_list_closes_nothing(self):
        self.assertEqual(run([job(1, "CAN")], total=120)[0].status, "parse_failed")
        self.assertEqual(run([job(1, "USA")])[0].status, "no_postings_found")
        with self.assertRaises(ukg_jobs.ParseError):
            ukg_jobs.parse_board(b"<html>One moment</html>", BOARD)
        with self.assertRaises(ukg_jobs.ParseError):
            ukg_jobs.parse_board(b'{"message": "no"}', BOARD)


if __name__ == "__main__":
    unittest.main()
