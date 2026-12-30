"""Work sites, ambiguous location counts and the detail-page cache."""
import gzip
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
        self.assertEqual(resolve("rogers", "Calgary, AB, CA +1 more…", text), ({"BC": ["Vancouver"]}, "more"))
        self.assertEqual(resolve("rogers", "", text.splitlines()[0])[0], {})
        self.assertEqual(resolve("edmonton", "Edmonton, AB", "Work Location: Remote across Canada"), ({}, "remote"))
        self.assertEqual(resolve("x", "", "", "https://example.org/job/Rogers/", "Advisor (Rogers)")[0], {})
        self.assertEqual(resolve("x", "Calgary", text + "\nAdditional locations: Edmonton, AB")[0],
                         {"BC": ["Vancouver"], "AB": ["Edmonton"]})

    def test_all_twenty_towns_from_one_posting(self):
        towns = ["Wetaskiwin", "Edmonton", "Calgary", "Camrose", "Leduc", "Red Deer", "Lethbridge",
                 "Medicine Hat", "Grande Prairie", "St. Albert", "Sherwood Park", "Airdrie", "Banff",
                 "Canmore", "Cold Lake", "Brooks", "Lacombe", "Okotoks", "Beaumont", "Fort McMurray"]
        text = "Work locations:\n" + "\n".join(f"{n}. {town}, Alberta" for n, town in enumerate(towns, 1))
        text += "\nSalary Range\n$50,000\nHead office: Toronto, ON\nMailing address: Ottawa, ON"
        self.assertEqual(resolve("example", "20 Locations", text), ({"AB": towns}, ""))

    def test_mixed_locations_keep_the_named_towns(self):
        for other in ("Other locations across Alberta", "Northern Alberta", "surrounding communities"):
            text = f"Locations: Wetaskiwin, AB\nEdmonton, Alberta\n• Calgary, AB\n• {other}"
            self.assertEqual(resolve("example", "Wetaskiwin, AB", text),
                             ({"AB": ["Wetaskiwin", "Edmonton", "Calgary"]}, "more"))
        self.assertEqual(resolve("example", "Wetaskiwin, AB; Edmonton, AB; Other locations across Alberta", ""),
                         ({"AB": ["Wetaskiwin", "Edmonton"]}, "more"))
        for region in ("Alberta", "Various locations", "Greater Toronto Area"):
            places, unsure = resolve("example", f"Wetaskiwin, AB; Edmonton, AB; {region}", "")
            self.assertEqual(places["AB"], ["Wetaskiwin", "Edmonton"])
            self.assertTrue(unsure)
        text = "Work locations: Wetaskiwin, AB and Edmonton, AB. Our head office is in Toronto, ON."
        self.assertEqual(resolve("example", "2 Locations", text), ({"AB": ["Wetaskiwin", "Edmonton"]}, ""))

    def test_employer_lists_and_unrelated_places(self):
        text = "Location(s)\nCalgary - Alberta - Canada\nEdmonton - Alberta - Canada\nVancouver - British Columbia - Canada"
        self.assertEqual(resolve("example", "Multiple Locations", text),
                         ({"AB": ["Calgary", "Edmonton"], "BC": ["Vancouver"]}, ""))
        text = "Location\nBurnaby, British Columbia\nMontréal, Québec\nEdmonton, Alberta\nSalary Range\nToronto, ON"
        self.assertEqual(resolve("example", "Various Locations", text),
                         ({"BC": ["Burnaby"], "QC": ["Montréal"], "AB": ["Edmonton"]}, ""))
        self.assertEqual(resolve("example", "Multiple Locations", "Address: Toronto, Ontario\nTravel to Edmonton, AB"),
                         ({}, "several"))
        self.assertEqual(resolve("example", "Ottawa +2 more", "Work location: Ottawa; Toronto, ON"),
                         ({"ON": ["Ottawa", "Toronto"]}, "more"))
        self.assertEqual(resolve("example", "2+ Locations", "Work locations: Edmonton; Calgary, AB"),
                         ({"AB": ["Edmonton", "Calgary"]}, "more"))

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
                         (sites, ""))

    def test_province_pairs(self):
        self.assertEqual(resolve("gcjobs", "Ottawa (Ontario), Gatineau (Québec)", "")[0],
                         {"ON": ["Ottawa"], "QC": ["Gatineau"]})
        self.assertEqual(resolve("bank", "2 Locations", "Work Location:\nToronto, Ontario; Vancouver, BC"),
                         ({"ON": ["Toronto"], "BC": ["Vancouver"]}, ""))

    def test_unconfirmed_and_addresses(self):
        self.assertEqual(resolve("bank", "18 Locations", "Our head office is located in Toronto."), ({}, "several"))
        self.assertEqual(resolve("gcjobs", "Various Locations in Alberta",
                                 "Preference for jobs located in Nunavut or Yukon."), ({"AB": []}, "several:AB"))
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
                                    ("Chicoutimi Nord, QC", "QC", "Saguenay"), ("Ste-Foy, QC", "QC", "Sainte-Foy"),
                                    ("St. Albert, AB", "AB", "St. Albert"), ("St Catharines, ON", "ON", "St. Catharines"),
                                    ("Sault Ste. Marie, ON", "ON", "Sault Ste. Marie"), ("Baie St-Paul, QC", "QC", "Baie-Saint-Paul"),
                                    ("Ste Sauveur, QC", "QC", "Saint-Sauveur"), ("Ancienne-Lorette, QC", "QC", "L'Ancienne-Lorette"),
                                    ("Asbestos, QC", "QC", "Val-des-Sources"), ("Grand Manan Island, NB", "NB", "Grand Manan"),
                                    ("Rankin Inlet, Nunavut", "NU", "Rankin Inlet"), ("Tsuut'ina, AB", "AB", "Tsuut'ina"),
                                    ("100 Mile House, British Columbia", "BC", "100 Mile House"), ("Sauble Beach, ON", "ON", "Sauble Beach")):
            self.assertEqual(resolve("x", written, ""), ({code: [town]}, ""))
        for unclear in ("St-Augustin, QC", "St-Nowhere, QC", "St-Jean, QC"):
            self.assertEqual(resolve("x", unclear, ""), ({"QC": []}, "town:QC"))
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


