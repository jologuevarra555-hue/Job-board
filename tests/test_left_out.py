"""Postings an employer's "skip_titles" leaves out, its own words for a place ("places"), and jobs abroad."""
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pipeline import cli, locations
from pipeline.abroad import abroad
from pipeline.left_out import left_out
from pipeline.normalize import normalize_all, skipped_place
from pipeline.sources import bamboohr, dayforce, listed_jobs, pdf_list

ROOT = Path(__file__).resolve().parent.parent


def posting(n, title):
    url = f"https://jobs.example.ca/{n}"
    return {"canonical_url": url, "posting_url": url, "listing_url": "https://jobs.example.ca", "source_job_id": str(n),
            "title": title, "listed_now": True, "first_seen": "2026-12-22T08:00:00+00:00",
            "last_seen": "2026-12-22T12:00:00+00:00", "document_text": "Text of the job.",
            "structured": {"location": "Red Deer, AB"}}


class LeftOut(unittest.TestCase):
    SOURCE = {"id": "example", "company": "Example", "url": "https://jobs.example.ca", "adapter": "dayforce",
              "skip_titles": "outreach worker|^general applications?$"}

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.data = Path(self.tmp.name)
        self.file = self.data / "raw" / "example" / "postings.json"
        self.file.parent.mkdir(parents=True)
        self.file.write_text(json.dumps({"source_id": "example", "retrieved_at": "2026-12-22T12:00:00+00:00", "listing_count": 3,
                                         "postings": [posting(1, "Outreach Worker (Casual)"), posting(2, "Cook"),
                                                      posting(3, "General Applications")]}), encoding="utf-8")

    def test_the_pattern(self):
        self.assertTrue(left_out(self.SOURCE, "OUTREACH WORKER"))
        self.assertFalse(left_out(self.SOURCE, "Cook"))
        self.assertFalse(left_out(self.SOURCE, None))
        self.assertFalse(left_out({"id": "x"}, "Outreach Worker"))

    def test_a_copy_saved_before_the_pattern_was_added_is_off_the_board_at_once(self):
        normalize_all(self.data, [self.SOURCE])
        jobs = json.loads((self.data / "normalized" / "jobs.json").read_text(encoding="utf-8"))["jobs"]
        self.assertEqual([j["title"] for j in jobs], ["Cook"])

    def test_the_next_read_does_not_keep_its_text(self):
        rows = [{"url": "https://jobs.example.ca/2", "job_id": "2", "title": "Cook", "text": "Text of the job."},
                {"url": "https://jobs.example.ca/1", "job_id": "1", "title": "Outreach Worker (Casual)", "text": "About one person."}]
        self.assertEqual(listed_jobs.save(self.SOURCE, self.data, rows).status, "ok")
        saved = json.loads(self.file.read_text(encoding="utf-8"))
        self.assertEqual([p["title"] for p in saved["postings"]], ["Cook"])
        self.assertEqual(saved["listing_count"], 1)


class BadAddresses(unittest.TestCase):
    def test_an_old_copy_of_a_closed_job_does_not_fail_the_run(self):      # Circle K: "...-clientèle<hidden space>-ACT"
        source = {"id": "example", "company": "Example", "url": "https://jobs.example.ca", "adapter": "phenom"}
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "data" / "raw" / "example" / "postings.json"
            file.parent.mkdir(parents=True)
            bad = {**posting(1, "Clerk"), "posting_url": "https://jobs.example.ca/clerk\u00a0-ACT", "listed_now": False}
            for listed, code in ((False, 0), (True, 1)):
                file.write_text(json.dumps({"source_id": "example", "retrieved_at": "2026-12-22T12:00:00+00:00", "listing_count": 2,
                                            "postings": [{**bad, "listed_now": listed}, posting(2, "Cook")]}), encoding="utf-8")
                with mock.patch.object(cli, "ROOT", Path(tmp)), mock.patch.object(cli, "load_sources", return_value={"example": source}):
                    self.assertEqual(cli.main(["normalize"]), code)
                rejected = json.loads((Path(tmp) / "data" / "normalized" / "rejected.json").read_text(encoding="utf-8"))
                self.assertEqual([r.get("listed_now", True) for r in rejected], [listed])


    def test_a_job_without_a_name_waits_for_its_page(self):               # Glenmore Christian Academy, 2026-12-28: a dead link
        source = {"id": "example", "company": "Example", "url": "https://jobs.example.ca", "adapter": "pdf_list"}
        unread = {**posting(1, ""), "document_text": None, "retrieval_error": "HTTP 404"}
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "data" / "raw" / "example" / "postings.json"
            file.parent.mkdir(parents=True)
            for job, code in ((unread, 0), ({**unread, "document_text": "The page was read."}, 1), ({**unread, "retrieval_error": None}, 1)):
                file.write_text(json.dumps({"source_id": "example", "retrieved_at": "2026-12-22T12:00:00+00:00", "listing_count": 2,
                                            "postings": [job, posting(2, "Cook")]}), encoding="utf-8")
                with mock.patch.object(cli, "ROOT", Path(tmp)), mock.patch.object(cli, "load_sources", return_value={"example": source}):
                    self.assertEqual(cli.main(["normalize"]), code)
                rejected = json.loads((Path(tmp) / "data" / "normalized" / "rejected.json").read_text(encoding="utf-8"))
                self.assertEqual([r.get("not_read", False) for r in rejected], [code == 0])


