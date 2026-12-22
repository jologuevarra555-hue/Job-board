"""Employers that also hire abroad and whose sitemap does not say where (Teck, Nutrien; sf_rmk "canada_only"), and the real
title of a job staying in place of the one guessed from its address. Page parts as on the real pages of 2026-12-22."""
import tempfile
import unittest
from pathlib import Path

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

    def test_a_feed_names_the_country_itself(self):               # Kinross, Colgate: no job page is opened
        item = lambda n, title, place: (f"<item><title>{title} ({place})</title><link>{SITE}/job/x/60000000{n}/</link><g:id>{n}</g:id>"
                                        f"<description>What you will do</description><g:location>{place}</g:location></item>")
        feed = "<rss><channel>" + item(1, "Engineer", "Toronto, ON, CA, M5H 0A9") + item(2, "Mechanic", "Republic, WA, US") \
            + item(3, "Intern", "Amsterdam, NH, NL") + item(4, "Geologist", "CL") + item(5, "Clerk", "San Jose, CA, US, 95110") \
            + "</channel></rss>"
        got = lambda url, **kw: Fetched(url, url, 200, "text/xml", feed.encode(), "sha", "2026-12-22T04:00:00+00:00")
        r = sf_rmk.fetch_source(self.src, self.tmp, fetch_fn=got, robots_fn=lambda u: True, sleep=lambda s: None)
        self.assertEqual([(p["title"], p["structured"]["location"]) for p in r.postings], [("Engineer", "Toronto, ON, CA, M5H 0A9")])

    def test_a_sitemap_shared_by_several_companies(self):          # Graham
        ours, other = SASKATOON, SITE + "/Other-Company/job/Regina-Clerk-SK-S4P-0A1/608934999/"
        self.pages[ours] = job("Analyst, Data Services", "Saskatoon, SK, CA, S7K 5R6", "About us")
        def fetch(url, **kw):
            self.asked.append(url)
            body = "<urlset>" + "".join(f"<url><loc>{u}</loc></url>" for u in (ours, other)) + "</urlset>" if url.endswith("/sitemap.xml") \
                else self.pages[url]
            return Fetched(url, url, 200, "text/html", body.encode(), "sha", "2026-12-22T04:00:00+00:00")
        r = sf_rmk.fetch_source({**self.src, "url": SITE + "/North-America", "sitemap_url": SITE + "/sitemap.xml"}, self.tmp, fetch_fn=fetch,
                                robots_fn=lambda u: True, sleep=lambda s: None)
        self.assertEqual(self.asked, [SITE + "/sitemap.xml", ours])
        self.assertEqual([p["structured"]["location"] for p in r.postings], ["Saskatoon, SK"])

    def test_a_long_worldwide_sitemap_is_read_by_its_addresses(self):          # Wipro, CNH, Eldorado Gold
        here = ["Toronto-Analyst-CAN-M5X-1E3/1/", "Ontario-Project-Manager-CAN/2/", "Calgary-Test-Engineer-I-AB/3/", "Vancouver-Geologist-Brit-V6C-2B5/4/"]
        away = ["Chennai-Architect-L1-IND-600119/5/", "Oak-Brook-Test-Manager-IL-60521/6/", "Izmir-HR-Administrator/7/", "Vancouver-Developer-USA-98660/8/"]
        self.assertEqual([bool(sf_rmk.CANADIAN_ADDRESS.search(f"{SITE}/job/{x}")) for x in here + away], [True] * 4 + [False] * 4)
        asked = []

        def got(url, **kw):
            asked.append(url)
            return Fetched(url, url, 200, "text/xml", ("<urlset>" + "".join(f"<url><loc>{SITE}/job/{x}</loc></url>" for x in away) + "</urlset>").encode(),
                           "sha", "2026-12-22T00:00:00+00:00")
        r = sf_rmk.fetch_source(dict(self.src, canadian_addresses=True), self.tmp, fetch_fn=got, robots_fn=lambda u: True, sleep=lambda s: None)
        self.assertEqual((r.status, len(asked)), ("no_postings_found", 1))

    def test_a_jobs_number_under_its_label_in_any_language(self):             # CNH (six languages), Bausch Health
        for line in ("Job Requisition ID:\n5626", "Identifiant de la demande:\n5626", "Anf.-Kennung: 5626", "ID de la demande: 5626"):
            self.assertEqual(sf_rmk.REQUISITION.search(f"Test Engineer I\n{line}\nCalgary - Alberta - Canada")[1], "5626", line)
        for line in ("Shift: 5626", "Compensation:\n35.29", "ID: about 5626", "Postal code: 12345"):
            self.assertIsNone(sf_rmk.REQUISITION.search(f"Test Engineer I\n{line}\n"), line)

    def test_places(self):
        self.assertEqual(sf_rmk.canadian_places("Trail, BC, Canada"), "Trail, BC")
        self.assertEqual(sf_rmk.canadian_places("Reno, NV, USA, 89501 | Delta, BC, CAN, V4G 1B6"), "Delta, BC")
        for abroad in ("Anchorage, AK, United States", "Pica, Tarapacá, Chile", "Fresno, CA, USA, 93706"):
            self.assertEqual(sf_rmk.canadian_places(abroad), "")
        for nothing in (None, "", "On-Site"):
            with self.assertRaises(ParseError):
                sf_rmk.canadian_places(nothing)


