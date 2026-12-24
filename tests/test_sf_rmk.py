"""pipeline/sources/sf_rmk.py: SuccessFactors careers sites, checked on the Government of Alberta's saved pages (same layout)."""
import unittest
from pathlib import Path

from pipeline.sources import sf_rmk
from pipeline.sources.listed_jobs import ParseError

FX = Path(__file__).resolve().parent / "fixtures"


class SfRmk(unittest.TestCase):
    def test_listing(self):
        rows, total = sf_rmk.parse_listing((FX / "alberta_search_1.html").read_text(), "https://jobpostings.alberta.ca/search/")
        self.assertEqual((len(rows), total), (25, 137))
        self.assertTrue(all(r["url"].startswith("https://jobpostings.alberta.ca/job/") for r in rows))

    def test_job_page(self):
        d = sf_rmk.parse_job_page((FX / "alberta_job_606490017.html").read_text(), "u")
        self.assertEqual(d["title"], "Manager, Financial Operations")
        self.assertEqual(d["closing_date"], "2026-10-14")
        self.assertIn("Job Requisition", d["text"])

    def test_page_without_a_heading_and_with_month_first_dates(self):
        html = (FX / "sf_saskatoon_job.html").read_text()            # City of Saskatoon, 2026-12-22
        d = sf_rmk.parse_job_page(html, "u", "mdy")
        self.assertEqual((d["title"], d["closing_date"]), ("Transit Bus Operator", "2026-12-31"))
        self.assertIn("drives a bus", d["text"])
        self.assertIsNone(sf_rmk.parse_job_page(html, "u")["closing_date"])        # never guessed for other employers
        self.assertIsNone(sf_rmk.parse_job_page(html.replace("12/31/2026", "31/12/2026"), "u", "mdy")["closing_date"])

    def test_closing_date_before_the_posting_date_is_a_typing_mistake(self):
        page = ('<h1>Planner</h1><span id="job-date">Date: Dec 9, 2026</span>'
                '<div class="jobdescription">Closing Date: January 6, {}</div>')
        self.assertIsNone(sf_rmk.parse_job_page(page.format(2026), "u")["closing_date"])       # IESO, 2026-12-22
        self.assertEqual(sf_rmk.parse_job_page(page.format(2027), "u")["closing_date"], "2027-01-06")

    def test_page_without_any_title_is_an_error(self):
        with self.assertRaises(ParseError):
            sf_rmk.parse_job_page('<div class="jobdescription">Text</div>', "u")

    def test_no_open_positions_is_an_empty_list(self):
        html = ("<html><body><div>Search results for \"\". There are currently no open positions matching \" \". "
                "The 0 most recent jobs posted by AGLC are listed below.</div></body></html>")
        self.assertEqual(sf_rmk.parse_listing(html, "https://careers.aglc.ca/search/"), ([], 0))

    def test_not_a_job_list(self):
        with self.assertRaises(ParseError):
            sf_rmk.parse_listing("<html><p>Sign in</p></html>", "https://x.ca/search/")

    def test_dates(self):
        self.assertEqual(sf_rmk.parse_date("January 9, 2027"), "2027-01-09")
        self.assertEqual(sf_rmk.parse_date("9 Jan. 2027"), "2027-01-09")
        self.assertIsNone(sf_rmk.parse_date("Open until filled"))

    def test_search_address_for_one_country(self):
        self.assertIn("&locationsearch=Canada&", sf_rmk.search_url("https://jobs.scotiabank.com", 25, "Canada"))
        self.assertNotIn("locationsearch", sf_rmk.search_url("https://jobs.scotiabank.com", 25))

    def test_newer_job_addresses_end_with_a_language(self):
        self.assertEqual(sf_rmk.JOB_PATH.search("/job/Project-Technician/58245-en_GB/").group(1), "58245")

    def test_search_address(self):
        self.assertEqual(sf_rmk.search_url("https://jobs.toronto.ca/jobsatcity", 50),
                         "https://jobs.toronto.ca/jobsatcity/search/?q=&sortColumn=referencedate&sortDirection=desc&startrow=50")