class EmptyLists(unittest.TestCase):
    def test_an_empty_list_is_expected_once_every_saved_deadline_has_passed(self):      # Manitoba Liquor & Lotteries, 2026-12-28
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "data" / "raw" / "example" / "postings.json"
            file.parent.mkdir(parents=True)
            job = lambda closing, listed=True: {"listed_now": listed, "structured": {"closing_date": closing}}
            for jobs, there in (([job("2020-01-01")], False), ([job("2020-01-01"), job("2999-01-01")], True), ([job(None)], True),
                                ([job("2999-01-01", False)], False), ([{"listed_now": True}], True)):
                file.write_text(json.dumps({"postings": jobs}), encoding="utf-8")
                self.assertEqual(cli.has_listed_jobs(Path(tmp), {"id": "example"}), there, jobs)

    def test_mbll_says_so_itself(self):
        from pipeline.sources import own_pages
        mbll = cli.load_sources()["mbll"]
        self.assertEqual(own_pages.parse_listing("<body>No jobs at this time. Check back later!</body>", mbll["url"], mbll), [])
        with self.assertRaises(own_pages.ParseError):
            own_pages.parse_listing("<body>One moment, please...</body>", mbll["url"], mbll)


class SkippedPlaces(unittest.TestCase):
    def test_the_employers_own_names_for_places_abroad(self):              # also for jobs saved before the pattern was added
        mine = {"id": "example", "skip_locations": "Cripple Creek|Houston"}
        self.assertTrue(skipped_place(mine, "Cripple Creek & Victor"))
        self.assertTrue(skipped_place(mine, "Houston Office; Cripple Creek & Victor"))
        for place in ("Houston Office; Calgary, AB", "Saskatoon, SK, Canada", "2 Locations", "", None):
            self.assertFalse(skipped_place(mine, place), place)
        self.assertFalse(skipped_place({"id": "example"}, "Houston Office"))

    def test_nike_shows_only_places_that_name_canada(self):
        entry = next(s for s in json.loads((ROOT / "sources.json").read_text(encoding="utf-8"))["sources"] if s["id"] == "nike")
        for place in ("Montreal, Quebec", "Mirabel, Canada", "Rocky View, Canada", "London, Ontario"):
            self.assertFalse(skipped_place(entry, place), place)
        for place in ("NFS VALMONTONE", "Oxford Street, London", "Melbourne, Victoria", "CFS CN BEIJING BADALING"):
            self.assertTrue(skipped_place(entry, place), place)