CN = "https://careers.example.ca"
ENGLISH, FRENCH, FRENCH_ONLY, CHICAGO = (CN + f"/job/{x}/" for x in (
    "Smithers-Foreperson-BC-V0J-2N0/607531617", "Smithers-Contrema%C3%AEtre-BC-V0J-2N0/607531717",
    "Montreal-Stage-Queb-H3B-2M9/608485117", "Homewood-Engineer-IL-Illi/608485999"))


def rail(lang, title, number, place, start, end):
    names = {"en-US": ("Req Id", "Job Location", "Posting Start Date", "Posting End Date"),
             "fr-CA": ("ID de dem.", "Emplacement de l’emploi", "Date de début de la publication",
                       "Date de fin de la publication")}[lang]
    lines = "".join(f"<div><span>{n}:</span></div><div>{v}</div>" for n, v in zip(names, (number, place, start, end)))
    return (f'<html lang="{lang}"><div class="job"><h1><span itemprop="title">{title}</span></h1>{lines}'
            f'<span itemprop="description"><p>Look after the track, day and night.</p></span></div></html>')


class English(unittest.TestCase):
    """CN lists each job twice, in English and in French, under one number."""
    def setUp(self):
        self.asked, self.pages = [], {
            ENGLISH: rail("en-US", "Track Foreperson", "1320", "Smithers - BC", "12/10/26", "11/30/2026 11:59 EDT"),
            FRENCH: rail("fr-CA", "Contremaître", "1320", "Smithers - BC", "2026-12-10", "11/30/2026 11:59 EDT"),
            FRENCH_ONLY: rail("fr-CA", "Stage", "1572", "Montreal HQ - QC, Homewood - IL", "2026-12-11", "02/27/27"),
            CHICAGO: rail("en-US", "Engineer", "1600", "Homewood - IL", "12/11/26", "02/27/27")}
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name

    def run_once(self, listed):
        def fetch(url, **kw):
            self.asked.append(url)
            body = "<urlset>" + "".join(f"<url><loc>{u}</loc></url>" for u in listed) + "</urlset>" \
                if url.endswith("/sitemap.xml") else self.pages[url]
            return Fetched(url, url, 200, "text/html", body.encode(), "sha", "2026-12-22T04:00:00+00:00")
        self.asked.clear()
        return sf_rmk.fetch_source({"id": "cn", "company": "CN", "url": CN, "list": "sitemap", "canada_only": True}, self.tmp,
                                   fetch_fn=fetch, robots_fn=lambda u: True, sleep=lambda s: None)

    def test_each_job_once(self):
        for opened in (4, 0):                                         # the second run opens no job page again
            r = self.run_once([FRENCH, ENGLISH, FRENCH_ONLY, CHICAGO])
            self.assertEqual(len(self.asked) - 1, opened)
            self.assertEqual({p["title"]: p["structured"]["location"] for p in r.postings},
                             {"Track Foreperson": "Smithers, BC", "Stage": "Montreal, QC"})
        self.assertIn("1 jobs outside Canada left off", r.message)
        self.assertIn("1 French copies", r.message)

    def test_the_french_one_comes_back_when_the_english_one_is_gone(self):
        self.run_once([FRENCH, ENGLISH])
        shown = {p["title"] for p in self.run_once([FRENCH]).postings if p["listed_now"]}
        self.assertEqual(shown, {"Contremaître"})

    def test_dates(self):
        jobs = {p["title"]: p["structured"] for p in self.run_once([ENGLISH, FRENCH_ONLY]).postings}
        self.assertEqual((jobs["Stage"]["posted_date"], jobs["Stage"]["closing_date"]), ("2026-12-11", "2027-02-27"))
        # an end date before the start date is a mistake in CN's system: left out, or the open job would look closed
        self.assertEqual((jobs["Track Foreperson"]["posted_date"], jobs["Track Foreperson"].get("closing_date")),
                         ("2026-12-10", None))
        self.assertEqual(sf_rmk.posting_dates("Posting End Date:\n12/22/2026 12:59 AM EST"),
                         (None, "2026-12-22", "12/22/2026 12:59 AM EST"))
        self.assertEqual(sf_rmk.posting_dates("Posting End Date: 13/45/2026"), (None, None, None))


