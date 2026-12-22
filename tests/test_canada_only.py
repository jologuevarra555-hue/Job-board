"""Employers that also hire abroad and whose sitemap does not say where (Teck, Nutrien; sf_rmk "canada_only"), and the real
title of a job staying in place of the one guessed from its address. Page parts as on the real pages of 2026-12-22."""
import tempfile
import unittest

from pipeline.fetch import Fetched
from pipeline.sources import sf_rmk
from pipeline.sources.listed_jobs import ParseError

SITE = "https://jobs.example.com"
US = SITE + "/North-America/job/Aurora-Co-op-Student%2C-Mechanical-NC-27806/606580217/"
SASKATOON = SITE + "/North-America/job/Saskatoon-Analyst%2C-Data-Services-SK-S7K-5R6/608934617/"
PERTH = SITE + "/Australia/job/Manjimup-Branch-Manager-WA-6258/608975817/"


def job(title, place, *blocks):
    texts = "".join(f'<span itemprop="description" class="rtltextaligneligible"><p>{b}</p></span>' for b in blocks)
    return (f'<div class="job"><h1><span itemprop="title">{title}</span></h1><div><span>Location:</span></div><div>{place}</div>'
            f'<div><span>Job Type:</span></div><div>Full Time</div>{texts}</div>')


PAGES = {US: job("Co-op Student, Mechanical", "Aurora, NC, USA, 27806", "About us"),
         SASKATOON: job("Analyst, Data Services", "Calgary, AB, CAN, T2J 7E8 <br>| Saskatoon, SK, CAN, S7K 5R6", "About us",
                        "What you will do", "About us", "What you will do"),
         PERTH: job("Branch Manager", "Manjimup, WA, AUS, 6258", "About us", "What you will do")}


class CanadaOnly(unittest.TestCase):
    def setUp(self):
        self.asked, self.pages = [], dict(PAGES)
        self.src = {"id": "x", "company": "Example", "url": SITE, "list": "sitemap", "canada_only": True, "refresh_hours": 168}
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name

    def run_once(self, **change):
        def fetch(url, **kw):
            self.asked.append(url)
            body = "<urlset>" + "".join(f"<url><loc>{u}</loc></url>" for u in (US, SASKATOON, PERTH)) + "</urlset>" \
                if url.endswith("/sitemap.xml") else self.pages[url]
            return Fetched(url, url, 200, "text/html", body.encode(), "sha", "2026-12-22T04:00:00+00:00")
        self.asked.clear()
        return sf_rmk.fetch_source(dict(self.src, **change), self.tmp, fetch_fn=fetch, robots_fn=lambda u: True, sleep=lambda s: None)

    def test_only_canadian_jobs_are_shown(self):
        r = self.run_once()
        self.assertEqual(self.asked, [SITE + "/sitemap.xml", SASKATOON, PERTH])       # a US address is not even opened
        self.assertEqual([(p["title"], p["structured"]["location"], p["structured"]["employment_status"]) for p in r.postings],
                         [("Analyst, Data Services", "Calgary, AB; Saskatoon, SK", "Full Time")])
        self.assertEqual(r.postings[0]["document_text"], "About us\nWhat you will do")  # every part, each once

    def test_the_next_run_reads_nothing_again_and_keeps_the_real_title(self):
        self.run_once()
        r = self.run_once()
        self.assertEqual(self.asked, [SITE + "/sitemap.xml"])
        self.assertEqual([p["title"] for p in r.postings], ["Analyst, Data Services"])
        self.assertEqual(r.postings[0]["structured"]["title"], "Analyst, Data Services")

    def test_the_title_also_stays_without_canada_only(self):          # Kitchener: "Instructor %28Part Time%29 ON"
        for _ in range(2):
            r = self.run_once(canada_only=False)
        self.assertIn("Analyst, Data Services", [p["title"] for p in r.postings])

    def test_a_page_without_a_place_is_a_problem_not_a_job_abroad(self):
        self.pages[SASKATOON] = PAGES[SASKATOON].replace("Location:", "")
        r = self.run_once()
        self.assertEqual(r.postings, [])
        self.assertIn(f"1 could not be read and are not shown yet, such as {SASKATOON}: the job page does not say", r.message)
        self.pages = dict(PAGES)
        self.assertEqual(len(self.run_once().postings), 1)            # tried again on the next run

    def test_places(self):
        self.assertEqual(sf_rmk.canadian_places("Trail, BC, Canada"), "Trail, BC")
        self.assertEqual(sf_rmk.canadian_places("Reno, NV, USA, 89501 | Delta, BC, CAN, V4G 1B6"), "Delta, BC")
        for abroad in ("Anchorage, AK, United States", "Pica, Tarapacá, Chile", "Fresno, CA, USA, 93706"):
            self.assertEqual(sf_rmk.canadian_places(abroad), "")
        for nothing in (None, "", "On-Site"):
            with self.assertRaises(ParseError):
                sf_rmk.canadian_places(nothing)


if __name__ == "__main__":
    unittest.main()