class TalentPools(unittest.TestCase):
    """"skip_talent_pools": ads that collect resumes for later are shown only when they name a job (the owner, 2026-12-31)."""
    ON = {"id": "example", "skip_talent_pools": True}

    def test_a_resume_ad_that_names_no_job(self):
        for title in ("General Application", "General Applicants", "General Interest Application", "Talent Pool", "Open Talent Pool", "Join our Talent Community", "Future Opportunities",
                      "Spontaneous Application", "Candidatures spontanées Demande nº 3", "Banque de candidatures", "Expression of Interest", "General Application - Vancouver",
                      "Communauté des talents étudiants : occasions futures"):
            self.assertTrue(left_out(self.ON, title), title)
            self.assertFalse(left_out({"id": "example"}, title), title)
            self.assertFalse(left_out({"id": "walmart", "skip_talent_pools": False}, title), title)      # a major employer

    def test_a_resume_ad_that_names_its_job_is_shown(self):
        for title in ("Program Manager, Procurement (Contract) Talent Pool", "Millwright | Talent Pool", "Sales Associate (Rimouski) - Talent Pipeline", "Baker (candidate pool)",
                      "Lease Analyst - Future Opportunities", "Technician (For Future Consideration)", "Moniteur - Bassin de candidatures HIVER", "General Application - Warehouse",
                      "Technicienne (Banque de candidatures – Saison 2027)", "Expression of Interest: E&I Engineers", "Delivery Drivers | Join Our Talent Community | Dartmouth",
                      "Technicien/Inspecteur - Géotechnique (Expression d'intérêt)"):
            self.assertFalse(left_out(self.ON, title), title)

    def test_openings_with_similar_words_stay(self):
        for title in ("Pipeline Technician", "Experienced Pipeline TD", "OWENS Landing is looking for a HOST to join our team!", "Coordinator, Talent Pool",
                      "Talent Community Manager", "Talent Acquisition Partner", "Building Future Leaders Program - Production Supervisor", "General Application Developer",
                      "Futur policier | Sécurité", "Security Guard - GTA Floater Pool", "Casual Labour Pool", "Facility/Pool Maintenance",
                      "Senior Advisor, Workforce of the Future – Future Skills", "Manager, Futures Operations", "Conseiller, Acquisition de talents", "Paid Internship, Summer 2027", None):
            self.assertFalse(left_out(self.ON, title), title)

    def test_works_together_with_skip_titles(self):
        both = {**self.ON, "skip_titles": "dream big"}
        self.assertTrue(left_out(both, "Do you dream big?") and left_out(both, "General Application"))
        self.assertFalse(left_out(both, "Cook - Talent Pool"))
        self.assertFalse(left_out(both, "Cook"))


class Places(unittest.TestCase):
    def setUp(self):
        for name in ("PLACES", "LOCAL", "REGIONAL"):
            patch = mock.patch.dict(getattr(locations, name))
            patch.start()
            self.addCleanup(patch.stop)
        locations.add_homes([{"id": "humane", "home": "Kitchener ON", "places": {"Stratford Centre": "Stratford, ON"}},
                             {"id": "autism", "home": "ON", "places": {"Peel/Dufferin": "Brampton, ON; Orangeville, ON"}}])

    def test_several_places_in_the_employers_own_words(self):
        self.assertEqual(locations.resolve("humane", "Stratford Centre; Guelph, ON", "")[0], {"ON": ["Stratford", "Guelph"]})

    def test_words_in_the_title_of_a_job_without_a_place(self):
        self.assertEqual(locations.resolve("humane", "", "", title="Host (Stratford Centre)")[0], {"ON": ["Stratford"]})
        self.assertEqual(locations.resolve("humane", "", "", title="Chief Executive Officer")[0], {"ON": ["Kitchener"]})

    def test_words_that_are_the_whole_place(self):
        self.assertEqual(locations.resolve("autism", "Peel/Dufferin", "Location: Peel/Dufferin\nThe job.")[0],
                         {"ON": ["Brampton", "Orangeville"]})
        self.assertEqual(locations.resolve("autism", "Georgina", "")[0], {"ON": ["Georgina"]})


class ProvinceFirst(unittest.TestCase):
    def test_medavie_writes_the_province_before_the_town(self):
        for said, towns in (("NS Truro", {"NS": ["Truro"]}), ("NS Telehealth Dartmouth; NS Telehealth MCC Dartmouth", {"NS": ["Dartmouth"]}),
                            ("PE Summerside", {"PE": ["Summerside"]}), ("ON St. Thomas", {"ON": ["St. Thomas"]}),
                            ("MBC NB Head Office Moncton; Ontario, Canada", {"NB": ["Moncton"], "ON": []})):
            self.assertEqual(locations.resolve("", said, "")[0], towns, said)

    def test_a_hyphen_between_them(self):                                 # Bayshore, Dollar Tree
        for said, towns in (("ON-Markham", {"ON": ["Markham"]}), ("ON-Niagara Falls", {"ON": ["Niagara Falls"]})):
            self.assertEqual(locations.resolve("", said, "")[0], towns, said)

    def test_other_places_stay_as_they_are(self):
        for said in ("ON-Something Unknown", "Truro, NS", "ON", "ON, CA", "NS Something Unknown", "Toronto, ON; Ottawa, ON", "QC Montréal, QC", ""):
            self.assertEqual(locations.province_first(said), said)


