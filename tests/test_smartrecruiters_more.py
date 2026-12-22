"""The "Show more jobs" button of SmartRecruiters lists. Pages: University Health Network, 2026-12-22, shortened."""
import tempfile
import unittest
from pathlib import Path

from pipeline.fetch import Fetched, FetchError
from pipeline.normalize import read_json
from pipeline.sources import smartrecruiters as sr

FIX = Path(__file__).parent / "fixtures"
LIST = (FIX / "smartrecruiters_more_button.html").read_text(encoding="utf-8")
MORE = (FIX / "smartrecruiters_more_jobs.html").read_text(encoding="utf-8")
JOB = (FIX / "smartrecruiters_job.html").read_text(encoding="utf-8")
UHN = "UniversityHealthNetwork"
BUTTON = f"https://careers.smartrecruiters.com/{UHN}/api/more?type=location&value=Toronto%2C%20CA&page="


class MoreButton(unittest.TestCase):
    source = {"id": "uhn", "company": "University Health Network", "url": f"https://careers.smartrecruiters.com/{UHN}",
              "board": UHN, "default_location": "Toronto, ON"}

    def run_with(self, answer):
        opened = []

        def fetch(url, **kw):
            opened.append(url)
            return Fetched(url, url, 200, "text/html", answer(url).encode(), "0" * 64, "2026-12-22T19:10:00+00:00")
        with tempfile.TemporaryDirectory() as d:
            r = sr.fetch_source(self.source, d, fetch_fn=fetch, robots_fn=lambda u: True, sleep=lambda s: None)
            saved = read_json(Path(d) / "raw" / "uhn" / "postings.json", default=None) or {"postings": []}
        return r, saved, opened

    def answer(self, url):
        if "jobs.smartrecruiters" in url:
            return JOB
        if "/api/more" in url:
            return MORE if url.endswith("page=1") else ""
        return LIST

    def test_the_button_is_found_with_its_own_address(self):
        got = sr.more_buttons(LIST, UHN)
        self.assertEqual(got, [{"group": "Toronto, Canada", "missing": 132, "page": 0, "address": BUTTON[:-len("&page=")]}])
        self.assertEqual(sr.more_buttons(LIST, "OtherCompany"), [])
        self.assertEqual(sr.more_buttons(LIST.replace("/api/more", "/elsewhere"), UHN), [])      # only the known address

    def test_the_button_is_pressed_until_nothing_more_comes(self):
        r, saved, opened = self.run_with(self.answer)
        self.assertEqual((r.status, len(saved["postings"])), ("ok", 5))                          # 1 + 2 shown, 2 more
        self.assertEqual([u for u in opened if "/api/more" in u], [BUTTON + "1", BUTTON + "2"])
        self.assertIn("Part of the job list could not be read", r.message)                        # 134 promised: closes nothing

    def test_a_full_list_is_complete_and_stops_at_the_stated_number(self):
        r, saved, opened = self.run_with(lambda u: self.answer(u).replace('data-qty="134"', 'data-qty="4"'))
        self.assertEqual([u for u in opened if "/api/more" in u], [BUTTON + "1"])
        self.assertNotIn("Part of the job list", r.message)

    def test_the_button_of_a_place_abroad_is_not_pressed(self):
        r, saved, opened = self.run_with(lambda u: self.answer(u).replace("Toronto, Canada", "Boston, United States"))
        self.assertFalse([u for u in opened if "/api/more" in u])
        self.assertEqual(len(saved["postings"]), 1)
        self.assertNotIn("Part of the job list", r.message)

    def test_a_button_that_fails_closes_nothing(self):
        def answer(url):
            if "/api/more" in url:
                raise FetchError("HTTP 500")
            return self.answer(url)
        r, saved, _ = self.run_with(answer)
        self.assertEqual((r.status, len(saved["postings"])), ("ok", 3))
        self.assertIn("Part of the job list could not be read", r.message)

    def test_a_street_is_not_a_town(self):
        street = JOB.replace("Ft Saskatchewan", "200 Elizabeth Street")
        self.assertNotEqual(street, JOB)
        self.assertEqual(sr.parse_job(street, "Toronto, ON")["location"], "Toronto, ON")
        self.assertEqual(sr.parse_job(street)["location"], "Alberta")
        self.assertEqual(sr.parse_job(JOB, "Toronto, ON")["location"], "Ft Saskatchewan, Alberta")
        self.assertEqual(sr.parse_job(JOB.replace("Ft Saskatchewan", "100 Mile House"), "Toronto, ON")["location"],
                         "100 Mile House, Alberta")


if __name__ == "__main__":
    unittest.main()
