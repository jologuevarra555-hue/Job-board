"""StartDate job sites (Collingwood hospital, St. Joseph's Guelph, Lac La Biche County), as they were on 2026-12-25."""
import json
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path

from pipeline.fetch import FetchError
from pipeline.sources import startdate

SITE = "https://llbc.startdate.ca/"
ASKED = "https://api.startdate.ca/jobs/active?page=candidate_dashboard"


def job(number=482, **other):
    return {"id": number, "name": {"en": "Chief Financial Officer", "fr": None}, "start_date": "2026-11-17T22:29:00.000Z",
            "end_date": "2027-01-08T23:00:00.000Z", "is_internal": False, "status": "active",
            "description": {"en": "<p>Leads the finance team.</p><p>Salary: $120,000 to $140,000 per year</p>" + "<p>Plans the budget.</p>" * 10},
            "job_type": {"name": {"en": "Full-Time Permanent", "fr": "Temps plein"}, "id": 1},
            "location": {"city": "Lac La Biche", "province": "AB"}, "category_display": [{"name": {"en": "Finance"}}], **other}


def read(*jobs):
    return startdate.parse_list([(ASKED, json.dumps(list(jobs)))], SITE)


class StartDate(unittest.TestCase):
    def test_a_job(self):
        r = read(job())[0]
        self.assertEqual((r["title"], r["location"], r["employment_status"], r["category"], r["posted_date"], r["closing_date"]),
                         ("Chief Financial Officer", "Lac La Biche, AB", "Full-Time Permanent", "Finance", "2026-11-17", "2027-01-08"))
        self.assertEqual(r["posting_url"], "https://llbc.startdate.ca/#/career/info/public/482?language=en")
        self.assertIn("Plans the budget.", r["text"])
        self.assertIn("$120,000", r["salary_text"])

    def test_midnight_in_alberta_is_still_the_day_before(self):
        self.assertEqual(read(job(end_date="2027-01-01T06:59:00.000Z"))[0]["closing_date"], "2026-12-31")
        self.assertIsNone(read(job(end_date=None))[0]["closing_date"])

    def test_last_days_years_away_do_not_count(self):
        far = job(end_date="2028-09-02T06:59:00.000Z")
        r = startdate.parse_list([(ASKED, json.dumps([far]))], SITE, last_days=False)[0]
        self.assertEqual((r["closing_date"], r["closing_text"]), (None, None))
        far["description"]["en"] += "<p>Closing date: January 15, 2027</p>"
        self.assertEqual(startdate.parse_list([(ASKED, json.dumps([far]))], SITE, last_days=False)[0]["closing_date"], "2027-01-15")

    def test_internal_and_closed_jobs_are_left_out(self):
        self.assertEqual([r["job_id"] for r in read(job(1, is_internal=True), job(2, status="closed"), job(3))], ["3"])

    def test_a_french_job(self):
        r = read(job(name={"en": None, "fr": "Infirmière"}, job_type=None, location=None, description={"en": None, "fr": "<p>Soigne les patients.</p>" * 10}))[0]
        self.assertEqual((r["title"], r["location"], r["employment_status"]), ("Infirmière", None, None))
        self.assertIn("Soigne", r["text"])

    def test_a_changed_site_is_reported(self):
        for answers in ([], [(ASKED, "<html>")], [(ASKED, '{"error": 1}')], [(ASKED, '[{"id": 5}]')]):
            with self.subTest(answers), self.assertRaises(startdate.ParseError):
                startdate.parse_list(answers, SITE)

    def run_it(self, answers, ok=True):
        class Visit:
            def answers(self, url, part):
                if isinstance(answers, Exception):
                    raise answers
                return [(ASKED, json.dumps(answers))]

        @contextmanager
        def visit():
            yield Visit()
        source = {"id": "llbc", "company": "Lac La Biche County", "url": SITE}
        with tempfile.TemporaryDirectory() as d:
            return startdate.fetch_source(source, Path(d), robots_fn=lambda u: ok, visit=visit)

    def test_a_run(self):
        done = self.run_it([job(1), job(2)])
        self.assertEqual((done.status, len(done.postings), all(p["document_text"] for p in done.postings)), ("ok", 2, True))
        self.assertEqual(self.run_it([job()], ok=False).status, "blocked_by_robots")
        self.assertEqual(self.run_it([]).status, "no_postings_found")
        self.assertEqual(self.run_it(FetchError("no answer")).status, "fetch_failed")
        self.assertEqual(self.run_it([{"id": 1}]).status, "parse_failed")


if __name__ == "__main__":
    unittest.main()