class DocumentPlace(unittest.TestCase):
    def test_the_labels_after_a_location_are_not_part_of_it(self):         # Elizabeth Fry Society of Greater Vancouver
        patch = mock.patch.dict(locations.REGIONAL, {"efry": "BC"})
        patch.start()
        self.addCleanup(patch.stop)
        for line in ("Location: Abbotsford Hourly Rate: $25.15 - $27.15", "Location: Abbotsford Rate Range: $34.84",
                     "  Location: Abbotsford Pay Rate: $29.43", "Location: Abbotsford"):
            self.assertEqual(pdf_list._town(f"Support Worker\n{line}\nThe job.", "efry"), "Abbotsford", line)
            self.assertEqual(pdf_list._town(f"Support Worker\n{line}\nThe job."), "Abbotsford", line)     # the large one, not Québec's
            line = line.replace("Abbotsford", "Woodstock")                                     # in Ontario, New Brunswick and Newfoundland
            self.assertIsNone(pdf_list._town(f"Support Worker\n{line}\nThe job."), line)
        self.assertIsNone(pdf_list._town("Support Worker\nLocation: In person\nThe job.", "efry"))


class DayforceLanguage(unittest.TestCase):
    def test_links_in_the_boards_own_language_count(self):
        page = "".join(f'<a href="{h}">Cook</a>' for h in (
            "/en-US/acces/CANDIDATEPORTAL/jobs/1", "/en-CA/acces/CANDIDATEPORTAL/jobs/2", "/acces/CANDIDATEPORTAL/jobs/3",
            "/en-CA/acces/CANDIDATEPORTAL/jobs/1", "/en-CA/other/CANDIDATEPORTAL/jobs/4", "/en-CA/acces/INTERNAL/jobs/5",
            "https://example.com/en-CA/acces/CANDIDATEPORTAL/jobs/6", "/en-CA/acces/CANDIDATEPORTAL/jobs/7/apply"))
        rows = dayforce.parse_list([page], "https://jobs.dayforcehcm.com/en-US/acces/CANDIDATEPORTAL/jobs")
        self.assertEqual([r["url"] for r in rows], ["https://jobs.dayforcehcm.com/en-US/acces/CANDIDATEPORTAL/jobs/1",
                                                    "https://jobs.dayforcehcm.com/en-CA/acces/CANDIDATEPORTAL/jobs/2",
                                                    "https://jobs.dayforcehcm.com/acces/CANDIDATEPORTAL/jobs/3"])


class Abroad(unittest.TestCase):
    def test_countries(self):
        for place in ("Juba, South Sudan", "Kampala, Central Region, Uganda"):
            self.assertTrue(abroad(place), place)
        for place in ("Togo, SK", "Togo", "Ottawa, Ontario"):               # Togo is a village in Saskatchewan too
            self.assertFalse(abroad(place), place)

    def test_bamboohr_names_a_country_only_when_it_is_not_canada(self):
        self.assertEqual(bamboohr._place({"city": "Kampala", "state": "Central Region", "addressCountry": "Uganda"}),
                         "Kampala, Central Region, Uganda")
        self.assertEqual(bamboohr._place({"city": "Ottawa", "state": "Ontario", "addressCountry": "Canada"}), "Ottawa, Ontario")
        self.assertEqual(bamboohr._place({"city": "Ottawa", "state": "Ontario"}), "Ottawa, Ontario")
        self.assertIsNone(bamboohr._place({"city": None, "state": None, "country": None}))

    def test_the_patterns_of_every_employer_can_be_read(self):
        """A list instead of a pattern, or a slip in one, would only show up when that employer is collected."""
        names = ("skip_titles", "skip_links", "skip_text", "skip_rows", "skip_locations", "job_path", "job_pattern", "doc_path",
                 "title_pattern", "title_prefix", "title_suffix", "place_pattern", "salary_pattern", "job_id_pattern")
        for source in json.loads((ROOT / "sources.json").read_text(encoding="utf-8"))["sources"]:
            for name in names:
                if name in source:
                    with self.subTest(employer=source["id"], setting=name):
                        self.assertIsInstance(source[name], str)
                        re.compile(source[name] if name not in ("title_prefix", "title_suffix") else f"(?:{source[name]})")


if __name__ == "__main__":
    unittest.main()
