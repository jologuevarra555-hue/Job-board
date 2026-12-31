"""Spellings and parts of towns seen in private employers' lists on 2026-12-29 (FORMER in pipeline/gazetteer.py)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pipeline import gazetteer, locations  # noqa: E402


class TownSpellings(unittest.TestCase):
    def town(self, place):
        return locations.resolve("", place, "")[0]

    def test_the_town_is_found(self):
        for place, code, town in (("VILLE DE QUEBEC, QC", "QC", "Québec"), ("VILLE SAINT LAURENT, QC", "QC", "Saint-Laurent"), ("Lle Perrot, QC", "QC", "L'Île-Perrot"),
                                  ("St-Georges-de-Beauce, QC", "QC", "Saint-Georges"), ("E. London, ON", "ON", "London"), ("MISSISSAUGA WEST, ON", "ON", "Mississauga"),
                                  ("Saint Thomas, Ontario, Canada", "ON", "St. Thomas"), ("Fort Saint John, BC", "BC", "Fort St. John"), ("Rouyn, QC", "QC", "Rouyn-Noranda"),
                                  ("Campbell Riber, British Columbia", "BC", "Campbell River"), ("Tracadie, NB", "NB", "Tracadie-Sheila")):
            self.assertEqual(self.town(place), {code: [town]}, place)

    def test_the_same_name_in_another_province_is_left_alone(self):
        self.assertNotEqual(self.town("Tracadie, NS"), {"NB": ["Tracadie-Sheila"]})
        self.assertNotIn("ON", self.town("Saint Thomas, QC"))

    def test_every_name_it_leads_to_is_a_town_we_know(self):
        for (code, _), town in gazetteer.FORMER.items():
            if town:
                self.assertIn(code, gazetteer.CITIES.get(gazetteer.key(town), {}), town)


if __name__ == "__main__":
    unittest.main()