class PlaceInTheAddress(unittest.TestCase):
    """Coast Capital names the town only in the job's address (chat 4, 2026-12-22)."""
    SITE = "https://careers.coastcapitalsavings.com/Coast_Capital/job/"

    def test_town_before_the_title_and_canadian_postal_code_after_it(self):
        for slug, title, place in (
                ("Saanichton-Member-Services-Representative-Central-Saanich-Brit-V8M-2H8/1459783700/",
                 "Member Services Representative - Central Saanich", "Saanichton, BC"),
                ("Nanaimo-Member-Advice-Specialist-Aulds-Rd-%28Namaimo%29-Brit-V9T-6J6/1458155600/",
                 "Member Advice Specialist - Aulds Rd (Namaimo)", "Nanaimo, BC"),
                ("St_-John%27s-Planner-NL-A1B-3Z9/5/", "Planner", "St. John's, NL"),
                ("St_-John-apos-s-Planner-NL-A1B-3Z9/5/", "Planner", "St. John's, NL"),
                ("Toronto-ON-Tax-Manager-ON-M5H-0A9/1/", "Tax Manager", "Toronto, ON"),
                ("RICHMOND-HILL-Planner-ON-L4C-4Y5/2/", "Planner", "Richmond Hill, ON"),
                # Mohawk writes the postal code without a dash
                ("Concord-ARCHITECTURAL-REP-II-CANADA-Onta-L4K5M8/1446838900/", "ARCHITECTURAL REP II - CANADA", "Concord, ON"),
                # Olymel's addresses drop or change the signs of the title
                ("Boucherville-CaristeManoeuvre-Nuit-Qu%C3%A9b-J4B-8P4/6/", "Cariste/Manoeuvre - Nuit", "Boucherville, QC"),
                ("Boucherville-Directeur_trice-comptabilit%C3%A9-Qu%C3%A9b-J4B-5Y1/7/", "Directeur.trice comptabilité", "Boucherville, QC"),
                ("St-Hyacinthe-Agent-d'approvisionnement-Qu%C3%A9b-J2S-4B6/8/", "Agent d'approvisionnement", "St Hyacinthe, QC"),
                ("Burlington%2C-CA-Senior-Brand-Manager%2C-Oncology-Cana/9/", "Senior Brand Manager, Oncology", "Burlington, Canada")):
            self.assertEqual(sf_rmk._place_in_address(self.SITE + slug, title), place)

    def test_never_guessed(self):
        for slug, title in (("Mercedes-Seasonal-Stock-Associate-TX-78570/1434165600/", "Seasonal Stock Associate"),
                            ("Surrey-Database-Engineer-Brit-V3T-0K7/3/", "Something else"),
                            ("Database-Engineer-Brit-V3T-0K7/3/", "Database Engineer"),
                            ("Fremont%2C-CA-PTPE-Engineer%2C-Onsite%2C-Fremont-CA-Unit/1/", "PTPE Engineer, Onsite, Fremont CA"),      # California
                            ("Planner/4/", "Planner")):
            self.assertIsNone(sf_rmk._place_in_address(self.SITE + slug, title))


class PageOfParts(unittest.TestCase):
    """ENGIE's and Louisiana-Pacific's pages (read 2026-12-24) name no part as the description: every line and text is one ".joblayouttoken"."""
    PART = '<div class="joblayouttoken displayDTM"><div class="inner"><div class="row"><span class="{}">{}</span><span>{}</span></div></div></div>'

    def page(self, *parts):
        return ('<html><head><meta property="og:title" content="Senior Electrical Engineer"></head><body><h1></h1><div class="job">'
                + "".join(self.PART.format("joblayouttoken-label" if label else "", label, value) for label, value in parts) + "</div></body></html>")

    def test_the_long_parts_are_the_posting(self):
        duties = "<p>" + "You will look after the wind farms of the region. " * 8 + "</p>"
        r = sf_rmk.parse_job_page(self.page(("", "<h1>Senior Electrical Engineer</h1>"), ("Posting Start Date:", "11/18/26"),
                                            ("", '<span itemprop="description"></span>'), ("", duties), ("Pay Basis:", "Annual"),
                                            ("Minimum Base Salary:", "90,000")),
                                  "https://jobs.engie.com/job/ESSEX-Senior-Electrical-Engineer-ON-N0R-1G0/1377414555/")
        self.assertEqual((r["title"], r["location"]), ("Senior Electrical Engineer", "Essex, ON"))
        self.assertTrue(r["text"].startswith("You will look after the wind farms"))
        self.assertTrue(r["text"].endswith("90,000"))
        self.assertNotIn("Annual", r["text"])

    def test_a_page_without_a_long_part_is_an_error(self):
        with self.assertRaises(sf_rmk.ParseError):
            sf_rmk.parse_job_page(self.page(("", "<h1>Welder</h1>"), ("Requisition ID:", "74546")), "https://jobs.engie.com/job/x/1/")


class Sitemap(unittest.TestCase):
    """Newer sites fill the search page in the browser; their public sitemap.xml has every job (saved 2026-12-16)."""
    def test_feed_with_full_text(self):
        rows = sf_rmk.parse_sitemap((FX / "sf_hydroquebec_feed.xml").read_bytes(), "https://emploi.hydroquebec.com")
        self.assertEqual(len(rows), 3)
        r = rows[0]
        self.assertEqual((r["job_id"], r["title"]), ("608736417", "Chef(fe) Comptes Fournisseurs traitement factures"))
        self.assertEqual(r["location"], "Plusieurs villes disponibles, QC, CA")
        self.assertIn("190482", r["text"])
        self.assertTrue(all(x["url"].startswith("https://emploi.hydroquebec.com/job/") for x in rows))
        self.assertFalse(any(x["closing_date"] == "2027-01-15" and "2027-01-15" not in (x["text"] or "") for x in rows))

    def test_plain_list_of_job_addresses(self):
        rows = sf_rmk.parse_sitemap((FX / "sf_kitchener_sitemap.xml").read_bytes(), "https://jobs.kitchener.ca")
        self.assertEqual([r["job_id"] for r in rows], ["608983117", "608666717", "608982417"])
        self.assertEqual(rows[1]["title"], "Kitchener Database Administrator ON")

    def test_other_hosts_and_junk_are_refused(self):
        self.assertEqual(sf_rmk.parse_sitemap((FX / "sf_kitchener_sitemap.xml").read_bytes(), "https://jobs.other.ca"), [])
        with self.assertRaises(ParseError):
            sf_rmk.parse_sitemap(b"<html>hello</html>", "https://jobs.kitchener.ca")


if __name__ == "__main__":
    unittest.main()
