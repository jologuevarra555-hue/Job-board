"""Rocky View Schools (SimplicatioN) and Conestoga College, on their real pages of 2026-12-22 (shortened)."""
import tempfile
import unittest
from pathlib import Path

from pipeline.fetch import Fetched
from pipeline.normalize import read_json
from pipeline.sources import conestoga, simplication

FIX = Path(__file__).parent / "fixtures"
HOST = "rockyview.simplication.com"


def page(name):
    return (FIX / name).read_text(encoding="utf-8")


def run(reader, source, answer, robots=lambda u: True):
    opened = []

    def fetch(url, **kw):
        opened.append(url)
        return Fetched(url, url, 200, "text/html", answer(url).encode(), "0" * 64, "2026-12-22T19:10:00+00:00")
    with tempfile.TemporaryDirectory() as d:
        r = reader.fetch_source(source, d, fetch_fn=fetch, robots_fn=robots, sleep=lambda s: None)
        saved = read_json(Path(d) / "raw" / source["id"] / "postings.json", default=None) or {"postings": []}
    return r, saved["postings"], opened


class RockyView(unittest.TestCase):
    source = {"id": "rvs", "company": "Rocky View Schools", "url": "https://www.rockyview.ab.ca/careers/current-opportunities", "host": HOST}

    def test_a_job_under_two_headings_counts_once_and_other_boards_are_left_out(self):
        rows = simplication.parse_listing(page("simplication_list.html"), HOST)
        self.assertEqual([(r["title"][:35], r["department"], r["closing_text"]) for r in rows],
                         [("Temporary Positive Behaviour Coach(", "Education Centre", "2027-01-04 16:30 MST/MDT"),
                          ("Temporary Part-Time Middle School P", "Muriel Clayton Middle School", "Ongoing")])
        self.assertTrue(rows[0]["url"].startswith(f"https://{HOST}/Applicant/jobposting/jobdetails.aspx?JOB_POSTING_ID=bbd3db61"))

    def test_one_job(self):
        job = simplication.parse_job(page("simplication_job.html"), {"closing_text": "2027-01-04 16:30 MST/MDT"})
        self.assertEqual((job["location"], job["posted_date"], job["closing_date"], job["source_job_id"]),
                         ("Airdrie, Alberta", "2026-12-22", "2027-01-04", "4086792"))
        self.assertIn("The Positive Behaviour Coach provides", job["text"])
        self.assertNotIn("&lt;", job["text"])
        self.assertIsNone(simplication.parse_job(page("simplication_job.html"), {"closing_text": "Ongoing"})["closing_date"])
        town_only = page("simplication_job.html").replace('"Alberta"', '"N/A"').replace("Airdrie", "Cochrane")
        self.assertEqual(simplication.parse_job(town_only, {}, "AB")["location"], "Cochrane, AB")

    def test_the_whole_run(self):
        r, saved, opened = run(simplication, self.source,
                               lambda u: page("simplication_job.html" if HOST in u else "simplication_list.html"))
        self.assertEqual((r.status, len(saved), len(opened)), ("ok", 2, 3))
        self.assertEqual(run(simplication, self.source, lambda u: "<html></html>")[0].status, "no_postings_found")
        self.assertEqual(run(simplication, self.source, lambda u: "", robots=lambda u: False)[0].status, "blocked_by_robots")


class Conestoga(unittest.TestCase):
    source = {"id": "conestoga", "company": "Conestoga College", "url": "https://employment.conestogac.on.ca/"}

    def test_the_list(self):
        rows = conestoga.parse_listing(page("conestoga_list.html"), self.source["url"])
        self.assertEqual(rows[1], {"url": "https://employment.conestogac.on.ca/ViewCompetition.aspx?id=7473", "job_id": "25-0170R7",
                                   "title": "HVAC Technician - G2", "location": "Cambridge, ON",
                                   "closing_text": "Posted until position is filled"})
        self.assertIsNone(rows[0]["location"])                        # "Various"
        with self.assertRaises(conestoga.ParseError):
            conestoga.parse_listing("<html></html>", self.source["url"])

    def test_one_job(self):
        job = conestoga.parse_job(page("conestoga_job.html"))
        self.assertEqual({k: job[k] for k in ("title", "location", "salary_text", "posted_date", "closing_date", "employment_status")},
                         {"title": "HVAC Technician - G2", "location": "Cambridge, ON", "salary_text": "$44.48 - $51.40",
                          "posted_date": "2026-07-31", "closing_date": None, "employment_status": "Support Staff - Full-time"})
        self.assertIn("Hours per week: 40", job["text"])
        self.assertIn("A valid G driver", job["text"])
        self.assertNotIn("Apply to this requisition", job["text"])
        self.assertEqual(conestoga.day("Sunday, January 3, 2027 at 11:59 PM EST"), "2027-01-03")
        with self.assertRaises(conestoga.ParseError):
            conestoga.parse_job("<html><body>Not found</body></html>")

    def test_the_whole_run(self):
        r, saved, _ = run(conestoga, self.source, lambda u: page("conestoga_job.html" if "id=" in u else "conestoga_list.html"))
        self.assertEqual((r.status, all(p["document_text"] for p in saved)), ("ok", True))
        self.assertEqual(run(conestoga, self.source, lambda u: "<html></html>")[0].status, "parse_failed")


if __name__ == "__main__":
    unittest.main()
