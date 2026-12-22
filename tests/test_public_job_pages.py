"""Hiring systems read from their public pages: Ashby (Wealthsimple, 1Password, Jobber, Cohere, Benevity), SmartRecruiters
(Aecon, Indigo, Reitmans, Sodexo, Videotron), Avature's block layout (Lululemon, EA) and Cadient (Costco). The fixtures are shortened copies of
the real pages of 2026-12-22."""
import json
import re
import tempfile
import unittest
from pathlib import Path

from pipeline.fetch import FetchError, Fetched
from pipeline.sources import ADAPTERS, ashby_pages, avature, cadient_jobs, smartrecruiters
from pipeline.sources.listed_jobs import Elsewhere, ParseError

FIX = Path(__file__).parent / "fixtures"


def page(name):
    return (FIX / name).read_text(encoding="utf-8")


def run(module, source, answer, robots=lambda u: True, **options):
    """Runs a reader against answer(url) -> page; returns (result, saved postings by number, addresses opened)."""
    opened = []

    def fetch(url, **k):
        opened.append(url)
        return Fetched(url, url, 200, "text/html", answer(url).encode(), "sha", "2026-12-22T05:30:00+00:00")
    with tempfile.TemporaryDirectory() as tmp:
        r = module.fetch_source(source, tmp, fetch_fn=fetch, robots_fn=robots, sleep=lambda s: None, **options)
        file = Path(tmp) / "raw" / source["id"] / "postings.json"
        saved = json.loads(file.read_text(encoding="utf-8"))["postings"] if file.exists() else []
        return r, {p["source_job_id"]: p for p in saved}, opened


class Ashby(unittest.TestCase):
    source = {"id": "wealthsimple", "company": "Wealthsimple", "url": "https://jobs.ashbyhq.com/wealthsimple", "board": "wealthsimple"}

    def test_registered(self):
        self.assertIs(ADAPTERS["ashby_pages"], ashby_pages)

    def test_list_and_job(self):
        rows = ashby_pages.parse_list(page("ashby_list.html"), "wealthsimple")
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["url"], "https://jobs.ashbyhq.com/wealthsimple/5e349498-4914-47ca-83f8-2a868c05e7a5")
        self.assertEqual((rows[0]["location"], rows[0]["employment_status"], rows[0]["salary_text"]),
                         ("Remote (Canada)", "Full-time", "CA$25.00 – CA$26.50 per hour"))
        job = ashby_pages.parse_job(page("ashby_job.html"))
        self.assertEqual((job["posted_date"], job["department"]), ("2026-12-21", "Operations"))
        self.assertEqual(job["closing_date"], "2027-01-04")          # 5:00 in the morning, universal time: midnight in Toronto
        self.assertIn("leading financial innovator", job["text"])

    def test_the_deadline_is_a_day_in_toronto(self):
        late = page("ashby_job.html").replace("2027-01-04T05:00:00.000Z", "2027-01-05T04:59:00.000Z")
        self.assertEqual(ashby_pages.parse_job(late)["closing_date"], "2027-01-04")
        none = page("ashby_job.html").replace('"2027-01-04T05:00:00.000Z"', "null")
        self.assertIsNone(ashby_pages.parse_job(none)["closing_date"])

    def test_a_job_abroad_is_left_out(self):
        abroad = page("ashby_job.html").replace("Remote (Canada)", "Remote (US)") \
            .replace('"addressCountry": "Canada"', '"addressCountry": "United States"').replace('"name": "Canada"', '"name": "United States"')
        with self.assertRaises(Elsewhere):
            ashby_pages.parse_job(abroad)

        first = ashby_pages.parse_list(page("ashby_list.html"), "wealthsimple")[0]["url"]
        r, saved, opened = run(ashby_pages, self.source, lambda u: page("ashby_list.html") if u.endswith("/wealthsimple")
                               else page("ashby_job.html") if u == first else abroad)
        self.assertEqual((r.status, len(opened)), ("ok", 3))
        self.assertEqual([p["document_text"] is not None for p in saved.values()].count(True), 1)
        self.assertIn("outside Canada", r.message)

    def test_an_employers_own_name_for_a_place(self):                # KOHO: "KOHO (CAN)"
        first = ashby_pages.parse_list(page("ashby_list.html"), "wealthsimple")[0]["url"]
        r, saved, _ = run(ashby_pages, {**self.source, "place_names": {"Remote (Canada)": "Canada"}},
                          lambda u: page("ashby_list.html") if u != first else page("ashby_job.html"))
        self.assertEqual([p["structured"]["location"] for p in saved.values() if p["document_text"]], ["Canada"])

    def test_a_job_without_a_country_is_not_guessed(self):
        unknown = page("ashby_job.html").replace("Remote (Canada)", "Hybrid").replace('"addressCountry": "Canada"', '"x": ""') \
            .replace('"name": "Canada"', '"name": ""')
        with self.assertRaises(ParseError):
            ashby_pages.parse_job(unknown)

    def test_a_changed_page_or_a_refusal_changes_nothing(self):
        self.assertEqual(run(ashby_pages, self.source, lambda u: "<html></html>")[0].status, "parse_failed")
        self.assertEqual(run(ashby_pages, self.source, lambda u: "", robots=lambda u: False)[0].status, "blocked_by_robots")


