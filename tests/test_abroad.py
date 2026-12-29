"""Jobs outside Canada stay off the board (pipeline/abroad.py), and Workday's Canada filter is checked (workday.py)."""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from pipeline.abroad import FOREIGN, abroad, places_here
from pipeline.fetch import FetchError
from pipeline.normalize import normalize_all
from pipeline.sources import workday

CANADA = "a30a87ed25634629aa6c3958aa2b91ea"


class PlaceTest(unittest.TestCase):
    def test_a_job_open_here_and_abroad_shows_its_places_here(self):
        for place, shown in (("Bellevue, WA, United States; Chicago, Illinois, United States; Toronto, ON, Canada", "Toronto, ON, Canada"),
                             ("Edmonton, AB, CAN; Calgary, AB, CAN; Houston, TX, USA", "Edmonton, AB, CAN; Calgary, AB, CAN"),
                             ("Ottawa, Canada or Bethesda, US", "Ottawa, Canada"), ("Mobile Area, AL; Mirabel", "Mirabel"),
                             ("Vaughan Distribution Centre; Georgetown, ON; Milwaukee, WI", "Vaughan Distribution Centre; Georgetown, ON")):
            self.assertEqual(places_here(place), shown)
        for same in ("Remote (United States | Canada)", "40, rue Elm, Sudbury (MT); Val Caron", "London; Paris", "Halifax, NS", "Reno, NV", "", None,
                     "Toronto, ON, Canada; Reno, NV +20 more"):
            self.assertEqual(places_here(same), same)

    def test_clearly_abroad(self):
        for p in ("Shanghai, China Mainland", "Rottendorf, Germany", "Beaverton, Oregon", "Chicago, IL; New York, NY", "Park City, UT",
                  "Mercedes, TX, US, 78570", "Marratxi, Baleares, ES, 7141", "Houston, TX, USA", "Welwyn, Hertfordshire, United Kingdom",
                  "United States", "Hong Kong Science Park, HK", "Remote - United States", "Karnataka, India", "Fremont, CA",
                  "BENGALURU, IN-KA", "Cologne, DE-NW", "Remote US", "US Remote", "DE", "Remote USA; Austin, TX",
                  "Cheadle, Greater Manchester", "Birmingham, West Midlands", "Omdurman, Khartoum", "Aden, Aden Governorate"):
            self.assertTrue(abroad(p), p)

    def test_canadian_or_not_said(self):
        for p in ("London, ON", "London, Ontario, Canada", "London", "Paris, ON", "Toronto; New York, NY", "Chicago, IL; Calgary, AB",
                  "Hoboken, NJ, US, 07030 +20 more…", "2 Locations", "Remote", "Remote - Canada", "Toronto, CA", "Vancouver", "Waterloo, CA", "Laval, CA-QC", "CA", "QC", "Remote Canada", "US/Canada - Remote", "Remote US or Canada", "Canada Remote",
                  "VAUGHAN DC - 7275", "Belo Horizonte, Minas Gerais, CA", "Dieppe, Nouveau-Brunswick, CA, E1A 7Y7", "Tsawwassen, B.C",
                  "New York; London; Toronto", "Toronto, New York", "Windsor, Ont", "00000 Canadian Headquarters", "St. John's, NL",
                  "Charlottetown, PE", "Manchester", "Birmingham", "", None):
            self.assertFalse(abroad(p), p)

    def test_every_canadian_town_stays(self):
        from pipeline.locations import CITIES, PROVINCES, key
        for towns in CITIES.values():
            for code, name in towns.items():
                # hamlets such as Wyoming, Ontario: with the province they stay, the word alone means the state or country
                bare = () if key(name) in FOREIGN else (name,)
                for p in (*bare, f"{name}, {code}", f"{name}, {PROVINCES[code]}", f"{name}, {PROVINCES[code]}, Canada", f"{name} ({code})"):
                    self.assertFalse(abroad(p), p)


class CountryFirstTest(unittest.TestCase):
    """Merck, Cenovus and CIBC write the country first or as three letters: 269 jobs abroad were on the board on 2026-12-22."""
    def test_abroad(self):
        for place in ("USA - New Jersey - Rahway", "IND - Maharashtra - Mumbai (WeWork)", "US-OH-Lima; US-OH-Columbus", "London, GBR",
                      "Las Vegas", "Dahisar, Mumbai", "Texas - Austin", "United Kingdom - London", "Antwerp, Antwerp, BE, 2600"):
            self.assertTrue(abroad(place), place)

    def test_still_here(self):
        for place in ("CAN - Quebec - Kirkland", "CA-AB-Calgary", "CTG - Innisfill", "LTC - Arbour Heights", "Scotland, ON", "USA - Ohio - Lima; Calgary, AB",
                      "Jordan, ON", "MUHC-GLEN", "Vancouver", "London", "Sydney"):
            self.assertFalse(abroad(place), place)


