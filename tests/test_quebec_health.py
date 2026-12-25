"""Quebec's public health network: a feed of several hundred jobs per region, read 100 at a time, and what its places mean
(checked against the real feeds of 13 hospitals and regions on 2026-12-25)."""
import unittest

from pipeline.locations import resolve
from pipeline.sources import wp_job_feed
from tests.test_nonprofit_readers import run
from tests.test_wp_job_feed import FEED, SITE, feed, item, job_page

HUNDRED = [item(f"job-{n}", f"Nurse {n}") for n in range(100)]


class LongFeed(unittest.TestCase):
    def pages(self, **more):
        texts = {f"https://sherbourne.on.ca/job/job-{n}/": job_page(f"Nurse {n}") for n in range(103)}
        return run(wp_job_feed, SITE, {FEED: feed(*HUNDRED), **texts, **more})

    def test_the_second_page_is_read_too(self):
        r, saved, asked = self.pages(**{FEED + "&paged=2": feed(item("job-99", "Nurse 99"), item("job-100", "Nurse 100"), item("job-101", "Nurse 101"))})
        self.assertEqual((r.status, len(saved)), ("ok", 102))
        self.assertEqual(asked[:2], [FEED, FEED + "&paged=2"])
        self.assertNotIn("Part of the job list", r.message)

    def test_a_site_that_repeats_its_first_page_is_not_taken_as_the_whole_list(self):
        r, saved, asked = self.pages(**{FEED + "&paged=2": feed(*HUNDRED)})
        self.assertEqual((r.status, len(saved)), ("ok", 100))
        self.assertIn("Part of the job list", r.message)
        self.assertNotIn(FEED + "&paged=3", asked)

    def test_a_page_that_cannot_be_read_changes_nothing(self):
        r, saved, _ = self.pages(**{FEED + "&paged=2": 503})
        self.assertEqual((r.status, saved), ("fetch_failed", []))


class Places(unittest.TestCase):
    def where(self, source, place):
        return resolve(source, place, "")[0]

    def test_hospitals_and_boroughs_are_in_their_town(self):
        self.assertEqual(self.where("chum", "Pavillon S"), {"QC": ["Montréal"]})
        self.assertEqual(self.where("chudequebec", "CHUL"), {"QC": ["Québec"]})
        self.assertEqual(self.where("chudequebec", "Hôpital de La Malbaie"), {"QC": ["La Malbaie"]})
        self.assertEqual(self.where("sqcentresud", "Ville-Marie"), {"QC": ["Montréal"]})            # not the town of Ville-Marie
        self.assertEqual(self.where("sqouestmtl", "Dorval/Lachine/LaSalle"), {"QC": ["Dorval", "Montréal"]})

    def test_a_region_names_no_town(self):
        for source, place in (("sqchaudiere", "Beauce"), ("sqcapitale", "Charlevoix"), ("sqlaurentides", "Ensemble du territoire")):
            self.assertEqual(self.where(source, place), {"QC": []}, place)
        self.assertEqual(self.where("sqcapitale", "Québec-Métro"), {"QC": ["Québec"]})


if __name__ == "__main__":
    unittest.main()
