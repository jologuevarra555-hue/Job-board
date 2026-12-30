"""pipeline/sources/njoyn.py, checked on real Njoyn pages saved 2026-12-15 (Abbotsford, Vaughan, Carleton)."""
import json
import re
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from pipeline.fetch import FetchError
from pipeline.sources import njoyn
from pipeline.sources.listed_jobs import ParseError

FX = Path(__file__).resolve().parent / "fixtures"
ABB = "https://abbotsford.njoyn.com/CL3/xweb/xweb.asp?page=joblisting&CLID=55227&lang=1"
CARL = "https://carleton.njoyn.com/CL2/xweb/xweb.asp?page=joblisting&CLID=53443&lang=1"


def html(name):
    return (FX / name).read_text(encoding="utf-8")


class Njoyn(unittest.TestCase):
    def test_list(self):
        rows = njoyn.parse_listing((FX / "njoyn_abbotsford_list.html").read_text(), ABB)
        self.assertEqual(len(rows), 3)
        r = rows[0]
        self.assertEqual((r["job_id"], r["title"], r["closing_date"]), ("J1026-0979", "FT Guard/Instructor", "2026-12-17"))
        self.assertNotIn("tbtoken", r["url"])
        self.assertTrue(r["url"].startswith("https://abbotsford.njoyn.com/CL3/xweb/xweb.asp?clid=55227&Page=JobDetails"))

    def test_list_with_day_month_year_dates(self):
        rows = njoyn.parse_listing((FX / "njoyn_carleton_list.html").read_text(), CARL)
        self.assertEqual(len(rows), 15)
        self.assertEqual((rows[0]["posted_date"], rows[0]["closing_date"]), ("2026-12-15", "2026-12-22"))

    def test_an_employers_own_codes_are_not_a_job_type(self):
        html = (FX / "njoyn_abbotsford_list.html").read_text()
        kind = njoyn.parse_listing(html, ABB)[0]["employment_status"]
        self.assertTrue(kind)
        coded = njoyn.parse_listing(html.replace(kind, "BDC"), ABB)           # Gatineau
        self.assertIsNone(coded[0]["employment_status"])
        self.assertEqual(njoyn._kind("FT"), "FT")

    def test_a_link_without_the_client_number(self):
        page = "https://clients.njoyn.com/cl2/xweb/xweb.asp?page=joblisting&CLID=51330&lang=1"
        self.assertEqual(njoyn.job_url("XWeb.asp?NTKN=c&Page=JobDetails&Jobid=J1226-0137&BRID=384795&SBDID=1", page),
                         "https://clients.njoyn.com/cl2/xweb/XWeb.asp?ntkn=c&clid=51330&Page=JobDetails&Jobid=J1226-0137&brid=384795&lang=1")

    def test_a_job_in_the_employers_own_frame(self):               # CIBC Mellon: each label stands on a line above its value
        lines = {"Job Number:": "J0926-0005", "Employment Type:": "Full Time", "City:": "Toronto", "Posting Date:": "December 18, 2026",
                 "Closing Date:": "January 15, 2027"}
        html = ('<div class="side-nav">Careers Home</div><div class="side-nav-content"><div class="widget-container"><h2>Analytics Manager</h2>'
                + "".join(f"<div>{k}</div><div>{v}</div>" for k, v in lines.items()) + "<p>You lead the team.</p></div></div>")
        d = njoyn.parse_job_page(html, "u")
        self.assertEqual((d["location"], d["employment_status"], d["posted_date"], d["closing_date"]),
                         ("Toronto", "Full Time", "2026-12-18", "2027-01-15"))
        self.assertNotIn("Careers Home", d["text"])

    def test_job_pages(self):
        d = njoyn.parse_job_page((FX / "njoyn_vaughan_job.html").read_text(), "u")
        self.assertEqual(d["title"], "Senior Manager, Business and Sector Development")
        self.assertEqual((d["closing_date"], d["salary_text"]), ("2027-01-15", "$153,225.00 - $179,251.00/Year"))
        a = njoyn.parse_job_page((FX / "njoyn_abbotsford_job.html").read_text(), "u")
        self.assertNotIn("Career Alert", a["text"])
        self.assertNotIn("JavaScript", a["text"])
        c = njoyn.parse_job_page((FX / "njoyn_carleton_job.html").read_text(), "u")
        self.assertEqual(c["department"], "Student Experience Office")

    def test_not_njoyn(self):
        with self.assertRaises(ParseError):
            njoyn.parse_listing("<html></html>", ABB)
        with self.assertRaises(ParseError):
            njoyn.parse_job_page("<html><p>x</p></html>", "u")