class Bombardier(unittest.TestCase):
    """Its job pages give the place without a label, and each job is there in English and French (real page, 2026-12-22, trimmed)."""
    def test_place_dates_and_french_copies(self):
        page = (Path(__file__).parent / "fixtures" / "sf_rmk_bombardier_job.html").read_text(encoding="utf-8")
        site = "https://jobs.bombardier.com"
        english, french, french_only, abroad = (f"{site}/job/{x}/" for x in ("Mississauga-Intern-ON-L5S-1W1/1458168933", "Mississauga-Stagiaire-ON-L5S-1W1/1458169033",
                                                                             "Dorval-Conseiller-H4S-1Y9/1452667233", "Westerham-Mechanic-TN16-3BN/1386447733"))
        translated = page.replace('<html lang="en-US">', '<html lang="fr-CA">').replace("Requisition ID:", "ID de la réquisition:") \
            .replace("Posting Start Date:", "Date de début de la publication:").replace("11/17/26", "2026-11-17")
        self.assertIn("ID de la réquisition:", translated)
        pages = {english: page, french: translated, french_only: translated.replace("16657", "99").replace("Mississauga, ON", "Dorval, QC"),
                 abroad: page.replace("16657", "5").replace("Mississauga, ON, CAN, L5S 1W1", "Westerham, KEN, GBR, TN16 3BN")}

        def fetch(url, **kw):
            body = pages.get(url) or "<urlset>" + "".join(f"<url><loc>{u}</loc></url>" for u in pages) + "</urlset>"
            return Fetched(url, url, 200, "text/html", body.encode(), "x", "2026-12-22T00:00:00+00:00")
        src = {"id": "bombardier", "company": "Bombardier", "url": site, "list": "sitemap", "canada_only": True,
               "place_without_label": True}
        with tempfile.TemporaryDirectory() as tmp:
            got = sf_rmk.fetch_source(src, tmp, fetch_fn=fetch, robots_fn=lambda u: True, sleep=lambda s: None)
        self.assertEqual([(q["canonical_url"], q["structured"]["location"], q["structured"]["posted_date"]) for q in got.postings],
                         [(english, "Mississauga, ON", "2026-11-17"), (french_only, "Dorval, QC", "2026-11-17")])

    def test_place_written_in_the_posting(self):                     # BC Transit, 2026-12-22
        self.assertEqual([sf_rmk._written_place(x) for x in ("About us\nLocation: Victoria, BC\nEmployment Type: Full-Time", "Location: "
                          "Global 7500/8000", "Location: Remote, or in one of our offices", None)], ["Victoria, BC", None, None, None])

    def test_the_country_in_words(self):                             # Graham
        for line, place in (("Calgary, AB Canada", "Calgary, AB"), ("Omaha, NE United States", "")):
            found = sf_rmk._bare_place(f"Job Description\nPlanner\n{line}\nRequisition ID:\n32701")
            self.assertEqual((found, sf_rmk.canadian_places(found)), (line, place))

    def test_a_page_without_a_place_whose_address_ends_in_the_province(self):      # Graham
        at = lambda path, title: sf_rmk._region_in_address(SITE + "/Graham/job/" + path, title)      # noqa: E731
        self.assertEqual(at("Saskatoon-HSE-Administrator-Industrial-SK/1451945500/", "HSE Administrator - Industrial"), "Saskatoon, SK, CAN")
        self.assertEqual(at("Fort-McMurray-Planner-%26-Scheduler-AB/1/", "Planner & Scheduler"), "Fort McMurray, AB, CAN")
        self.assertEqual(at("Regina-Labourer-SK/1/", "Another title"), "SK, CAN")
        self.assertEqual(sf_rmk.canadian_places(at("Lima-HSE-Coordinator-US-Industrial-OH/1/", "HSE Coordinator- US Industrial")), "")
        ours, theirs = (SITE + p for p in ("/job/Saskatoon-Planner-SK/600000001/", "/job/Lima-Planner-OH/600000002/"))
        page = '<div class="job"><h1><span itemprop="title">Planner</span></h1><span itemprop="description"><p>What you will do</p></span></div>'

        def fetch(url, **kw):
            body = page if "/job/" in url else "<urlset>" + "".join(f"<url><loc>{u}</loc></url>" for u in (ours, theirs)) + "</urlset>"
            return Fetched(url, url, 200, "text/html", body.encode(), "x", "2026-12-22T00:00:00+00:00")
        with tempfile.TemporaryDirectory() as tmp:
            got = sf_rmk.fetch_source({"id": "x", "company": "X", "url": SITE, "list": "sitemap", "canada_only": True, "place_without_label": True},
                                      tmp, fetch_fn=fetch, robots_fn=lambda u: True, sleep=lambda s: None)
        self.assertEqual([(q["canonical_url"], q["structured"]["location"]) for q in got.postings], [(ours, "Saskatoon, SK")])
        self.assertIn("1 jobs outside Canada left off", got.message)
        for unknown in ("Lima-Peru-Engineer/1/", "Perth-Engineer-ZZ/1/", "Saskatoon-Analyst-SK-S7K-5R6/1/"):
            self.assertIsNone(at(unknown, "Engineer"))

    def test_a_sentence_is_never_taken_for_a_place(self):
        self.assertIsNone(sf_rmk._bare_place("Requisition ID:\n5\nWe work in Dorval, Montreal and the USA, so join us\nHello, dear YOU all"))


if __name__ == "__main__":
    unittest.main()
