"""Quebec's public health network: a feed of several hundred jobs per region, read 100 at a time, and what its places mean
(checked against the real feeds of 13 hospitals and regions on 2026-12-25)."""
import json
import unittest
from pathlib import Path

from pipeline.locations import resolve
from pipeline.sources import own_pages, wp_job_feed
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


class Gaspesie(unittest.TestCase):
    """Its postings stand on its own website; some competitions are only for people who already work for Santé Québec."""
    LIST = "https://cisss-gaspesie.gouv.qc.ca/emplois/"
    SRC = next(s for s in json.loads((Path(__file__).resolve().parents[1] / "sources.json").read_text(encoding="utf-8"))["sources"]
               if s["id"] == "sqgaspesie")

    def page(self, title, after):
        return (f"<title>{title} - Santé Québec Gaspésie</title><main></main><div class='elementor-location-single'><h2>{title}</h2>"
                f"<p>{'Tu aimes travailler en équipe auprès des gens de la région. ' * 6}</p>{after}</div>")

    def test_a_competition_for_its_own_staff_is_left_out(self):
        at = "https://cisss-gaspesie.gouv.qc.ca/recrutement/"
        row = lambda n, where: (f'<article class="type-recrutement"><div class="elementor-widget-heading"><h3>{where}</h3></div>'   # noqa: E731
                                f'<a href="{at}{n}/">Poste {n}</a></article>')
        closed = "<h3>Concours réservé</h3><p>Concours réservé à l’ensemble du personnel de Santé Québec</p>"
        partly = "<p>Poste régional:</p><p>Concours réservé à l’ensemble du personnel de Santé Québec</p><p>Classe 2</p><p>Remplacements à Maria</p>"
        r, saved, _ = run(own_pages, {k: v for k, v in self.SRC.items() if k != "more_pages"}, {
            self.LIST: "<main>" + row("adjoint", "Rocher-Percé") + row("agent", "Haute-Gaspésie") + row("cuisinier", "Baie-des-Chaleurs") + "</main>",
            at + "adjoint/": self.page("Adjoint(e) de direction", closed), at + "agent/": self.page("Agent(e) administratif(ive)", partly),
            at + "cuisinier/": self.page("Cuisinier(ère)", "")})
        self.assertEqual([p["title"] for p in saved], ["Agent(e) administratif(ive)", "Cuisinier(ère)"], r.message)
        self.assertIn("1 not for the public", r.message)
        self.assertEqual(saved[0]["structured"]["location"], "Haute-Gaspésie")


class TableOfFacts(unittest.TestCase):
    """2026-12-25, Northumberland Hills Hospital: a table with the posting's facts above the text."""

    def test_label_and_value_stay_apart(self):
        page = ("<h1>Nurses: Registered Nurse</h1><div class='job-detail'><table><tr><td><b>Term</b></td><td>Full-Time</td></tr>"
                "<tr><td><b>Pay</b></td><td>$76,583 to $78,880 annually</td></tr></table><p>" + "Care for patients. " * 20 + "</p></div>")
        j = own_pages.parse_job_page(page, "https://nhh.ca/x", {"company": "NHH", "text_selector": ".job-detail", "title_prefix": r"Nurses:\s*"})
        self.assertEqual(j["title"], "Registered Nurse")
        self.assertIn("Term Full-Time\nPay $76,583 to $78,880 annually\n", j["text"])


if __name__ == "__main__":
    unittest.main()