class SmartRecruiters(unittest.TestCase):
    source = {"id": "sodexo", "company": "Sodexo Canada", "url": "https://careers.smartrecruiters.com/SodexoCanadaLtd",
              "board": "SodexoCanadaLtd"}

    def answer(self, url):
        return page("smartrecruiters_job.html" if "jobs.smartrecruiters" in url else
                    "smartrecruiters_groups.html" if "page=1" in url else "smartrecruiters_list.html")

    def test_groups(self):
        rows, stated, pages = smartrecruiters.parse_groups(page("smartrecruiters_list.html"), "SodexoCanadaLtd")
        self.assertEqual((len(rows), stated, pages), (3, 3, 2))
        self.assertEqual({k: rows[1][k] for k in ("url", "title", "group", "employment_status", "reference")},
                         {"url": "https://jobs.smartrecruiters.com/SodexoCanadaLtd/744000162784170", "title": "Starbucks Barista",
                          "group": "Abbotsford, Canada", "employment_status": "Full-time", "reference": "REF4618F"})
        self.assertEqual(smartrecruiters.parse_groups(page("smartrecruiters_list.html"), "OtherCompany")[0], [])

    def test_one_job(self):
        job = smartrecruiters.parse_job(page("smartrecruiters_job.html"))
        self.assertEqual((job["title"], job["location"], job["posted_date"], job["employment_status"]),
                         ("Pipefitter, Journeyperson", "Ft Saskatchewan, Alberta", "2026-12-21", "Full-time"))
        self.assertIn("Rate: $31.20/hr to $52.00/hr", job["text"])
        self.assertNotIn("Google Maps", job["text"])                  # the map under the posting is not part of it

    def test_every_page_of_groups_is_read(self):
        r, saved, opened = run(smartrecruiters, self.source, self.answer)
        self.assertEqual((r.status, len(saved)), ("ok", 5))
        self.assertEqual(opened[:2], ["https://careers.smartrecruiters.com/SodexoCanadaLtd",
                                      "https://careers.smartrecruiters.com/SodexoCanadaLtd/api/groups?page=1"])
        self.assertTrue(all(p["document_text"] and p["listed_now"] for p in saved.values()))

    def test_groups_abroad_are_not_opened(self):
        def answer(url):
            return self.answer(url).replace("Abbotsford, Canada", "Paris, France")
        r, saved, opened = run(smartrecruiters, self.source, answer)
        self.assertEqual((r.status, len(saved)), ("ok", 3))
        self.assertFalse(any("744000162784170" in u for u in opened))
        with self.assertRaises(Elsewhere):
            smartrecruiters.parse_job(page("smartrecruiters_job.html").replace('content="Canada"', 'content="France"'))

    def test_a_failed_page_closes_nothing_and_a_moved_company_says_so(self):
        def answer(url):
            if "page=1" in url:
                raise FetchError("HTTP 500")
            return self.answer(url)
        r, saved, _ = run(smartrecruiters, self.source, answer)
        self.assertEqual((r.status, len(saved)), ("ok", 3))
        self.assertIn("nothing was marked", r.message)
        self.assertEqual(run(smartrecruiters, self.source, lambda u: "<html>Welcome</html>")[0].status, "parse_failed")
        self.assertEqual(run(smartrecruiters, self.source, self.answer, robots=lambda u: False)[0].status, "blocked_by_robots")

    def test_a_french_copy_is_shown_once(self):
        def row(n, title, ref="REF1", group="Laval, Canada"):
            return {"job_id": n, "title": title, "reference": ref, "group": group}
        rows = [row("1", "Cook for the campus"), row("2", "Cuisinier pour le campus"), row("3", "Cook", "REF2"),
                row("4", "Aide pour la cuisine", "REF3")]
        self.assertEqual([r["job_id"] for r in smartrecruiters.without_french_copies(rows)], ["1", "3", "4"])