class OtherLabels(unittest.TestCase):
    """Airdrie, Saint John and Queen's name the lines differently (pages saved 2026-12-16)."""
    def page(self, name):
        return njoyn.parse_job_page((FX / f"njoyn_{name}_job.html").read_text(encoding="utf-8", errors="replace"), "u")

    def test_airdrie_position_id_and_min_max_salary(self):
        d = self.page("airdrie")
        self.assertEqual((d["closing_date"], d["employment_status"]), ("2026-12-24", "Full Time"))
        self.assertEqual(d["salary_text"], "$46.81/Hour - $58.51/Hour")
        self.assertIn("fastest growing cities in Alberta", d["text"])

    def test_saint_john_competition_number(self):
        d = self.page("saintjohn")
        self.assertEqual((d["closing_date"], d["salary_text"]), ("2027-01-12", "$89,911.00 - $120,205.00/Year"))

    def test_queens_position_title(self):
        d = self.page("queensu")
        self.assertEqual((d["title"], d["posted_date"], d["closing_date"]), ("Hub Coordinator", "2026-12-15", "2027-01-11"))


class French(unittest.TestCase):
    """CECCE, Ottawa's French Catholic school board (list and job page of 2026-12-25, shortened)."""
    URL = "https://cecce.njoyn.com/cl4/xweb/xweb.asp?page=joblisting&CLID=67536&lang=2"

    def test_list(self):
        page = ('<table id="searchtable"><thead><tr><th>Numéro de concours</th><th>Titre du poste</th><th>Lieu de travail</th><th>Ville</th>'
                '<th>Catégorie</th><th>Date de clôture</th></tr></thead><tbody><tr><td>179/26-27</td><td><a href="xweb.asp?page=JobDetails&'
                'Jobid=J1226-0639&brid=467367&clid=67536&lang=2">Concierge</a></td><td>École Notre-Dame-des-Champs</td><td>Ottawa</td>'
                '<td>Conciergerie</td><td>Le 3 janvier 2027</td></tr></tbody></table>')
        row = njoyn.parse_listing(page, self.URL)[0]
        self.assertEqual((row["title"], row["category"], row["closing_date"]), ("Concierge", "Conciergerie", "2027-01-03"))

    def test_job_page(self):
        lines = ("Concierge", "Unité administrative :", "École élémentaire catholique Notre-Dame-des-Champs", "Emplacement du poste :",
                 "6280, chemin Renaud, Ottawa (Ontario)", "No. de concours :", "179/26-27", "Type de poste :", "Régulier, temps plein",
                 "Date d'affichage :", "Le 23 décembre 2026", "Date de fin d\u2019affichage :", "Le 3 janvier 2027", "Salaire :", "- /heure",
                 "Le CECCE est le plus grand réseau canadien d'écoles de langue française à l'extérieur du Québec.")
        job = njoyn.parse_job_page('<div class="njnPageSection">' + "".join(f"<p>{x}</p>" for x in lines) + "</div>", self.URL)
        self.assertEqual((job["location"], job["employment_status"], job["posted_date"], job["closing_date"], job["salary_text"]),
                         ("6280, chemin Renaud, Ottawa (Ontario)", "Régulier, temps plein", "2026-12-23", "2027-01-03", None))
        self.assertEqual(job["department"], "École élémentaire catholique Notre-Dame-des-Champs")

    def test_nothing_open_and_no_table(self):
        page = "<div>Job ID:</div><p>There are currently no positions posted which meet your search criteria.</p>"
        self.assertEqual(njoyn.parse_listing(page, self.URL), [])


class Cgi(unittest.TestCase):
    """CGI's own frame: a list in pages of 50, with town and country, and a job page with its own head."""
    URL = "https://cgi.njoyn.com/CORP/xweb/xweb.asp?page=joblisting&CLID=21001&CountryID=CA&lang=1"

    def test_list_names_every_town_and_the_country(self):
        rows = njoyn.parse_listing(html("njoyn_cgi_list.html"), self.URL)
        self.assertEqual([r["job_id"] for r in rows], ["J1126-0872", "J1026-1682", "J1026-2586"])
        self.assertEqual(rows[0]["towns"], ["Halifax", "Fredericton", "Moncton", "St. Johns", "Stratford"])
        self.assertIn("Canada", rows[0]["countries"])
        self.assertEqual(njoyn.page_count(html("njoyn_cgi_list.html")), 9)
        self.assertEqual(njoyn.page_count(html("njoyn_carleton_list.html")), 1)

    def test_job_page(self):
        job = njoyn.parse_job_page(html("njoyn_cgi_job.html"), "u")
        self.assertEqual((job["title"], job["location"], job["employment_status"], job["posted_date"]),
                         ("Interoperability Solutions Architect", "Lafayette, Louisiana", "Full Time", "2026-12-23"))
        self.assertTrue(job["text"].startswith("Position Description:"))
        self.assertNotIn("consent to Google", job["text"])
        self.assertNotIn("closing_date", job)           # "validThrough" is set by the system, not by the employer

    def run_it(self, pages, **source):
        """(result, the saved postings, the addresses asked for) of a run where the list has these pages."""
        asked = []

        def fetch(url, **_):
            asked.append(url)
            n = re.search(r"&pn=(\d+)", url)
            body = html("njoyn_cgi_job.html") if "JobDetails" in url else pages[int(n.group(1)) - 1 if n else 0]
            if body is None:
                raise FetchError("HTTP 500")
            return SimpleNamespace(body=body.encode(), final_url=url, sha256="x")
        with tempfile.TemporaryDirectory() as d:
            result = njoyn.fetch_source({"id": "cgi", "company": "CGI", "url": self.URL, **source}, d, fetch_fn=fetch,
                                        robots_fn=lambda *a, **k: True, sleep=lambda s: None)
            return result, json.loads((Path(d) / "raw/cgi/postings.json").read_text())["postings"], asked

    def pages(self):
        one, two = (html(f"njoyn_cgi_list{n}.html").replace("of 9", "of 2") for n in ("", "2"))
        return [one, two]

    def test_every_page_is_read_and_the_page_gives_the_province(self):
        result, jobs, asked = self.run_it(self.pages())
        self.assertEqual((result.status, len(jobs)), ("ok", 6))
        self.assertEqual([u for u in asked if "joblisting" in u], [self.URL, self.URL + "&pn=2"])
        first = next(j for j in jobs if j["source_job_id"] == "J1126-0872")
        self.assertEqual(first["structured"]["location"],
                         "Lafayette, Louisiana; Halifax; Fredericton; Moncton; St. Johns; Stratford")

    def test_a_page_that_fails_closes_nothing(self):
        for second in (None, self.pages()[0]):          # an error, or the first page once more
            result, jobs, _ = self.run_it([self.pages()[0], second])
            self.assertEqual(len(jobs), 3)
            self.assertIn("nothing was marked as no longer listed", result.message)

    def test_only_the_asked_country_stays(self):
        first = self.pages()[0].replace('>Canada<', '>United States<', 1).replace('countryids="CA"', 'countryids="US"', 1)
        _, jobs, _ = self.run_it([first, self.pages()[1]], country="CA")
        self.assertEqual(len(jobs), 5)