class HiringMap(unittest.TestCase):
    """The wrong pins found on the hiring map on 2026-12-29, each with the words its posting used."""

    def places(self, expected, location, text="", title="", source="example", url=""):
        with self.subTest(location=location, title=title, text=text[:60]):
            self.assertEqual(resolve(source, location, text, url, title), expected)

    def test_a_town_beats_a_neighbourhood_with_the_same_name(self):
        from pipeline.gazetteer import km, likeliest, named
        with gzip.open(Path(__file__).parent.parent / "ui/towns.gz", "rt", encoding="utf-8") as file:
            pins = json.load(file)
        for name, code, lat, lon in (("Bellevue", "AB", 49.58, -114.37), ("Fairview", "AB", 56.07, -118.39), ("Maple", "ON", 43.86, -79.51),
                                     ("Saint-Lambert", "QC", 45.50, -73.51), ("Borden", "ON", 44.28, -79.91), ("Hart", "SK", 49.2, -105.7),
                                     ("York", "ON", 43.69, -79.48), ("Saint-Jean-Baptiste", "QC", 45.52, -73.12)):
            with self.subTest(name=name, code=code):
                self.assertLess(km(likeliest(named(name, code)).at, (lat, lon)), 15)
                self.assertLess(km(pins[f"{code}|{name}"], (lat, lon)), 15)              # the map and the distance search use the same one
        for name in ("Prince Rupert", "York", "Granville"):                               # Edmonton neighbourhoods, never towns of their own
            self.assertNotIn(f"AB|{name}", pins)
            self.places(({"AB": ["Edmonton"]}, ""), f"{name}, Edmonton, AB")
        self.places(({"BC": ["Prince Rupert"]}, ""), "Prince Rupert, BC")

    def test_namesakes_stay_apart(self):
        from pipeline.gazetteer import SPOTS
        labels = [(s.code, s.name) for found in SPOTS.values() for spots in found.values() for s in spots]
        self.assertEqual(len(labels), len(set(labels)))
        self.assertGreater(sum(name.startswith("Saint-Lambert") for _, name in labels), 1)

    def test_the_other_towns_of_a_list_choose_between_namesakes(self):
        self.places(({"ON": ["Kingston", "Sydenham (near Amherstview)", "Napanee"]}, ""), "Kingston, Ontario; Sydenham, Ontario; Napanee, Ontario")
        self.places(({"ON": ["Owen Sound", "Sydenham"]}, ""), "Owen Sound, ON; Sydenham, ON")

    def test_ordinary_words_are_not_towns(self):
        text = "FlexWork offers eligible employees the option to work from home on Wednesdays and Fridays."
        self.places(({"AB": ["Edmonton"]}, ""), "Edmonton, AB, CAN", text)
        self.places(({}, "none"), "", text)
        self.places(({"BC": ["Cranbrook"]}, ""), "Cranbrook, British Columbia", title="Respiratory Therapist | Acute & HART")
        for title in ("Nurse, Rivers Unit", "Advisor (Wilkinson)", "Clerk - Valley", "Research Assistant, University", "Counsellor (Horizon)"):
            self.assertEqual(resolve("example", "", "You will work in University Affairs.", "", title)[0], {}, title)
        self.places(({"MB": ["Rivers"]}, ""), "Rivers, MB")                               # the town itself still counts

    def test_the_province_beside_a_town_decides(self):
        self.places(({"QC": ["Saint-Laurent"]}, ""), "Montreal (St. Laurent)")
        self.places(({"AB": ["Calgary"]}, ""), "Panorama - Calgary AB", title="Delivery Driver")
        self.places(({"BC": ["Vancouver"]}, ""), "Vancouver, BC", title="Host - The Rec Room Granville")
        self.places(({"ON": ["Toronto", "Ottawa"], "AB": ["Calgary"]}, "more"), "Onsite in Toronto, Durham, Peel, York, Ottawa, and Calgary (AB).")

    def test_a_foreign_city_is_never_moved_to_canada(self):
        for city in ("Atlanta", "Denver", "Greenville", "Arlington", "Houston", "Boston", "Nashville", "Miami"):
            for location in (city, f"{city}, GA, USA", f"{city}, United States"):
                self.assertEqual(resolve("example", location, "")[0], {}, location)
        self.places(({"ON": ["Markham"]}, ""), "Markham; Greenville; Atlanta; Schenectady; Stafford")
        self.places(({"AB": ["Calgary"]}, ""), "Calgary, Alberta; Houston Office TC Energy Center")
        self.places(({"BC": ["Houston"]}, ""), "Houston, BC")

    def test_other_towns_in_the_text_are_not_the_work_site(self):
        for text in ("Our head office is in Winnipeg, MB.", "We have offices in Calgary, Regina and Halifax.", "You will travel to Ottawa, ON.",
                     "Our clients are in Edmonton, Alberta.", "Founded in Hamilton, Ontario in 1912."):
            self.places(({"ON": ["Toronto"]}, ""), "Toronto, ON", text)
            self.assertEqual(resolve("example", "", text)[0], {}, text)
        self.places(({"MB": ["Winnipeg"]}, ""), "Winnipeg, MB", "Locations: Winnipeg, MB; Rankin Inlet, NU; Thompson, MB", source="keewatinair")
        text = "You may work from any of the following locations: Winnipeg, MB; Toronto (North York), ON; Calgary, AB."      # Wawanesa: real choices
        self.places(({"ON": ["North York"], "MB": ["Winnipeg"], "AB": ["Calgary"]}, ""), "Toronto, ON (Hybrid), CA", text)
        self.places(({"ON": ["Thunder Bay"]}, ""), "Mobert, ON", "Position Location: Thunder Bay with travel to Mobert")

    def test_one_work_site_is_one_place(self):
        self.places(({"AB": ["Calgary"]}, ""), "Calgary (Sunridge)")
        self.places(({"AB": ["Edmonton"]}, ""), "South Edmonton Common, Edmonton, AB, CAN")
        for district in ("North York", "Scarborough", "Etobicoke"):
            self.places(({"ON": [district]}, ""), f"{district}, ON")
        self.places(({"QC": ["Saint-Bruno-de-Montarville"]}, ""), "St-Bruno, QC")
        self.places(({"ON": ["Sudbury"]}, ""), "Greater Sudbury, ON")

    def test_a_job_without_a_named_town_is_not_guessed(self):
        for location, code, why in (("Across Alberta", "AB", "several"), ("Various locations, Ontario", "ON", "several"), ("Alberta", "AB", "province"),
                                    ("Quebec, Canada", "QC", "province"), ("Partout au Québec", "QC", "several")):
            self.places(({code: []}, f"{why}:{code}"), location)
        for location, why in (("2 Locations", "several"), ("Multiple Locations", "several"), ("Canada", "country"), ("", "none"), ("AgeCare Woodhaven", "town")):
            self.places(({}, why), location)
        self.places(({"AB": ["Calgary"]}, "more"), "Calgary, AB +2 more…")

    def test_a_remote_job_has_no_pin_without_a_required_site(self):
        self.places(({}, "remote"), "Remote")
        self.places(({"ON": []}, "remote:ON"), "Remote - Ontario")
        self.places(({"ON": []}, "remote:ON"), "Markham; Remote", "This is a remote position.")
        self.places(({"ON": ["Toronto"]}, ""), "Toronto, ON", "We are a remote-friendly team.")
        self.places(({"ON": ["Armstrong"]}, ""), "Armstrong, ON", "Position Location: Armstrong, ON (this position is not remote)")
        self.places(({}, "remote"), "Canada", "Work from anywhere in the world.")

    def test_a_building_counts_only_when_the_employer_confirms_its_town(self):
        self.assertEqual(resolve("example", "Boundary Trails Health Centre", "")[0], {})
        self.places(({"ON": ["Thornhill"]}, ""), "WAHA-ON, ON, CA, L3T 7P9", source="caaclubgroup")

    def test_french_postings(self):
        text = "Lieu principal : Toronto, ON\nEmplacements additionnels : Toronto, ON; Calgary, AB; Montréal, QC; ville de Québec, QC\nNotre raison d'être"
        self.places(({"ON": ["Toronto"], "AB": ["Calgary"], "QC": ["Montréal", "Québec"]}, ""), "Toronto, ON, CA, M5H 0A9", text)
        self.places(({"QC": ["Montmagny", "Saint-Jean-Port-Joli"]}, ""), "Montmagny", "Ports d’attaches : Montmagny, Saint-Jean-Port-Joli", source="sqchaudiere")
        self.places(({"QC": ["Granby"]}, ""), "Mississauga, Ontario", "Lieu : Granby (Québec)")
        self.places(({"QC": ["Trois-Rivières"]}, ""), "Trois-Rivieres, QC", "Emplacement principal: Canada | QC | Trois-Rivieres")
        self.places(({"QC": ["Laval"]}, ""), "", "Ce poste est basé à Laval, au Québec. Notre siège social est à Toronto.")

    def test_lists_of_choices(self):
        text = ("We are offering new graduate jobs in the following locations and more:\nNew Brunswick: Fredericton, Moncton\n"
                "Nova Scotia: Amherst, Halifax\nAbout us: we have clinics in Toronto")
        self.places(({"NS": ["Halifax", "Amherst"], "NB": ["Fredericton", "Moncton"]}, "more"), "Halifax, NS", text)
        self.places(({"BC": ["Burnaby", "Victoria"]}, ""), "Burnaby, BC", "We are recruiting for a technician to join our Burnaby or Victoria office.")
        self.places(({"BC": ["Stewart"]}, ""), "Terrace", "Position: 2nd Cook\nUnit: Ascot in Stewart, BC\nPoint of Hire Location: Terrace, BC", source="sodexo")
