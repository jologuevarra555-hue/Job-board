"""The older Avanti job site (Bruce County), as its pages were on 2026-12-29."""
import json
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

from pipeline.fetch import FetchError
from pipeline.sources import myavanti

SITE = "https://brucecounty.myavanti.ca/careers"
ASKED = f"{SITE}/Job/Jobs"
NURSE = {"Job": "2026-225 ", "Title": "Support Worker - Casual  - Gateway Haven - Wiarton, ON", "Location": "Gateway Haven", "ClosingDate": "Jan 01, 2027"}
MEDIC = {"Job": "2026-210 ", "Title": "Primary Care Paramedic - Part Time - Paramedic Services - Various Locations", "Location": "Paramedic Services",
         "ClosingDate": ""}
PAGE = """<h2>Support Worker</h2><div id="jobDescriptions"><h3>Who We Are</h3><div>""" + "Bruce County cares. " * 9 + """</div>
<h3>What We Offer</h3><div>$28.10 - $30.50 per hour</div></div><div id="jobDetails"><h3>Company</h3><div>County of Bruce </div>
<h3>Opening Date</h3><div>Jul 21, 2026</div></div><a id="applyButton" href="/careers/Job/Apply/{}">Apply</a>"""


def rows(*jobs):
    return myavanti.parse_list([(ASKED, json.dumps({"items": list(jobs), "totalItems": len(jobs)}))], SITE)


class OlderAvanti(unittest.TestCase):
    def test_the_list(self):
        nurse, medic = rows(NURSE, MEDIC)
        self.assertEqual((nurse["job_id"], nurse["location"], nurse["employment_status"], nurse["department"], nurse["closing_date"]),
                         ("2026-225", "Wiarton, ON", "Casual", "Gateway Haven", "2027-01-01"))
        self.assertEqual(nurse["url"], f"{SITE}/Job/Details/2026-225")
        self.assertEqual((medic["location"], medic["employment_status"], medic["closing_date"]), (None, "Part Time", None))
        self.assertEqual(rows(dict(NURSE, Title="Cook - Part Time - Brucelea Haven - Walkerton ON"))[0]["location"], "Walkerton, ON")

    def test_a_job(self):
        job = myavanti.parse_job(PAGE.format("2026-225"), "2026-225")
        self.assertEqual(job["posted_date"], "2026-07-21")
        self.assertIn("$28.10", job["salary_text"])
        self.assertIn("Bruce County cares.", job["text"])

    def test_a_changed_site_is_reported(self):
        for answers in ([], [(ASKED, "<html>")], [(ASKED, "[]")], [(ASKED, "{}")], [(ASKED, '{"items": [{"Job": "", "Title": "Cook"}]}')]):
            with self.subTest(answers), self.assertRaises(myavanti.ParseError):
                myavanti.parse_list(answers, SITE)
        for page in ("<p>Sign in</p>", PAGE.format("2026-1")):
            with self.assertRaises(myavanti.ParseError):
                myavanti.parse_job(page, "2026-225")

    def run_it(self, answers, ok=True):
        class Visit:
            def answers(self, url, part):
                if isinstance(answers, Exception):
                    raise answers
                return [(ASKED, json.dumps({"items": answers}))]

        @contextmanager
        def visit():
            yield Visit()

        def get(url, **kw):
            return SimpleNamespace(body=PAGE.format(url.rsplit("/", 1)[1]).encode(), sha256="0", url=url, final_url=url, retrieved_at="2026-12-29T00:00:00+00:00")
        source = {"id": "brucecounty", "company": "Bruce County", "url": SITE}
        with tempfile.TemporaryDirectory() as d:
            return myavanti.fetch_source(source, Path(d), fetch_fn=get, robots_fn=lambda u: ok, sleep=lambda s: None, visit=visit)

    def test_a_run(self):
        done = self.run_it([NURSE, MEDIC])
        self.assertEqual((done.status, len(done.postings), all(p["document_text"] for p in done.postings)), ("ok", 2, True))
        self.assertEqual(self.run_it([]).status, "no_postings_found")
        self.assertEqual(self.run_it([NURSE], ok=False).status, "blocked_by_robots")
        self.assertEqual(self.run_it(FetchError("the page did not open")).status, "fetch_failed")


if __name__ == "__main__":
    unittest.main()
