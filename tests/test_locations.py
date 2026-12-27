"""Work sites, ambiguous location counts and the detail-page cache."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pipeline.locations import LOCAL, PLACES, REGIONAL, WORDING, add_homes, resolve
from pipeline.sources.listed_jobs import save


class Locations(unittest.TestCase):
    def test_work_address_overrides_recruitment_city_and_office_brand(self):
        text = ("You will work from Rogers offices 4-5 days per week.\n"
                "Work Location: Rogers Tower 1067 West Cordova Street (7854), Vancouver, BC")
        self.assertEqual(resolve("rogers", "Calgary, AB, CA +1 more…", text), ({"BC": ["Vancouver"]}, True))
        self.assertEqual(resolve("rogers", "", text.splitlines()[0])[0], {})
        self.assertEqual(resolve("edmonton", "Edmonton, AB", "Work Location: Remote across Canada"), ({}, True))
        self.assertEqual(resolve("x", "", "", "https://example.org/job/Rogers/", "Advisor (Rogers)")[0], {})
        self.assertEqual(resolve("x", "Calgary", text + "\nAdditional locations: Edmonton, AB")[0],
                         {"BC": ["Vancouver"], "AB": ["Edmonton"]})

    def test_all_twenty_towns_from_one_posting(self):
        towns = ["Wetaskiwin", "Edmonton", "Calgary", "Camrose", "Leduc", "Red Deer", "Lethbridge",
                 "Medicine Hat", "Grande Prairie", "St. Albert", "Sherwood Park", "Airdrie", "Banff",
                 "Canmore", "Cold Lake", "Brooks", "Lacombe", "Okotoks", "Beaumont", "Fort McMurray"]
        text = "Work locations:\n" + "\n".join(f"{n}. {town}, Alberta" for n, town in enumerate(towns, 1))
        text += "\nSalary Range\n$50,000\nHead office: Toronto, ON\nMailing address: Ottawa, ON"
        self.assertEqual(resolve("example", "20 Locations", text), ({"AB": towns}, False))

    def test_mixed_locations_keep_the_named_towns(self):
        for other in ("Other locations across Alberta", "Northern Alberta", "surrounding communities"):
            text = f"Locations: Wetaskiwin, AB\nEdmonton, Alberta\n• Calgary, AB\n• {other}"
            self.assertEqual(resolve("example", "Wetaskiwin, AB", text),
                             ({"AB": ["Wetaskiwin", "Edmonton", "Calgary"]}, True))
        self.assertEqual(resolve("example", "Wetaskiwin, AB; Edmonton, AB; Other locations across Alberta", ""),
                         ({"AB": ["Wetaskiwin", "Edmonton"]}, True))
        for region in ("Alberta", "Various locations", "Greater Toronto Area"):
            places, unsure = resolve("example", f"Wetaskiwin, AB; Edmonton, AB; {region}", "")
            self.assertEqual(places["AB"], ["Wetaskiwin", "Edmonton"])
            self.assertTrue(unsure)
        text = "Work locations: Wetaskiwin, AB and Edmonton, AB. Our head office is in Toronto, ON."
        self.assertEqual(resolve("example", "2 Locations", text), ({"AB": ["Wetaskiwin", "Edmonton"]}, False))

    def test_employer_lists_and_unrelated_places(self):
        text = "Location(s)\nCalgary - Alberta - Canada\nEdmonton - Alberta - Canada\nVancouver - British Columbia - Canada"
        self.assertEqual(resolve("example", "Multiple Locations", text),
                         ({"AB": ["Calgary", "Edmonton"], "BC": ["Vancouver"]}, False))
        text = "Location\nBurnaby, British Columbia\nMontréal, Québec\nEdmonton, Alberta\nSalary Range\nToronto, ON"
        self.assertEqual(resolve("example", "Various Locations", text),
                         ({"BC": ["Burnaby"], "QC": ["Montréal"], "AB": ["Edmonton"]}, False))
        self.assertEqual(resolve("example", "Multiple Locations", "Address: Toronto, Ontario\nTravel to Edmonton, AB"),
                         ({}, True))
        self.assertEqual(resolve("example", "Ottawa +2 more", "Work location: Ottawa; Toronto, ON"),
                         ({"ON": ["Ottawa", "Toronto"]}, True))
        self.assertEqual(resolve("example", "2+ Locations", "Work locations: Edmonton; Calgary, AB"),
                         ({"AB": ["Edmonton", "Calgary"]}, True))

    def test_country_province_town_with_hyphens(self):
        for place, towns in (("CAN-ON-Oakville-Upper Middle Rd", {"ON": ["Oakville"]}), ("CAN-Alberta-Calgary; CAN-Alberta-Cold Lake", {"AB": ["Calgary", "Cold Lake"]}),
                             ("Toronto; CAN-QC-Virtual", {"ON": ["Toronto"]}), ("Valleyfield, QC", {"QC": ["Salaberry-de-Valleyfield"]}),
                             ("Vaudreuil, Quebec, Canada", {"QC": ["Vaudreuil-Dorion"]})):
            self.assertEqual(resolve("example", place, "")[0], towns, place)

    def test_multi_site(self):
        sites, unclear = resolve("example", "10+ Locations", "Work locations: Edmonton, Red Deer or Leduc, AB")
        self.assertEqual(sites, {"AB": ["Edmonton", "Red Deer", "Leduc"]})
        self.assertTrue(unclear)
        self.assertEqual(resolve("example", "3 Locations", "Locations:\n• Edmonton\n• Red Deer\n• Leduc"),
                         (sites, False))

    def test_province_pairs(self):
        self.assertEqual(resolve("gcjobs", "Ottawa (Ontario), Gatineau (Québec)", "")[0],
                         {"ON": ["Ottawa"], "QC": ["Gatineau"]})
        self.assertEqual(resolve("bank", "2 Locations", "Work Location:\nToronto, Ontario; Vancouver, BC"),
                         ({"ON": ["Toronto"], "BC": ["Vancouver"]}, False))

    def test_unconfirmed_and_addresses(self):
        self.assertEqual(resolve("bank", "18 Locations", "Our head office is located in Toronto."), ({}, True))
        self.assertEqual(resolve("gcjobs", "Various Locations in Alberta",
                                 "Preference for jobs located in Nunavut or Yukon."), ({"AB": []}, True))
        self.assertEqual(resolve("whitby", "55+ Recreation Centre", "")[0], {"ON": ["Whitby"]})
        self.assertEqual(resolve("halton", "185 Ontario Street", "Work Location: 185 Ontario Street, Milton")[0],
                         {"ON": ["Milton"]})
        self.assertEqual(resolve("unknown", "123 Main Street", "")[0], {})

    def test_non_profits_with_building_names(self):
        self.assertEqual(resolve("covenanthousebc", "Covenant House Vancouver - Seymour", "")[0], {"BC": ["Vancouver"]})
        self.assertEqual(resolve("banffcentre", "AB- Banff", "")[0], {"AB": ["Banff"]})
        self.assertEqual(resolve("robinhood", "Edmonton, AB", "")[0], {"AB": ["Edmonton"]})
        self.assertEqual(resolve("costi", "Simcoe County", "")[0], {"ON": []})      # not Toronto, where COSTI's office is

    def test_the_area_around_a_town_is_that_town(self):
        """Muscular Dystrophy Canada: "Location: Ottawa area". The Greater Toronto Area stays a region, "work area" no place."""
        self.assertEqual(resolve("", "Ottawa area", "")[0], {"ON": ["Ottawa"]})
        self.assertEqual(resolve("", "Halifax Area, NS", "")[0], {"NS": ["Halifax"]})
        self.assertNotIn("Toronto", str(resolve("", "Greater Toronto Area", "")[0]))
        self.assertEqual(resolve("", "work area", "")[0], {})

    def test_a_region_names_its_province_and_leaves_other_places_alone(self):
        for said, places in (("Greater Toronto Area", {"ON": []}), ("Burnaby, Lower Mainland", {"BC": ["Burnaby"]}),
                             ("Edmonton; Greater Toronto Area", {"AB": ["Edmonton"], "ON": []})):
            self.assertEqual(resolve("", said, "")[0], places)

    def test_the_home_town_in_an_employers_own_entry(self):
        with mock.patch.dict(LOCAL), mock.patch.dict(REGIONAL):
            add_homes([{"id": "t1", "home": "Windsor ON"}, {"id": "t2", "home": "NB"}, {"id": "t3"}])
            self.assertEqual(resolve("t1", "Main office", "")[0], {"ON": ["Windsor"]})
            self.assertEqual(resolve("t2", "Head office", "")[0], {"NB": []})
            self.assertEqual(resolve("t3", "Main office", "")[0], {})
            for wrong in ("Windsor", "Windsor, Ontario", "WindsorON"):
                with self.assertRaises(ValueError):
                    add_homes([{"id": "t4", "home": wrong}])

    def test_an_employers_own_way_to_write_places(self):
        """Home Depot, Aviva and Best Buy (2026-12-23): "place_wording" takes the store numbers off, "places" explains the rest."""
        with mock.patch.dict(PLACES), mock.patch.dict(WORDING):
            add_homes([{"id": "hd", "place_wording": {r"^ST ": "SAINT ", r"^(.+?) STORE - \d+$": r"\1"}, "places": {"TUSCANY": "Calgary, AB"}},
                       {"id": "av", "place_wording": {r"^Canada - (.+?) (ON|QC) \d.*$": r"\1, \2"}}])
            for place, towns in (("TROIS RIVIERES STORE - 7169", {"QC": ["Trois-Rivières"]}), ("ST JEROME STORE - 7147", {"QC": ["Saint-Jérôme"]}),
                                 ("TUSCANY STORE - 7250", {"AB": ["Calgary"]})):
                self.assertEqual(resolve("hd", place, "")[0], towns, place)
            self.assertEqual(resolve("av", "Canada - Ottawa ON 2100-112 Kent Street; Canada - Toronto ON 100 King St W", "")[0], {"ON": ["Ottawa", "Toronto"]})
        self.assertEqual(resolve("x", "Location Newmarket, Ontario", "")[0], {"ON": ["Newmarket"]})      # Zanchin: the label was read too
        self.assertEqual(resolve("x", "Locations : Toronto, Canada", "")[0], {"ON": ["Toronto"]})

    def test_shortened_town_names(self):
        for written, code, town in (("Val-D'Or, QC", "QC", "Val-d'Or"), ("St-Georges, QC", "QC", "Saint-Georges"),
                                    ("Ste. Julie, QC", "QC", "Sainte-Julie"), ("N Vancouver, BC", "BC", "North Vancouver"),
                                    ("Chicoutimi Nord, QC", "QC", "Saguenay"), ("Ste-Foy, QC", "QC", "Québec"),
                                    ("St. Albert, AB", "AB", "St. Albert"), ("St Catharines, ON", "ON", "St. Catharines"),
                                    ("Sault Ste. Marie, ON", "ON", "Sault Ste. Marie"), ("Baie St-Paul, QC", "QC", "Baie-Saint-Paul"),
                                    ("Ste Sauveur, QC", "QC", "Saint-Sauveur"), ("Ancienne-Lorette, QC", "QC", "L'Ancienne-Lorette"),
                                    ("Asbestos, QC", "QC", "Val-des-Sources"), ("Grand Manan Island, NB", "NB", "Grand Manan"),
                                    ("Rankin Inlet, Nunavut", "NU", "Rankin Inlet"), ("Tsuut'ina, AB", "AB", "Tsuut'ina"),
                                    ("100 Mile House, British Columbia", "BC", "100 Mile House"), ("Sauble Beach, ON", "ON", "Sauble Beach")):
            self.assertEqual(resolve("x", written, ""), ({code: [town]}, False))
        for unclear in ("St-Augustin, QC", "St-Nowhere, QC", "St-Jean, QC"):
            self.assertEqual(resolve("x", unclear, ""), ({"QC": []}, False))
        self.assertEqual(resolve("x", "Calgary or Edmonton, AB", "")[0], {"AB": ["Calgary", "Edmonton"]})

    def test_town_then_building(self):
        self.assertEqual(resolve("keyera", "Calgary Suncor Building", "")[0], {"AB": ["Calgary"]})
        self.assertEqual(resolve("keyera", "South Cheecham", "")[0], {"AB": []})
        self.assertEqual(resolve("aer", "Edmonton Regional Office; Fort McMurray", "")[0], {"AB": ["Edmonton", "Fort McMurray"]})
        self.assertEqual(resolve("unknown", "Calgary Suncor Building", "")[0], {})

    def test_first_town_of_several_and_campuses(self):
        self.assertEqual(resolve("cmhc", "Ottawa +5 more…", "")[0], {"ON": ["Ottawa"]})
        self.assertEqual(resolve("pcl", "Halifax, Nova Scotia, CA +2 more…", "")[0], {"NS": ["Halifax"]})
        self.assertEqual(resolve("seneca", "Newnham Campus", "")[0], {"ON": ["Toronto"]})

    def test_large_towns_that_share_a_name(self):
        for place, expected in {"Burnaby (North Road)": {"BC": ["Burnaby"]}, "Sherbrooke": {"QC": ["Sherbrooke"]},
                                "Burlington, NL": {"NL": ["Burlington"]}, "Milton, Nova Scotia": {"NS": ["Milton"]},
                                "Rocky View, CA-AB, Canada": {"AB": ["Rocky View County"]}, "Mount Royal, QC": {"QC": ["Mont-Royal"]}}.items():
            self.assertEqual(resolve("example", place, "")[0], expected, place)

    def test_other_ways_to_write_a_place(self):
        for place, expected in {"LTC - Medex (Baseline Rd.) 1865 Baseline Road Ottawa , ON": {"ON": ["Ottawa"]},
                                "850 4th Street East Owen Sound, Ontario": {"ON": ["Owen Sound"]},
                                "100 King Street West, ON": {"ON": []},
                                "CAN - Winnipeg MB Gamble Pl": {"MB": ["Winnipeg"]}, "Toronto Canada": {"ON": ["Toronto"]},
                                "Canada-Toronto; Canada-Remote": {"ON": ["Toronto"]}, "Canada": {},
                                "Sherbrooke, CA-Quebec, Canada": {"QC": ["Sherbrooke"]},
                                "Calgary Office": {"AB": ["Calgary"]}, "Montreal HQ, QC": {"QC": ["Montréal"]},
                                "Langley Township, BC": {"BC": ["Langley"]}, "Field Office": {}, "Home Office": {}, "LONDON OFFICE": {},
                                "Paradise, Newfoundland": {"NL": ["Paradise"]}}.items():
            self.assertEqual(resolve("example", place, "")[0], expected, place)

    def test_french_province_names_and_where_a_role_is_onsite(self):                    # UniFirst and Esri Canada, 2026-12-24
        for place, expected in {"Duncan, Colombie-Britannique": {"BC": ["Duncan"]}, "Sydney, Nouvelle-Écosse": {"NS": ["Sydney"]}}.items():
            self.assertEqual(resolve("example", place, "")[0], expected, place)
        for text in ("This role is onsite in Kingston, Ontario.", "This role will be hybrid in Kingston, Ontario",
                     "La ou le titulaire du poste travaillera à Kingston, Ontario."):
            self.assertEqual(resolve("example", "", text)[0], {"ON": ["Kingston"]}, text)

    def test_cached_detail_survives_summary(self):
        source = dict(id="sample", company="Example", url="https://example.org")
        rows = [dict(url=source["url"] + "/1", title="Program Officer", location="2 Locations")]
        with tempfile.TemporaryDirectory() as root:
            save(source, root, rows, read=lambda row: dict(text="Posting", location="Calgary; Edmonton"))
            save(source, root, rows, read=lambda row: self.fail("cached detail should be reused"))
            data = json.loads((Path(root) / "raw/sample/postings.json").read_text(encoding="utf-8"))
            self.assertEqual(data["postings"][0]["structured"]["location"], "Calgary; Edmonton")