class LabelsInBoxes(unittest.TestCase):
    """Institut national de santé publique du Québec, 2026-12-29: label and answer stand in two boxes beside each other."""
    PAGE = """<div class="njnContentContainer"><h1>Conseillère scientifique</h1>{}<p>""" + "Analyse des données de santé. " * 9 + "</p></div>"

    def test_a_job(self):
        facts = {"Numéro du poste\u00a0:": "J1226-0068", "Lieu d\u2019affichage\u00a0:": "Québec ou Montréal", "Domaine d'emploi :": "Science",
                 "Date d'affichage :": "Le 9 décembre 2026", "Date de retrait :": "Le 9 janvier 2027", "Salaire :": "30,72 $ - 57,61 $/heure"}
        boxes = "".join(f"""<div class="tombstoneleftcolumn"><span class="tombstonelabel">{k}</span></div>
            <div class="tombstonerightcolumn"><span class="tombstonevalue">{v}</span></div>""" for k, v in facts.items())
        job = njoyn.parse_job_page(self.PAGE.format(boxes), "https://inspq.njoyn.com/x")
        self.assertEqual((job["location"], job["category"], job["posted_date"], job["closing_date"], job["salary_text"]),
                         ("Québec ou Montréal", "Science", "2026-12-09", "2027-01-09", "30,72 $ - 57,61 $/heure"))
        with self.assertRaises(njoyn.ParseError):
            njoyn.parse_job_page(self.PAGE.format(""), "https://inspq.njoyn.com/x")


class StAlbert(unittest.TestCase):
    """City of St. Albert, 2026-12-30: the kind of work stands under the title; labels in a table; the application's questions below."""
    URL = "https://stalbert.njoyn.com/CL4/xweb/xweb.asp?page=joblisting&CLID=67459&lang=1"

    def test_the_title_is_the_link(self):
        rows = njoyn.parse_listing("""<table id="searchtable"><thead><tr><th>Title</th><th>Closing Date</th></tr></thead><tbody><tr>
            <td><p><a href="xweb.asp?clid=67459&Page=JobDetails&Jobid=J1&BRID=2">Planner</a><br/>Permanent Full Time - Parks</p></td>
            <td><p>January 8, 2027</p></td></tr></tbody></table>""", self.URL)
        self.assertEqual((rows[0]["title"], rows[0]["closing_date"]), ("Planner", "2027-01-08"))

    def test_a_job(self):
        facts = {"Job #": "J1", "Job Type": "Permanent Full-Time", "Closing Date": "January 8, 2027", "Salary/Wage": "116,069.72 - 139,966.84/Year",
                 "Location": "5 St. Anne Street"}
        page = '<div class="njnContentContainer"><table>' + "".join(f"<tr><td><strong>{k}:</strong></td><td>{v}</td></tr>" for k, v in facts.items()) \
            + "</table><p>" + "Plans the parks. " * 15 + '</p><div id="preq">Are you eligible?</div></div>'
        job = njoyn.parse_job_page(page, self.URL)
        self.assertEqual((job["closing_date"], job["salary_text"], job["location"]), ("2027-01-08", "116,069.72 - 139,966.84/Year", None))
        self.assertNotIn("Are you eligible", job["text"])


if __name__ == "__main__":
    unittest.main()
