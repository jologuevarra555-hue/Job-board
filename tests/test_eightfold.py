"""The Eightfold careers sites reader (Eaton, Worley, Morgan Stanley): shapes as in the real answers of 2026-12-22."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pipeline.fetch import FetchError, Fetched  # noqa: E402
from pipeline.sources import ADAPTERS, eightfold  # noqa: E402
from pipeline.sources.listed_jobs import ParseError  # noqa: E402

SITE = "https://jobs.example.com"
SRC = {"id": "ex", "company": "Example", "adapter": "eightfold", "url": SITE + "/careers", "domain": "example.com"}


def position(i, name, places, **more):
    return {"id": i, "displayJobId": f"R{i}", "name": name, "standardizedLocations": places, "locations": ["x"], "department": "Sales",
            "postedTs": 1793284959, "positionUrl": f"/careers/job/{i}", **more}


JOBS = [position(1, "Field Service  Technician", ["Calgary, AB, CA", "Fort McMurray, AB, CA", "Calgary, AB, CA"]),
        position(2, "Clerk", ["San Diego, CA, US"]),
        position(3, "Engineer", ["Houston, TX, US", "Saskatoon, SK, CA", "LA,US"]),
        position(4, "Analyst", ["CA"])]


def answer(data):
    return json.dumps({"status": 200, "data": data}).encode()


class Eightfold(unittest.TestCase):
    def setUp(self):
        self.asked, self.per_page, self.broken = [], 3, None

    def get(self, url, **kw):
        self.asked.append(url)
        if self.broken and self.broken in url:
            raise FetchError(url + ": HTTP 500")
        if "/search?" in url:
            start = int(url.rsplit("start=", 1)[1])
            body = answer({"count": len(JOBS), "positions": JOBS[start:start + self.per_page]})
        else:
            i = int(url.split("position_id=")[1].split("&")[0])
            body = answer(dict(JOBS[i - 1], jobDescription=f"<p>Duties of job {i}.</p><ul><li>Drive</li></ul>"))
        return Fetched(url, url, 200, "application/json", body, "sha", "2026-12-22T00:00:00+00:00")

    def run_once(self, tmp, robots=lambda u: True):
        return eightfold.fetch_source(SRC, tmp, fetch_fn=self.get, robots_fn=robots, sleep=lambda s: None)

    def test_registered(self):
        self.assertIs(ADAPTERS["eightfold"], eightfold)

    def test_only_places_in_canada(self):
        here = [eightfold.places_here(j) for j in JOBS]
        self.assertEqual(here, [["Calgary, AB", "Fort McMurray, AB"], [], ["Saskatoon, SK"], ["Canada"]])
        self.assertEqual(eightfold.places_here({"locations": ["Laval, Quebec, Canada", "Scandicci"]}), ["Laval, Quebec, Canada"])

    def test_reads_every_page_and_the_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = self.run_once(tmp)
            saved = json.loads((Path(tmp) / "raw/ex/postings.json").read_text())["postings"]
        self.assertEqual(r.status, "ok", r.message)
        self.assertEqual([p["title"] for p in saved], ["Field Service Technician", "Engineer", "Analyst"])
        self.assertEqual(saved[1]["structured"]["location"], "Saskatoon, SK")
        self.assertEqual((saved[0]["canonical_url"], saved[0]["source_job_id"]), (SITE + "/careers/job/1", "R1"))
        self.assertEqual(saved[0]["structured"]["posted_date"], "2026-10-29")
        self.assertIn("Duties of job 1.", saved[0]["document_text"])
        self.assertEqual(self.asked[0], SITE + "/api/pcsx/search?domain=example.com&query=&location=Canada&start=0")
        self.assertFalse([u for u in self.asked if "position_id=2" in u])           # a job abroad is never opened

    def test_a_failed_page_closes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.broken = "start=3"
            self.assertIn("nothing was marked as no longer listed", self.run_once(tmp).message)
            self.broken = "start=0"
            self.assertEqual(self.run_once(tmp).status, "fetch_failed")
            saved = json.loads((Path(tmp) / "raw/ex/postings.json").read_text())["postings"]
            self.assertTrue(all(p["listed_now"] for p in saved))

    def test_robots_and_other_answers(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(self.run_once(tmp, robots=lambda u: False).status, "blocked_by_robots")
        for body in (b"<html>", b"[]", b'{"data": null}', b'{"data": {"count": 3}}'):
            with self.assertRaises(ParseError):
                eightfold.parse_list(body, SITE)


if __name__ == "__main__":
    unittest.main()
