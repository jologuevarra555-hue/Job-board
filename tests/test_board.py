"""The job board data (pipeline/board.py): every open job from every source, with its posting text, and no matching."""
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from pipeline.board import build_board

ROOT = Path(__file__).resolve().parent.parent


def job(key, source, title, closing=None, listed=True, text="Duties\nDo the work."):
    return {"job_key": key, "source_id": source, "title": title, "company": "Employer", "location": "Edmonton, AB",
            "closing_date": closing, "listed_now": listed, "description": text, "posting_url": "https://jobs.alberta.ca/" + key[-1],
            "first_seen": "2026-12-10T00:00:00+00:00", "division": None, "employment_status": "Permanent"}


class Board(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.jobs = Path(self.tmp.name) / "jobs.json"
        self.jobs.write_text(json.dumps({"jobs": [
            job("https://a/1", "edmonton", "Clerk", "2026-12-20"),
            job("https://b/2", "grandeprairie", "Arborist", "2026-12-18", text=None),
            job("https://c/3", "calgary", "Closed one", "2026-12-01"),
            job("https://d/4", "alberta", "Gone from the listing", listed=False),
            job("https://e/5", "strathcona", "No closing date"),
        ]}))

    def tearDown(self):
        self.tmp.cleanup()

    def test_every_open_listed_job_with_its_text(self):
        d = build_board(ROOT, date(2026, 12, 14), self.jobs)
        self.assertEqual([j["title"] for j in d["jobs"]], ["Arborist", "Clerk", "No closing date"])   # closing soonest first
        self.assertEqual(d["count"], 3)
        self.assertEqual(d["with_text"], 2)
        clerk = next(j for j in d["jobs"] if j["title"] == "Clerk")
        self.assertEqual(clerk["description"], "Duties\nDo the work.")
        self.assertEqual(clerk["department"], "")
        self.assertEqual(next(j for j in d["jobs"] if j["title"] == "Arborist")["description"], "")
        for j in d["jobs"]:
            self.assertFalse({"tier", "essential", "relevance", "keyword_match"} & set(j))

    def test_lists_every_enabled_source_even_with_no_jobs(self):
        d = build_board(ROOT, date(2026, 12, 14), self.jobs)
        enabled = [s["id"] for s in json.loads((ROOT / "sources.json").read_text())["sources"] if s.get("enabled")]
        self.assertEqual([s["id"] for s in d["sources"]][:len(enabled)], enabled)
        self.assertEqual({s["id"]: s["count"] for s in d["sources"]}["edmonton"], 1)
        self.assertEqual({s["id"]: s["count"] for s in d["sources"]}["calgary"], 0)
        self.assertEqual({s["id"]: s["name"] for s in d["sources"]}["grandeprairie"], "City of Grande Prairie")


if __name__ == "__main__":
    unittest.main()
