"""pipeline/categories.py: which of the owner's three categories an employer is in (the sections of Job Lens)."""
import json
import tempfile
import unittest
from pathlib import Path

from pipeline.categories import CATEGORIES, category, read_lists

ROOT = Path(__file__).resolve().parent.parent
LISTS = read_lists(ROOT)


def of(name, site="", lists=LISTS, **more):
    return category({"company": name, "official_domain": site, **more}, lists)


class Categories(unittest.TestCase):
    def test_the_owners_decisions(self):                          # 2026-12-22 and 2026-12-24
        self.assertEqual(of("Canadian Blood Services", "blood.ca"), "public")
        self.assertEqual(of("Hydro One", "hydroone.com"), "private")
        self.assertEqual(of("Purolator", "purolator.com"), "private")
        for name in ("Sunnybrook Health Sciences Centre", "University of Toronto", "Canada Post", "City of Toronto"):
            self.assertEqual(of(name), "public", name)
        self.assertEqual(of("Bissell Centre"), "nonprofit")
        self.assertEqual(of("RBC"), "private")

    def test_the_lists_sort_a_new_employer(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "discover").mkdir()
            for file, entry in (("nonprofits9", {"name": "New Shelter", "domain": "shelter.example"}),
                                ("private99a", {"name": "New Shop", "kind": "private", "domain": "shop.example"}),
                                ("towns", {"name": "Newtown", "kind": "municipal"})):
                (Path(tmp) / f"discover/candidates_{file}.json").write_text(json.dumps({"candidates": [entry]}))
            (Path(tmp) / "discover/candidates_broken.json").write_text("{")
            lists = read_lists(tmp)
        self.assertEqual(of("New Shelter", lists=lists), "nonprofit")
        self.assertEqual(of("The new shop, renamed", "shop.example", lists), "private")
        self.assertEqual(of("Newtown", lists=lists), "public")
        self.assertEqual(of("New Shop", lists=lists, category="nonprofit"), "nonprofit")          # its own entry comes first

    def test_without_a_list(self):
        none = ({}, {})
        for name in ("City of Nowhere", "Ville de Nulle-Part", "Nowhere Police Service", "Nowhere School Division"):
            self.assertEqual(of(name, lists=none), "public", name)
        self.assertEqual(of("Some Office", "office.gc.ca", none), "public")
        self.assertIsNone(of("Somebody Inc.", "somebody.example", none))

    def test_most_employers_are_sorted(self):
        rows = [s for s in json.loads((ROOT / "sources.json").read_text())["sources"] if s.get("enabled")]
        found = [category(s, LISTS) for s in rows]
        self.assertGreater(sum(k in CATEGORIES for k in found), 0.9 * len(rows))


if __name__ == "__main__":
    unittest.main()