class AvatureBlocks(unittest.TestCase):
    source = {"id": "lululemon", "company": "Lululemon", "url": "https://careers.lululemon.com/en_US/careers/SearchJobs",
              "canada_only": True, "search": {"1173": "15150"}, "per_page": 10}

    def test_the_sites_own_filter_is_asked_for(self):
        self.assertEqual(avature.page_url(self.source, 20), "https://careers.lululemon.com/en_US/careers/SearchJobs/"
                                                            "?1173=15150&jobRecordsPerPage=10&jobOffset=20")

    def test_list(self):
        rows, total = avature.parse_list(page("avature_blocks_list.html"))
        self.assertEqual((len(rows), total), (3, 181))
        self.assertEqual((rows[0]["job_id"], rows[0]["location"]), ("66522", "Montreal, Quebec, Canada"))
        self.assertTrue(rows[0]["url"].startswith("https://careers.lululemon.com/en_US/careers/JobDetail/"))

    def test_job_page(self):
        job = avature.parse_job(page("avature_blocks_job.html"), "66531")
        self.assertEqual((job["employment_status"], job["category"]), ("Full-time", "Store"))
        self.assertIn("lululemon is an innovative performance apparel company", job["text"])
        self.assertNotIn("Business Unit", job["text"])

    def test_only_jobs_in_canada_are_opened(self):
        listed = page("avature_blocks_list.html").replace("of 181", "of 3")
        listed = re.sub(r"Canada\s+·\s+British Columbia\s+·\s+Vancouver", "Australia · Victoria · Armadale", listed)
        r, saved, opened = run(avature, self.source, lambda u: listed if "SearchJobs" in u else page("avature_blocks_job.html"))
        self.assertEqual((r.status, len(saved), len(opened)), ("ok", 2, 3))
        self.assertEqual({p["structured"]["location"] for p in saved.values()}, {"Montreal, Quebec", "Brampton, Ontario"})


class Costco(unittest.TestCase):
    source = {"id": "costco", "company": "Costco Canada", "url": "https://cta.cadienttalent.com/index.jsp?seq=home&applicationName="
              "CostcoCanadaNonReqExtCanada", "application": "CostcoCanadaNonReqExtCanada"}

    def test_the_candidate_pool_is_named(self):
        rows = cadient_jobs.parse_list(page("cadient_list.html"), "CostcoCanadaNonReqExtCanada")
        self.assertEqual([r["title"] for r in rows], ["Baker (candidate pool)", "Payroll Clerk (candidate pool)"])      # not "Any Position"
        self.assertEqual(rows[0]["url"], "https://cta.cadienttalent.com/index.jsp?POSTING_ID=55661474606&locale=en_US&SEQ="
                                         "positionDetails&applicationName=CostcoCanadaNonReqExtCanada")
        job = cadient_jobs.parse_job(page("cadient_job.html"), rows[0])
        self.assertTrue(job["text"].startswith("Costco says: These opportunities are to apply for a pool of candidates for hiring needs"))
        self.assertIn("Prepares and bakes high-volume of bakery product", job["text"])

    def test_one_posting_with_every_town_once(self):
        rows = cadient_jobs.parse_list(page("cadient_list.html"), "CostcoCanadaNonReqExtCanada")
        self.assertEqual(cadient_jobs.parse_job(page("cadient_job.html"), rows[0])["location"],
                         "Calgary, AB; Tsuut'ina, AB; St. John's, NL; London, ON; Toronto, ON; Chicoutimi, QC")

    def test_towns(self):
        for written, wanted in (("SAINT-BRUNO-DE-MONTARVILLE, Quebec", ("QC", "Saint-Bruno-de-Montarville")),
                                ("BOISBRIAND (Optical Lab), Quebec", ("QC", "Boisbriand")), ("E. GWILLIMBURY, Ontario", ("ON", "East Gwillimbury")),
                                ("Kanata, Ontario", ("ON", "Kanata")), ("SEATTLE, Washington", None), ("Ontario", None)):
            self.assertEqual(cadient_jobs.town(written), wanted, written)

    def test_reading(self):
        r, saved, opened = run(cadient_jobs, self.source, lambda u: page("cadient_list.html") if "allOpenJobs" in u
                               else page("cadient_job.html").replace("Baker", "Payroll Clerk") if "55661474606" not in u
                               else page("cadient_job.html"))
        self.assertEqual((r.status, len(saved), len(opened)), ("ok", 2, 3))
        self.assertTrue(all(p["document_text"] for p in saved.values()))
        self.assertEqual(run(cadient_jobs, self.source, lambda u: "<html></html>")[0].status, "parse_failed")
        self.assertEqual(run(cadient_jobs, self.source, lambda u: "", robots=lambda u: False)[0].status, "blocked_by_robots")


if __name__ == "__main__":
    unittest.main()
