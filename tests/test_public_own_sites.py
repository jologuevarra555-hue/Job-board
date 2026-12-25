"""Public employers added on 2026-12-25 whose own sites needed a small addition to a shared reader."""
import unittest
from types import SimpleNamespace

from pipeline.sources import avature, one_page, own_pages, schema_jobs, talcura


class Avature(unittest.TestCase):
    """The health network of west-central Montreal draws each job of its list as a <details>."""

    def test_a_list_of_details(self):
        at = "https://ciusss.avature.net/fr_CA/careers/JobDetail/Technicien-ne-en-g-nie/8464"
        page = (f'<details class="article article--result article--details"><summary><h3><a class="link" href="{at}">Technicien·ne en génie</a></h3>'
                '<span class="list-item-location">Montréal, Québec, Canada</span> <span class="list-item-ref">No de réf.9466</span></summary></details>')
        rows, _ = avature.parse_list(page)
        self.assertEqual(rows, [{"url": at, "job_id": "8464", "title": "Technicien·ne en génie", "location": "Montréal, Québec, Canada"}])


class Talcura(unittest.TestCase):
    def test_no_openings_is_an_empty_list(self):
        page = "<title>Canada Deposit Insurance Corporation</title><p>Sorry, there are no current opportunities for the selected team.</p>"
        self.assertEqual(talcura.parse_listing(page, "https://cdic.talcura.com/cands/jobs.aspx"), ([], 0))


class Hydro(unittest.TestCase):
    """Newfoundland and Labrador Hydro lists its jobs on nlhydro.com; the postings stand on its older address."""
    SRC = {"company": "Hydro", "job_path": "^/HydroWeb/", "job_host": "www.nlh.nl.ca", "job_query": "^OpenDocument=?$",
           "title_suffix": r"\s*-\s*NLH-[A-Z]+-\d.*"}

    def test_postings_on_the_other_address(self):
        page = ('<p>Current Opportunities</p><a href="https://www.nlh.nl.ca/HydroWeb/N.nsf/Open/NLH-RE-26-134?OpenDocument">'
                "Technologist - Civil - NLH-RE-26-134 - Bay D'Espoir</a><a href='https://example.com/HydroWeb/N.nsf/Open/NLH-1?OpenDocument'>Other</a>"
                "<a href='https://nlhydro.com/HydroWeb/about'>About</a>" + "<p>Join the team. </p>" * 20)
        rows = own_pages.parse_listing(page, "https://nlhydro.com/work-with-us/current-opportunities/", self.SRC)
        self.assertEqual([r["title"] for r in rows], ["Technologist - Civil"])
        self.assertTrue(rows[0]["url"].startswith("https://www.nlh.nl.ca/HydroWeb/N.nsf/Open/NLH-RE-26-134"))


class PostingEndDate(unittest.TestCase):
    """Conservation Halton writes the last day to apply as "Posting End Date"."""

    def test_the_end_date_is_the_closing_date(self):
        page = ("<div class='accordion-item'><h3>Snow School Instructor</h3><div><p>Posting Start Date: August 11, 2026</p>"
                f"<p>Posting End Date: March 6, 2027</p><p>{'Teach lessons to students of all ages. ' * 8}</p></div></div>")
        rows = one_page.parse_page(page, "https://www.conservationhalton.ca/about-us/employment/",
                                   {"company": "CH", "job_selector": ".accordion-item", "title_selector": "h3"})
        self.assertEqual([(r["title"], r["closing_date"]) for r in rows], [("Snow School Instructor", "2027-03-06")])


class MonthFirst(unittest.TestCase):
    """Manitoba Liquor & Lotteries writes its closing date with the month before the day."""

    def test_closing_date(self):
        page = (f"<h2>PT Banquet Captain</h2><div class='t'><p>Closing Date: 01/05/2027 11:59 PM Eastern</p><p>{'Supervise event staff. ' * 30}</p></div>")
        job = own_pages.parse_job_page(page, "https://gjobs.neogov.ca/careers/mbll/jobs/1/x", {"company": "MBLL", "text_selector": ".t", "month_first": True})
        self.assertEqual(job["closing_date"], "2027-01-05")


class OldHost(unittest.TestCase):
    """Northern Health's site map still names the address the site had before."""

    def test_the_sites_own_address_is_used(self):
        site = "<urlset><url><loc>https://expectmore.northernhealth.ca/ViewJobPosting/5771830</loc><lastmod>2026-12-18</lastmod></url></urlset>"
        source = {"url": "https://jobs.northernhealth.ca/", "sitemap_url": "https://jobs.northernhealth.ca/sitemap.xml",
                  "job_path": "/ViewJobPosting/", "old_host": "expectmore.northernhealth.ca"}
        page = SimpleNamespace(body=site.encode(), final_url=source["sitemap_url"])
        rows, _ = schema_jobs.list_jobs(source, lambda url, **_: page, lambda url: True)
        self.assertEqual([u for u, _ in rows], ["https://jobs.northernhealth.ca/ViewJobPosting/5771830"])


if __name__ == "__main__":
    unittest.main()
