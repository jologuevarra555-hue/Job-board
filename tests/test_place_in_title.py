"""own_pages "place_in_title": the town stands only in the job's title (OK Tire, Cox & Palmer, Pharmasave; 2026-12-29)."""
import unittest

from pipeline.sources import own_pages

SITE = {"id": "x", "company": "Example", "place_in_title": r"\(([^()]+, [A-Z]{2})\)|Tire ([A-Z][a-z]+)$"}


def place(title, text="We keep people on the road, safely. " * 5, **settings):
    return own_pages.parse_job_page(f"<main><h1>{title}</h1><p>{text}</p></main>", "https://example.ca/job", {**SITE, **settings})["location"]


class PlaceInTitle(unittest.TestCase):
    def test_the_first_group_that_matches(self):
        self.assertEqual(place("Tire Technician (Rosetown, SK)"), "Rosetown, SK")
        self.assertEqual(place("Service Advisor – OK Tire Charlottetown"), "Charlottetown")

    def test_only_a_town_we_know_and_only_when_asked(self):
        self.assertIsNone(place("Manager (Bilingual, QQ)"))
        self.assertIsNone(place("Tire Technician (Rosetown, SK)", place_in_title=None))

    def test_the_page_itself_goes_first(self):
        self.assertEqual(place("Tire Technician (Rosetown, SK)", "Location: Regina, SK</p><p>" + "We keep people on the road. " * 9), "Regina, SK")


if __name__ == "__main__":
    unittest.main()
