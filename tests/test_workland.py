"""pipeline/sources/workland.py, with the site's answer as it was on 2026-12-25 (North Bay Regional Health Centre), shortened."""
import contextlib
import json
import tempfile
import unittest
from pathlib import Path

from pipeline.fetch import FetchError
from pipeline.sources import workland

SITE = {"id": "nbrhc", "company": "North Bay Regional Health Centre", "url": "https://atlas.workland.com/careers/nbrhc"}
NORTH_BAY = {"city": "North Bay", "province_or_state_code": "ON", "country_code": "CA"}


def job(number, title, **more):
    return {"id": number, "title": title, "url": f"job-{number}", "published_external": True, "is_cancelled_externally": 0,
            "external_expiry_date": "2026-12-31 05:00:00", "published_externally_at": "2026-12-10 17:00:05", "locations": [NORTH_BAY],
            "types": [{"name": "Temporary"}], "description": "<p>Department: Emergency Department</p><ul><li>Medical Terminology Certificate</li></ul>",
            **more}


def answer(page, last, *jobs):
    return [("https://jobs-prod.workland.com/api/v1/job/published-external",
             json.dumps({"current_page": page, "last_page": last, "data": list(jobs)}))]


class Workland(unittest.TestCase):
    def test_a_job(self):
        rows, last = workland.parse_list(answer(1, 9, job(98177, "Patient Registration Clerk {CUPE CS-26-575}")), 1)
        self.assertEqual((last, rows), (9, [{
            "url": "https://atlas.workland.com/work/98177/job-98177", "job_id": "98177", "title": "Patient Registration Clerk", "location": "North Bay, ON",
            "countries": {"CA"}, "employment_status": "Temporary", "posted_date": "2026-12-10", "closing_date": "2026-12-30", "closing_text": "2026-12-30",
            "text": "Department: Emergency Department\nMedical Terminology Certificate"}]))

    def test_a_job_in_french_only(self):
        """Montreal Heart Institute: "No English title available"."""
        fr = {"title": "Technicien(ne) en pharmacie", "description": "<p>Poste permanent temps complet</p>", "url": "technicienne-en-pharmacie"}
        rows, _ = workland.parse_list(answer(1, 1, job(99116, None, description=None, url=None, translations={"fr": fr})), 1)
        self.assertEqual((rows[0]["title"], rows[0]["text"], rows[0]["url"]),
                         ("Technicien(ne) en pharmacie", "Poste permanent temps complet", "https://atlas.workland.com/work/99116/technicienne-en-pharmacie"))

    def test_what_is_not_for_the_public(self):
        rows, _ = workland.parse_list(answer(1, 1, job(1, "Cook"), job(2, "Clerk", published_external=False), job(3, "Nurse", is_cancelled_externally=1)), 1)
        self.assertEqual([r["title"] for r in rows], ["Cook"])

    def test_an_unexpected_answer(self):
        for odd in ([], [("x", "<html>")], [("x", "{}")], answer(1, 2, job(1, "Cook"))):       # the last: page 1 again when page 2 was asked for
            with self.assertRaises(workland.ParseError):
                workland.parse_list(odd, 2)

    def run_site(self, pages):
        asked = []

        class Visit:
            def answers(self, url, part):
                asked.append(url)
                got = pages[url]
                if isinstance(got, Exception):
                    raise got
                return got

        with tempfile.TemporaryDirectory() as tmp:
            r = workland.fetch_source(SITE, Path(tmp), robots_fn=lambda u: True, sleep=lambda s: None, visit=lambda: contextlib.nullcontext(Visit()))
        return r, asked

    def test_every_page_of_the_list_is_read(self):
        at = SITE["url"] + "/jobs?page="
        away = dict(NORTH_BAY, city="Boston", province_or_state_code="MA", country_code="US")
        r, asked = self.run_site({at + "1": answer(1, 2, job(1, "Cook")), at + "2": answer(2, 2, job(2, "Clerk"), job(3, "Nurse", locations=[away]))})
        self.assertEqual((r.status, [p["title"] for p in r.postings], asked), ("ok", ["Cook", "Clerk"], [at + "1", at + "2"]))
        self.assertIn("Medical Terminology", r.postings[0]["document_text"])

    def test_a_page_that_fails_changes_nothing(self):
        at = SITE["url"] + "/jobs?page="
        r, _ = self.run_site({at + "1": answer(1, 2, job(1, "Cook")), at + "2": FetchError("no answer")})
        self.assertEqual(r.status, "fetch_failed")
        self.assertEqual(self.run_site({at + "1": answer(1, 1)})[0].status, "no_postings_found")


if __name__ == "__main__":
    unittest.main()
