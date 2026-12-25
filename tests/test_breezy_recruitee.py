"""Breezy and Recruitee: the public job lists a careers page is filled from. Shapes from Technica Mining and lg2, 2026-12-25."""
import json
import unittest

from pipeline.sources import job_board_api as jb


def place(city, province, country="Canada"):
    return {"country": {"name": country}, "city": city, "name": f"{city}, {province}"}


class BreezyTest(unittest.TestCase):
    def test_a_list_with_its_text_and_places(self):
        jobs = jb.parse_board("breezy", json.dumps([
            {"id": "a1", "name": "Construction Miner", "url": "https://x.breezy.hr/p/a1-miner", "published_date": "2026-11-17T17:19:04.641Z",
             "type": {"name": "Full-Time"}, "salary": "$61 - $70 / hr", "location": place("Timmins", "ON"),
             "locations": [place("Timmins", "ON"), place("Reno", "NV", "United States")], "description": "<p>Work underground.</p>"}]).encode())
        self.assertEqual(len(jobs), 1)
        j = jobs[0]
        self.assertEqual((j["title"], j["location"], j["posted_date"], j["employment_status"]),
                         ("Construction Miner", "Timmins, ON", "2026-11-17", "Full-Time"))      # only the place in Canada
        self.assertIn("Canada", j["countries"])
        self.assertIn("Work underground.", j["text"])

    def test_something_else_is_an_error(self):
        with self.assertRaises(jb.ParseError):
            jb.parse_board("breezy", b'{"error": "not found"}')

    def test_addresses(self):
        self.assertEqual(jb.api_url("breezy", "eq3-ltd"), "https://eq3-ltd.breezy.hr/json?verbose=true")
        self.assertEqual(jb.api_url("recruitee", "lg2"), "https://lg2.recruitee.com/api/offers/")


class RecruiteeTest(unittest.TestCase):
    def test_both_parts_of_the_text_and_the_pay(self):
        jobs = jb.parse_board("recruitee", json.dumps({"offers": [
            {"id": 7, "title": "Acheteur média", "careers_url": "https://x.recruitee.com/o/acheteur", "published_at": "2026-12-15 15:34:25 UTC",
             "close_at": None, "employment_type_code": "fulltime_permanent", "country": "Canada",
             "locations": [{"city": "Montréal", "state": "Québec", "country": "Canada"}],
             "salary": {"min": 60000, "max": 70000, "period": "year", "currency": "CAD"},
             "description": "<p>Le poste.</p>", "requirements": "<p>Le profil.</p>"}]}).encode())
        j = jobs[0]
        self.assertEqual((j["location"], j["posted_date"], j["employment_status"]), ("Montréal, Québec, Canada", "2026-12-15", "Full time permanent"))
        self.assertEqual(j["salary_text"], "60000 - 70000 CAD per year")
        self.assertIn("Le poste.", j["text"]); self.assertIn("Le profil.", j["text"])


if __name__ == "__main__":
    unittest.main()
