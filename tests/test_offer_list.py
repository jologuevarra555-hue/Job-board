"""The "offerlist" job sites (pipeline/sources/offer_list.py), laid out like the real pages of 2026-12-25."""
import tempfile
import unittest
from types import SimpleNamespace

from pipeline.sources import offer_list

URL = "https://careers.police.example/jobs.cfm?offerId={id}&language=E"
SOURCE = {"id": "x", "company": "X", "adapter": "offer_list", "url": "https://careers.police.example/jobs.cfm?offerlist", "job_url": URL}


def listing(said, *jobs):
    links = "".join(f'<li><a class="relink" href="?_4x1F8B08&amp;offerid={n}"> {t} </a></li>' for n, t in jobs)
    return f'<div id="CTG_JOB_RESULT"><h2 class="listheader"> {said} Job Requisitions </h2><ul id="UL_JOB_LIST">{links}</ul></div><a href="?offerid=1">Ad</a>'


def fact(id_, label, value):
    return f'<li id="djph{id_}"><div><label>{label}</label></div><div> {value} </div></li>'


def page(day="01-15-2027", place="Canada / British Columbia / SPS Headquarters", text="Answers calls from the public. " * 8 + "<br>Salary: $40.10 per hour"):
    return ('<div id="divDrawJobPostingHeader"><ul>' + fact("JOB_TITLE", "Job Title", "Clerk") + fact("REFNO", "Job ID", "SPS00562")
            + fact("REGION", "Job Location", place) + fact("ENTREPRISE_NAME", "Business Unit", "Records") + fact("EXT_END_DATE", "Posted Until", day)
            + f'</ul></div><div id="reJobPostingDescriptionContent"><p>{text}</p></div>')