class BoardTest(unittest.TestCase):
    def test_left_out_of_the_job_list_but_kept_in_the_raw_file(self):
        def posting(n, place):
            url = f"https://example.org/job/{n}"
            return {"canonical_url": url, "source_job_id": str(n), "title": f"Job {n}", "section": None, "company": "Example",
                    "posting_url": url, "listing_url": "https://example.org/", "application_url": None,
                    "first_seen": "2026-12-22T00:00:00+00:00", "last_seen": "2026-12-22T00:00:00+00:00", "listed_now": True,
                    "document_text": "Work " * 60, "document_sha256": "x", "document_pages": None,
                    "document_fetched_at": "2026-12-22T00:00:00+00:00", "retrieval_error": None,
                    "structured": {"title": f"Job {n}", "location": place}, "listing_row": {}}
        with tempfile.TemporaryDirectory() as d:
            raw = Path(d) / "raw" / "example"
            raw.mkdir(parents=True)
            (raw / "postings.json").write_text(json.dumps({"source_id": "example", "company": "Example", "postings": [
                posting(1, "Shanghai, China Mainland"), posting(2, "Toronto, Ontario")]}))
            res = normalize_all(Path(d), [{"id": "example", "company": "Example", "url": "https://example.org/", "adapter": "x"}])
            self.assertEqual((res.total, res.abroad, res.rejected), (1, {"example": 1}, []))
            self.assertEqual(len(json.loads((raw / "postings.json").read_text())["postings"]), 2)


class FilterTest(unittest.TestCase):
    """A made-up Workday site that calls its Country box "Location_Country" and lists two jobs abroad for each one in Canada."""
    SOURCE = {"id": "x", "company": "X", "adapter": "workday", "url": "https://x.wd1.myworkdayjobs.com/s", "host": "x.wd1.myworkdayjobs.com",
              "tenant": "x", "site": "s", "applied_facets": {"locationCountry": [CANADA]}}

    def run_with(self, unknown_name, box="Location_Country", listed=("Shanghai, China Mainland", "Beaverton, Oregon", "Toronto, Canada"), source=None):
        asked = []
        facets = [{"facetParameter": "locationMainGroup", "values": [{"facetParameter": box, "values": [
            {"descriptor": "Canada", "id": CANADA, "count": 1}, {"descriptor": "China", "id": "b" * 32, "count": 2}]}]}]

        def post(url, payload, **kw):
            asked.append(payload["appliedFacets"])
            places = list(listed)
            if payload["appliedFacets"] and list(payload["appliedFacets"]) != ["Location_Country"]:
                if unknown_name == 400:
                    raise FetchError("HTTP 400", status=400)
            elif payload["appliedFacets"]:
                places = places[2:]
            jobs = [{"title": f"Job {p}", "externalPath": f"/job/x/{i}_R-{i}{len(p)}", "locationsText": p} for i, p in enumerate(places)]
            return SimpleNamespace(body=json.dumps({"total": len(jobs), "jobPostings": jobs, "facets": facets}).encode(), sha256="s")

        def get(url, **kw):
            return SimpleNamespace(body=json.dumps({"jobPostingInfo": {"title": "Job", "jobDescription": "<p>Work</p>",
                                                                       "location": "Toronto, Canada"}}).encode(), sha256="s", final_url=url)
        with tempfile.TemporaryDirectory() as d:
            res = workday.fetch_source(source or self.SOURCE, Path(d), fetch_fn=get, robots_fn=lambda u: True, sleep=lambda s: None, post_fn=post)
        return res, asked

    def test_wrong_filter_name_is_put_right(self):
        for answer in ("every job", 400):
            res, asked = self.run_with(answer)
            self.assertTrue(res.ok, res.message)
            self.assertEqual([p["structured"]["location"] for p in res.postings], ["Toronto, Canada"])
            self.assertEqual(asked[-1], {"Location_Country": [CANADA]})
            self.assertIn("calls the filter Location_Country", res.message)

    def test_places_picked_by_their_name(self):
        """A site without a Country box: its places that begin with "Canad" (Signet's shops, 2026-12-23)."""
        source = {**self.SOURCE, "applied_facets": None, "facet_pattern": {"Location_Country": "^Canad"}}
        res, asked = self.run_with(400, source=source)
        self.assertEqual([p["structured"]["location"] for p in res.postings], ["Toronto, Canada"])
        self.assertEqual(asked, [{}, {"Location_Country": [CANADA]}])
        res, _ = self.run_with(400, source={**source, "facet_pattern": {"Location_Country": "^Norway"}})
        self.assertEqual(res.status, "parse_failed")

    def test_a_filter_that_does_nothing_is_refused(self):
        res, _ = self.run_with("every job", box="locationCountry")
        self.assertEqual(res.status, "parse_failed")
        self.assertIn("outside Canada", res.message)

    def test_also_when_most_of_its_places_are_not_known(self):              # Invesco and Expedia, 2026-12-22: 114 jobs worldwide
        worldwide = ("Downers Grove, Illinois", "Beaverton, Oregon", "Shanghai, China", "Dublin, Leinster", "Henley-on-Thames, Oxfordshire",
                     "Tower 7", "2 Locations", "Building K", "Toronto, Canada")
        res, _ = self.run_with("every job", box="locationCountry", listed=worldwide)
        self.assertEqual(res.status, "parse_failed")


if __name__ == "__main__":
    unittest.main()
