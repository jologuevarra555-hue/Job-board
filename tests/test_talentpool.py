"""pipeline/sources/talentpool.py, with the site's answers as they were on 2026-12-25 (Windsor Regional Hospital), shortened."""
import contextlib
import json
import tempfile
import unittest
from pathlib import Path

from pipeline.fetch import Fetched
from pipeline.sources import talentpool

BASE = "https://wrh.talentpoolbuilder.com/"
SITE = {"id": "wrh", "company": "Windsor Regional Hospital", "url": BASE}


def job(number, title, **more):
    return {"campaign_id": number, "job_title": title, "city": "Windsor", "state": "ON", "country": "Canada", "campaign_start": "Dec 14, 2026",
            "campaign_end": "Jan 30, 2027", "wage": "$36.93 - $50.38", "employment_status_name": "Temporary Full Time", "department_name": "Imaging", **more}


def answer(*jobs):
    return [(BASE + talentpool.LIST, json.dumps({"result": True, "jobs": list(jobs)}))]


def page(text):
    data = {"@context": "http://schema.org/", "@type": "JobPosting", "title": "x", "description": text}
    return f'<script type="application/ld+json">{json.dumps(data)}</script>'


class TalentPool(unittest.TestCase):
    def test_list(self):
        rows = talentpool.parse_list(answer(job(302386, "Radiological Technologist / X-Ray"), job(1, "Clerk", country="United States")), BASE)
        self.assertEqual(rows, [{
            "url": BASE + "Radiological-Technologist-X-Ray/302386/", "job_id": "302386", "title": "Radiological Technologist / X-Ray",
            "location": "Windsor, ON", "department": "Imaging", "employment_status": "Temporary Full Time", "salary_text": "$36.93 - $50.38 an hour",
            "posted_date": "2026-12-14", "closing_date": "2027-01-30", "closing_text": "Jan 30, 2027"}])
        open_ended = talentpool.parse_list(answer(job(2, "Clerk", campaign_end=None, wage="$89,301.00 - $105,060.00 Annually")), BASE)[0]
        self.assertEqual((open_ended["closing_date"], open_ended["salary_text"]), (None, "$89,301.00 - $105,060.00 Annually"))
        for odd in ([], [("x", "<html>")], [("x", '{"result": false}')], answer(job(None, "Clerk"))):
            with self.assertRaises(talentpool.ParseError):
                talentpool.parse_list(odd, BASE)

    def run_site(self, *jobs, pages=None):
        class Visit:
            def answers(self, url, part):
                return answer(*jobs)

        def fetch(url, **_):
            return Fetched(url, url, 200, "text/html", (pages or {}).get(url, page("<p>Works with patients.</p>")).encode(), "sha", "2026-12-25T00:00:00+00:00")

        with tempfile.TemporaryDirectory() as tmp:
            return talentpool.fetch_source(SITE, Path(tmp), fetch_fn=fetch, robots_fn=lambda u: True, sleep=lambda s: None,
                                           visit=lambda: contextlib.nullcontext(Visit()))

    def test_job_pages(self):
        r = self.run_site(job(1, "Cook"), job(2, "Clerk"), pages={BASE + "Clerk/2/": "<h1>Gone</h1>"})
        self.assertEqual([p["document_text"] for p in r.postings], ["Works with patients.", None])
        self.assertIn("no posting on it", r.postings[1]["retrieval_error"])

    def test_one_cent_is_no_pay(self):
        self.assertIsNone(talentpool.parse_list(answer(job(3, "Hématologue", wage="$0.01 Hourly")), BASE)[0]["salary_text"])

    def test_a_full_list_may_be_cut(self):
        self.assertIn("nothing was marked", self.run_site(*[job(n, f"Nurse {n}") for n in range(1, 101)]).message)
        self.assertEqual(self.run_site().status, "no_postings_found")


if __name__ == "__main__":
    unittest.main()