class OfferList(unittest.TestCase):
    def test_the_list(self):
        rows, whole = offer_list.parse_list(listing(2, (564, "Clerk"), (572, "Officer")), URL)
        self.assertTrue(whole)
        self.assertEqual(rows[0], {"url": "https://careers.police.example/jobs.cfm?offerId=564&language=E", "job_id": "564", "title": "Clerk"})
        self.assertFalse(offer_list.parse_list(listing(30, (564, "Clerk")), URL)[1])
        with self.assertRaises(offer_list.ParseError):
            offer_list.parse_list("<p>One moment</p>", URL)

    def test_one_job(self):
        job = offer_list.parse_job(page())
        self.assertEqual((job["closing_date"], job["department"], job["location"]), ("2027-01-15", "Records", "British Columbia; SPS Headquarters"))
        self.assertIn("$40.10 per hour", job["salary_text"])
        self.assertTrue(job["text"].startswith("Job ID: SPS00562\nJob Location:"))
        self.assertNotIn("Posted Until", job["text"])
        with self.assertRaises(offer_list.ParseError):
            offer_list.parse_job("<p>Gone</p>")

    def test_french_days_and_regions(self):
        self.assertEqual(offer_list.parse_job(page("05/01/2027"), day_first=True)["closing_date"], "2027-01-05")
        self.assertIsNone(offer_list._day("15/15/2027", True))
        self.assertEqual(offer_list._place("Canada / - 03 - Capitale-Nationale - 06 - Montréal"), "Capitale-Nationale; Montréal")
        self.assertEqual(offer_list._place("Canada / 07 - Outaouais"), "Outaouais")
        self.assertIsNone(offer_list._place("Canada"))

    def test_a_run(self):
        def fetch(url, **kw):
            html = page() if "offerId" in url else listing(2, (564, "Clerk"), (572, "Officer"))
            return SimpleNamespace(body=html.encode(), sha256="s", final_url=url, fetched_at="2026-12-25T00:00:00+00:00")
        with tempfile.TemporaryDirectory() as tmp:
            r = offer_list.fetch_source(SOURCE, tmp, fetch_fn=fetch, robots_fn=lambda u: True, sleep=lambda s: None)
            self.assertEqual((r.status, len(r.postings)), ("ok", 2), r.message)
            self.assertEqual(offer_list.fetch_source(SOURCE, tmp, fetch_fn=fetch, robots_fn=lambda u: False).status, "blocked_by_robots")

    def test_worksafebc_names_pay_and_the_posting_period(self):
        page = """<div id="divDrawJobPostingHeader"><ul>
            <li id="djphREGION"><label>Job location</label><div>Richmond</div></li>
            <li id="djphCONTRACT_TYPE"><label>Full-time / part-time</label><div>Full-time</div></li>
            <li id="djphRJP_DIREXE"><label>Salary</label><div>$55.54 - $57.72/hourly</div></li>
            <li id="djphAFF_EXT"><label>Posting period</label><div>From 12/04/2026 to 12/31/2026</div></li></ul></div>
            <div id="reJobPostingDescriptionContent"><p>""" + "Helps people hurt at work. " * 10 + "</p></div>"
        job = offer_list.parse_job(page)
        self.assertEqual((job["location"], job["employment_status"], job["salary_text"], job["closing_date"]),
                         ("Richmond", "Full-time", "$55.54 - $57.72/hour", "2026-12-31"))
        job = offer_list.parse_job(page.replace("$55.54 - $57.72/hourly", "Please refer to the posting").replace("From 12/04/2026 to 12/31/2026", "Ongoing"))
        self.assertEqual((job["salary_text"], job["closing_date"]), (None, None))

    def test_revenu_quebec_links_the_number_before_the_title(self):
        page = """<table id="joblistresult"><tr><td>2027-01-18</td><td>Offre d'emploi</td><td><a href="?_4x1F&offerid=27749">115E-26000489</a></td>
          <td><a href="?_4x1F&offerid=27749">Juriste</a></td></tr></table>"""
        rows, _ = offer_list.parse_list(page, "https://a.example/jobs.cfm?offerId={id}")
        self.assertEqual([(r["title"], r["closing_date"]) for r in rows], [("Juriste", "2027-01-18")])

    def test_revenu_quebec_writes_regions_without_a_space(self):
        self.assertEqual(offer_list._place("Canada / - 03-Capitale-Nationale - 06-Montréal"), "Capitale-Nationale; Montréal")
        self.assertEqual(offer_list._place("Canada / 06-Montréal"), "Montréal")
        self.assertEqual(offer_list._place("Canada / - 01-Bas-Saint-Laurent - 02-Saguenay-Lac-St-Jean - 03-Capitale-Nationale - 04-Mauricie - 05-Estrie - 06-Montréal"), "QC")

    def test_york_shows_the_rest_behind_more_results(self):
        row = lambda n: f'<tr><td><a href="?_4x1F&amp;offerid={n}">115{n}</a></td><td><a href="?_4x1F&amp;offerid={n}">Advisor {n}</a></td></tr>'
        first = (f'<input id="hidNbJob" value="3"><div id="joblistresult"><table>{row(100)}{row(101)}</table></div><div id="loadMoreJob">More results</div>'
                 '<script>myUrl="?_4xAB&amp;pagenumber="+iNextPage+"&amp;tuid="+uuid;</script>')
        source = dict(SOURCE, url="https://jobs.example/yorku/?offerlist", job_url="https://jobs.example/yorku/?offerid={id}", towns={"Markham Campus": "Markham, ON"})

        def run(second):
            asked = []

            def fetch(url, **kw):
                asked.append(url)
                if "pagenumber" in url and second is None:
                    raise offer_list.FetchError("HTTP 500")
                html = (second if "pagenumber" in url else first if url.endswith("offerlist")
                        else page(place="Canada / Ontario / " + ("*New* Markham Campus" if "101" in url else "Keele Campus")))
                return SimpleNamespace(body=html.encode(), sha256="s", final_url=url, fetched_at="2026-12-30T00:00:00+00:00")
            with tempfile.TemporaryDirectory() as tmp:
                return offer_list.fetch_source(source, tmp, fetch_fn=fetch, robots_fn=lambda u: True, sleep=lambda s: None), asked
        result, asked = run(row(102))
        self.assertEqual(asked[1], "https://jobs.example/yorku/?_4xAB&pagenumber=2")
        self.assertEqual(sorted((p["title"], p["structured"].get("location", "")) for p in result.postings),
                         [("Advisor 100", ""), ("Advisor 101", "Markham, ON"), ("Advisor 102", "")])
        result, asked = run(None)
        self.assertEqual(len(result.postings), 2)
        self.assertIn("Page 2 of the list could not be read", result.message)
        self.assertFalse(offer_list.parse_list(first, source["job_url"])[1])               # 2 of 3 jobs: none is called closed


if __name__ == "__main__":
    unittest.main()
