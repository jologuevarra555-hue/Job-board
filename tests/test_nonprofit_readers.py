"""Readers written for the non-profits: EasyApply, organizations' own pages, and JazzHR pages without job data
(real pages of 2026-12-22, trimmed)."""
import html
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from bs4 import BeautifulSoup

from pipeline.fetch import FetchError, Fetched
from pipeline.sources import ADAPTERS, avanti_plus, beaumont_jazzhr, easyapply, listed_jobs, one_page, own_pages, pdf_list, pinpoint, schema_jobs, ukg_jobs, zoho_recruit

FIX = Path(__file__).parent / "fixtures"
LONG = "<p>" + "Provides care and support to residents. " * 8 + "</p>"


def run(module, source, pages):
    """Runs a reader on {address: page or HTTP status}; any other address fails the test."""
    asked = []

    def fetch(url, **_):
        asked.append(url)
        page = pages[url]
        if isinstance(page, int):
            raise FetchError(f"{url}: HTTP {page}", status=page)
        return Fetched(url, url, 200, "text/html", page.encode(), "sha", "2026-12-22T00:00:00+00:00")

    with tempfile.TemporaryDirectory() as tmp:
        r = module.fetch_source(source, Path(tmp), fetch_fn=fetch, robots_fn=lambda u: True, sleep=lambda s: None)
        f = Path(tmp) / "raw" / source["id"] / "postings.json"
        saved = json.loads(f.read_text())["postings"] if f.exists() else []
    return r, saved, asked


class EasyApply(unittest.TestCase):
    LIST, JOB = ((FIX / f"easyapply_{n}.html").read_text(encoding="utf-8") for n in ("list", "job"))
    HOME = "https://ywcahamilton.easyapply.co/"
    SRC = {"id": "ywcahamilton", "company": "YWCA Hamilton", "url": HOME}

    def test_list(self):
        rows, nxt = easyapply.parse_list(self.LIST, self.HOME)
        self.assertEqual([r["title"] for r in rows], ["RESIDENTIAL SUPPORT WORKER (HEG)", "SHELTER SERVICE COORDINATOR"])
        self.assertEqual(rows[0]["url"], "https://easyapply.co/job/residential-support-worker-heg-14")
        self.assertEqual((rows[0]["location"], rows[0]["employment_status"]), ("Hamilton, ON", "Part-time"))
        self.assertIsNone(nxt)
        with self.assertRaises(easyapply.ParseError):
            easyapply.parse_list("<html>Not found</html>", self.HOME)

    def test_a_job_page_without_hidden_data_is_read_as_a_visitor_sees_it(self):
        page = ('<main><div class="row"><div class="col-lg-7 mt-5"><h1>Crisis Responder</h1><span class="tag"><i class="icon-map-marker"></i>Vancouver, BC</span>'
                f'<span class="tag">$28.05/hour</span><button>Apply Now</button><h2>About the Role</h2><p>{"Answers calls. " * 20}</p></div>'
                '<div class="col-lg-5"><form id="job_application_form">Your name</form></div></div></main>')
        job = easyapply.parse_job(page)
        self.assertEqual((job["title"], job["location"], job["salary_text"]), ("Crisis Responder", "Vancouver, BC", "$28.05/hour"))
        self.assertTrue(job["text"].startswith("About the Role"))
        self.assertNotIn("Your name", job["text"])
        with self.assertRaises(easyapply.ParseError):                       # no form: it may be closed
            easyapply.parse_job(page.replace("job_application_form", "login-form"))

    def test_the_newer_layout(self):
        """Jarlette's care homes (2026-12-23): the whole row is the link, and the arrow to the next page has no label."""
        row = ('<a class="border_bottom job_row job_apply_link" href="https://easyapply.co/job/psw-13"><button><span>Apply</span></button>'
               '<div><span class="font_18 vega-default-link">Personal Support Worker</span></div>'
               '<p><i class="icon-map-marker"></i><span>Hamilton, ON</span></p><p>Status: Part Time</p></a>')
        turn = '<li class="page-item{}"><a class="page-link page-link-turn" href="/{}?companyslug=alex">{}</a></li>'
        page = "<html>easyapply" + row + '<ul class="pagination mt-4">{}{}</ul></html>'
        rows, nxt = easyapply.parse_list(page.format(turn.format(" disabled", "", "&laquo;"), turn.format("", 2, "&raquo;")), self.HOME)
        self.assertEqual([(r["url"], r["title"], r["location"]) for r in rows],
                         [("https://easyapply.co/job/psw-13", "Personal Support Worker", "Hamilton, ON")])
        self.assertEqual(nxt, "https://ywcahamilton.easyapply.co/2?companyslug=alex")
        last = page.format(turn.format("", 1, "&laquo;"), turn.format(" disabled", "", "&raquo;"))
        self.assertIsNone(easyapply.parse_list(last, self.HOME)[1])

    def test_an_employers_own_page_can_be_the_list(self):
        """YWCA Prince Albert's careers page links to each job; "/a/12/apply" and other sites are not job pages."""
        links = "".join(f'<p>One opening, click <a href="{u}">here</a></p>' for u in (
            "https://easyapply.co/job/cook-2?rcid=ywca", "https://easyapply.co/job/cook-2?rcid=home", "https://easyapply.co/job/driver",
            "https://easyapply.co/a/12/apply", "https://elsewhere.example/job/clerk"))
        rows = easyapply.parse_own_list(f"<main>{LONG}{links}</main>")
        self.assertEqual([r["url"] for r in rows], ["https://easyapply.co/job/cook-2", "https://easyapply.co/job/driver"])
        rows = easyapply.parse_own_list(f'<main>{LONG}<a href="https://easyapply.co/a/4f8c-7d32">Read More</a><a href="https://easyapply.co/auth/login">Sign in</a></main>')
        self.assertEqual([r["url"] for r in rows], ["https://easyapply.co/a/4f8c-7d32"])         # ONE Insurance
        with self.assertRaises(easyapply.ParseError):
            easyapply.parse_own_list("<html>Just a moment...</html>")

    def test_job_has_no_made_up_deadline(self):
        j = easyapply.parse_job(self.JOB)
        self.assertIn("Support Coordinator", j["title"])
        self.assertEqual((j["location"], j["salary_text"], j["posted_date"]), ("Edmonton, AB", "$18 per hour", "2026-11-20"))
        self.assertIsNone(j["closing_date"])             # validThrough is the system's own 30 days, not a deadline

    def test_every_page_of_a_longer_list_is_read(self):
        nxt = '<ul class="pagination"><li><a aria-label="Next" href="/2?companyslug=ywcahamilton">&raquo;</a></li></ul>'
        first = self.LIST.split('<ul class="pagination">')[0] + nxt
        second = self.LIST.replace("residential-support-worker-heg-14", "cook-2").replace("shelter-worker", "cleaner")
        pages = {self.HOME: first, self.HOME + "2?companyslug=ywcahamilton": second}
        jobs = {u: self.JOB for p in (first, second) for u in (r["url"] for r in easyapply.parse_list(p, self.HOME)[0])}
        r, saved, _ = run(easyapply, self.SRC, {**pages, **jobs})
        self.assertEqual((r.status, len(saved)), ("ok", 4))
        r, saved, _ = run(easyapply, self.SRC, {**pages, **jobs, self.HOME + "2?companyslug=ywcahamilton": 500})
        self.assertEqual(len(saved), 2)
        self.assertIn("nothing was marked", r.message)

    def test_one_list_for_every_home(self):
        """Jarlette Health Services has a list per care home; a home without jobs does not hide the others."""
        homes = [f"https://{n}.easyapply.co/" for n in ("one", "two", "three")]
        src = {"id": "homes", "company": "Homes", "url": homes[0], "more_urls": homes[1:]}
        lists = {homes[0]: self.LIST, homes[1]: "<html>easyapply: no jobs</html>", homes[2]: self.LIST.replace("-heg-14", "-15")}
        jobs = {r["url"]: self.JOB for u in homes for r in easyapply.parse_list(lists[u], u)[0]}
        r, saved, _ = run(easyapply, src, {**lists, **jobs})
        self.assertEqual((r.status, len(saved)), ("ok", len(jobs)))
        self.assertEqual(len(jobs), 3)
        r, saved, _ = run(easyapply, src, {**lists, **jobs, homes[0]: 500})      # one list out of order: the others are read
        self.assertEqual(len(saved), 2)
        self.assertIn("nothing was marked", r.message)
        r, saved, _ = run(easyapply, src, {u: 500 for u in homes})
        self.assertEqual(r.status, "fetch_failed")


class OwnPages(unittest.TestCase):
    HOME = "https://care.example.org/careers/"
    SRC = {"id": "care", "company": "Care Society", "url": HOME, "job_path": "^/careers/[a-z0-9-]+/?$", "skip_titles": "board member"}
    LIST = ('<h2>Careers</h2><p>Health Care Aide</p><a href="/careers/health-care-aide/">Learn More</a>'
            '<a href="https://care.example.org/careers/cook/#top">Cook</a><a href="/careers/board/">Board member</a>'
            '<a href="/careers/apply/">Apply</a><a href="/careers/">Careers</a><a href="/about/">About us</a>'
            '<a href="https://other.example.com/careers/driver/">Driver</a>')
    AIDE = ("<title>Health Care Aide | Care Society</title><nav>Menu</nav><main><p>Status: Open</p><p>Department: Clinical</p>"
            "<p>Type: Part-Time</p><p>Location: Calgary, AB</p><p>Closing Date: January 8, 2027</p>"
            f"<p>Wage: $24.10 per hour</p>{LONG}<form>Your name</form></main>")

    def test_only_job_pages_of_the_same_site(self):
        rows = own_pages.parse_listing(self.LIST, self.HOME, self.SRC)
        self.assertEqual([(r["url"].rstrip("/"), r["title"]) for r in rows],
                         [("https://care.example.org/careers/health-care-aide", "Health care aide"),
                          ("https://care.example.org/careers/cook", "Cook")])
        for button in ("Full Job Description", "Description du poste", "Job Posting"):        # a button's words are no title
            row = own_pages.parse_listing(f'<a href="/careers/cnc-operator/">{button}</a>', self.HOME, self.SRC)[0]
            self.assertEqual(row["title"], "Cnc operator", button)

    def test_job_page(self):
        row = own_pages.parse_listing('<div class="job"><a href="/careers/commis/">En savoir plus</a><p class="day">Date limite : 4 janvier 2027 à 16 h 30</p></div>',
                                      self.HOME, {**self.SRC, "row_selector": ".job", "row_closing": ".day"})[0]
        self.assertEqual((row["title"], row["closing_date"]), ("Commis", "2027-01-04"))
        j = own_pages.parse_job_page(self.AIDE, self.HOME, self.SRC)
        self.assertEqual(j["title"], "Health Care Aide")
        self.assertEqual((j["employment_status"], j["department"], j["location"]), ("Part-Time", "Clinical", "Calgary, AB"))
        self.assertEqual(j["closing_date"], "2027-01-08")
        self.assertIn("$24.10", j["salary_text"])
        self.assertNotIn("Menu", j["text"])
        self.assertNotIn("Your name", j["text"])
        other = own_pages.parse_job_page(self.AIDE.replace("Calgary, AB", "In person."), self.HOME, self.SRC)
        self.assertIsNone(other["location"])
        shown = own_pages.parse_job_page('<h6 class="town">Victoria</h6>' + self.AIDE.replace("Location: Calgary, AB", ""), self.HOME,
                                         {**self.SRC, "location_selector": "h6.town"})
        self.assertEqual(shown["location"], "Victoria")
        province = own_pages.parse_job_page(self.AIDE.replace("Location: Calgary, AB", "Province</p><p>British Columbia"),
                                            self.HOME, self.SRC)
        self.assertEqual(province["location"], "British Columbia")
        with self.assertRaises(own_pages.ParseError):
            own_pages.parse_job_page("<main>Page moved</main>", self.HOME, self.SRC)

    def test_centres_whose_postings_do_not_name_their_town(self):
        page = "<h1>Cook - Saskatchewan Men's Centre</h1><main><h1>Cook</h1><p>" + "Cooks for the residents of the centre. " * 20 + "</p></main>"
        towns = {"places": {"Saskatchewan Men's": "Allan, SK", "Ontario": "London, ON"}}
        self.assertEqual(own_pages.parse_job_page(page, "https://example.org/career/cook", towns)["location"], "Allan, SK")
        self.assertIsNone(own_pages.parse_job_page(page.replace("Saskatchewan", "Quebec"), "https://example.org/career/cook", towns)["location"])

    def test_words_around_the_title_are_cut_where_the_site_is_known_for_them(self):
        title = lambda h1, **more: own_pages.parse_job_page(f"<h1>{h1}</h1>" + self.AIDE, self.HOME, {**self.SRC, **more})["title"]
        end = {"title_suffix": r"\s*Internal/External Job Posting\b.*"}
        self.assertEqual(title("Physiotherapist – Part-Time, Permanent Internal/External Job Posting – #HC01-26-06", **end),
                         "Physiotherapist – Part-Time, Permanent")
        self.assertEqual(title("Program Leader – Peer to Peer", **end), "Program Leader – Peer to Peer")
        self.assertEqual(title("Internal/External Job Posting #7", **end), "Internal/External Job Posting #7")      # never an empty title
        self.assertEqual(title("Careers: Senior Legal Counsel", title_prefix=r"Careers:\s*"), "Senior Legal Counsel")

    def test_a_date_with_the_day_first_is_only_read_where_the_site_is_known_for_it(self):
        page = "<main><h1>Aide</h1><p>" + "The aide supports people at home and in town. " * 6 + "</p><h4>Closing Date</h4><h4>{} 4:30 pm</h4></main>"
        said = lambda day, **more: own_pages.parse_job_page(page.format(day), self.HOME, dict(self.SRC, **more))["closing_date"]
        self.assertEqual([said("29/12/2026"), said("05/01/2027", day_first=True), said("31/02/2027", day_first=True)], [None, "2027-01-05", None])
        french = f"<h1>Intervenante</h1><main><p>Date limite pour postuler : 31/01/2027</p><p>{'Un travail. ' * 40}</p></main>"
        self.assertEqual(own_pages.parse_job_page(french, "https://a.example/emploi/x/", {"company": "A", "day_first": True})["closing_date"], "2027-01-31")

    def test_pay_beside_drawn_dots(self):
        dot = '<span class="ATS-bullet-point"></span>'
        page = (f'<main><h1>Manager</h1><p><span>Full Time</span>{dot}<span>Remote</span>{dot}$77,000 - $85,000 CAD per year</p>'
                f"<p>{'You lead the giving program. ' * 30}</p></main>")
        job = own_pages.parse_job_page(page, self.HOME, {**self.SRC, "text_selector": "main"})
        self.assertEqual(job["salary_text"], "$77,000 - $85,000 CAD per year")

    def test_the_day_the_page_was_published(self):
        def posted(head):
            return own_pages.parse_job_page(head + self.AIDE, self.HOME, self.SRC)["posted_date"]
        self.assertIsNone(posted(""))
        self.assertEqual(posted('<meta property="article:published_time" content="2026-12-16T17:26:35+00:00" />'), "2026-12-16")
        self.assertEqual(posted('<script>{"datePublished":"2026-12-07T08:00:00","dateModified":"2026-12-21T14:00:00"}</script>'), "2026-12-07")
        self.assertIsNone(posted('<script>{"datePublished":"2024-06-12T08:00:00","dateModified":"2026-06-24T14:00:00"}</script>'))

    def test_a_dead_link_is_not_a_job(self):
        urls = [r["url"] for r in own_pages.parse_listing(self.LIST, self.HOME, self.SRC)]
        r, saved, asked = run(own_pages, self.SRC, {self.HOME: self.LIST, urls[0]: self.AIDE, urls[1]: 404})
        self.assertEqual(r.status, "ok", r.message)
        self.assertEqual([p["title"] for p in saved], ["Health Care Aide"])
        self.assertEqual(len(asked), 3)


class JazzHrWithoutJobData(unittest.TestCase):
    def test_the_page_itself_is_read(self):
        html = (FIX / "jazzhr_job_without_data.html").read_text(encoding="utf-8")
        self.assertNotIn("JobPosting", html)
        j = beaumont_jazzhr.parse_job_page(html, "https://x.applytojob.com/apply/W5b6ZYFHVi/Client-Support-Worker")
        self.assertEqual(j["title"], "Client Support Worker (2026-445-CC)")
        self.assertEqual((j["location"], j["employment_status"]), ("Toronto, ON", "Part Time"))
        self.assertEqual(j["closing_date"], "2026-12-23")
        self.assertIn("seniors who have experienced homelessness", j["text"])
        with self.assertRaises(beaumont_jazzhr.ParseError):
            beaumont_jazzhr.parse_job_page("<html>Gone</html>", "https://x.applytojob.com/apply/W5b6ZYFHVi/x")


class AvantiPlus(unittest.TestCase):
    ID = "9e71907e-f17b-4a59-a9d4-cc05d8010a29"
    SRC = {"id": "archway", "company": "Archway", "url": "https://plus.avanti.ca/job-board/" + ID}

    @staticmethod
    def post(n, status, **more):
        def p(text):
            return {"type": "paragraph", "content": [{"type": "text", "marks": [{"type": "bold"}], "text": text}]}
        blocks = [p("JOB POSTING #2026-160-03"), p("Wage: $26.78 per hour"),
                  {"type": "bulletList", "content": [{"type": "listItem", "content": [p("Pays people on time")]}]},
                  p("Closing Date: January 10, 2027")]
        return {"jobPostId": f"id-{n}", "jobId": n, "jobTitles": {"en-CA": f"Clerk {n}"}, "postStatus": status, "city": "Abbotsford ",
                "subdivisionCode": "CA-BC", "postedDate": "2026-12-19T22:47:28Z", "descriptions": {"en-CA": json.dumps(blocks)},
                "employmentClassification": {"employmentTypes": ["PART_TIME"], "positionTerms": ["PERMANENT"]}, "payType": "HOURLY",
                "minCompensation": 25, "maxCompensation": 32, "includeCompensationOnJobPost": False, **more}

    def test_only_open_jobs_and_only_pay_the_employer_shows(self):
        body = json.dumps({"items": [self.post(1, "POSTED"), self.post(2, "CLOSED"), self.post(3, "ARCHIVED"),
                                     self.post(4, "POSTED", includeCompensationOnJobPost=True)]})
        r, saved, _ = run(avanti_plus, self.SRC, {f"https://plus.avanti.ca/api/public/companies/{self.ID}/job-posts": body})
        self.assertEqual((r.status, [p["title"] for p in saved]), ("ok", ["Clerk 1", "Clerk 4"]))
        one, four = saved[0]["structured"], saved[1]["structured"]
        self.assertEqual(saved[0]["posting_url"], f"https://plus.avanti.ca/job-board/{self.ID}/id-1/view")
        self.assertEqual((one["location"], one["employment_status"]), ("Abbotsford, BC", "Part time, Permanent"))
        self.assertEqual((one["posted_date"], one["closing_date"]), ("2026-12-19", "2027-01-10"))
        self.assertIn("$26.78", one["salary_text"])                  # from the text: the range is not shown to visitors
        self.assertEqual(four["salary_text"], "$25.00 to $32.00 an hour")
        self.assertEqual(saved[0]["document_text"].splitlines()[2], "Pays people on time")

    def test_a_changed_site_is_reported(self):
        for body in ("<html>", '{"items": null}'):
            with self.assertRaises(avanti_plus.ParseError):
                avanti_plus.parse_list(body.encode(), self.SRC)
        with self.assertRaises(avanti_plus.ParseError):
            avanti_plus.company({"url": "https://ymcacalgary.myavanti.ca/"})


class Pinpoint(unittest.TestCase):
    FEED = "https://careers.reena.org/en/jobs.rss"
    SRC = {"id": "reena", "company": "Reena", "url": "https://careers.reena.org/", "feed": FEED}

    @staticmethod
    def feed(*items):
        def item(url, title, department, location):
            text = (f"<h1>{title}</h1><p><strong>Department: </strong>{department}</p><p>Employment Type: Part Time</p>"
                    f"<p>Location: {location}</p><p>Compensation: CA$19.70 / hour</p>").replace("<", "&lt;").replace(">", "&gt;")
            return (f"<item><title>{title} </title><link>{url}</link><pubDate>Tue, 01 Sep 2026 21:51:27 +0100</pubDate>"
                    f"<content:encoded>{text}</content:encoded></item>")
        return ('<?xml version="1.0"?><rss xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel><title>Careers</title>'
                + "".join(item(*i) for i in items) + "</channel></rss>")

    def test_the_feed_holds_everything(self):
        jobs = "https://careers.reena.org/jobs/"
        xml = self.feed((jobs + "573660", "Driver", "927 Clarke Ave. West, Thornhill, ON L4J 8G6", "Day Services"),
                        (jobs + "2", "Clerk", "Outreach", "Day Services"),
                        ("https://elsewhere.example.com/jobs/3", "Not theirs", "Outreach", "Thornhill"))
        r, saved, _ = run(pinpoint, self.SRC, {self.FEED: xml})
        self.assertEqual((r.status, [p["title"] for p in saved]), ("ok", ["Driver", "Clerk"]))
        one = saved[0]["structured"]
        self.assertIn("Thornhill, ON", one["location"])              # the address stands under Department
        self.assertIsNone(saved[1]["structured"].get("location"))      # no town named: sources.json says where
        self.assertEqual((saved[0]["source_job_id"], one["posted_date"], one["employment_status"]), ("573660", "2026-09-01", "Part Time"))
        self.assertIn("19.70", one["salary_text"])

    def test_not_a_plain_feed(self):
        for body in (b"<html><p>", b'<!DOCTYPE x [<!ENTITY a "b">]><rss><channel/></rss>', b"<rss/>"):
            with self.assertRaises(pinpoint.ParseError):
                pinpoint.parse_feed(body, self.SRC)


class ZohoRecruit(unittest.TestCase):
    URL = "https://caask.zohorecruit.ca/jobs/Careers"
    SRC = {"id": "caasask", "company": "CAA Saskatchewan", "url": URL}

    @staticmethod
    def job(number, title, city, **more):
        return {"id": number, "Posting_Title": title, "City": city, "Country": "Canada", "Job_Type": "Full time", "Publish": True, **more}

    def listing(self, *jobs):
        return f'<input type="hidden" value="{html.escape(json.dumps(jobs))}" id="jobs">'

    def detail(self, job):                                             # written the way the page's own script writes it
        data = json.dumps([job]).replace("\\", "\\\\").replace('"', "\\x22").replace("-", "\\-").replace("'", "\\'")
        return f"<script>var jobs = JSON.parse('{data}');</script>"

    def test_list_and_job_page(self):
        broker = self.job("12", "Insurance Broker - Saskatoon, SK", "Saskatoon")
        full = {**broker, "State": "Saskatchewan", "Date_Opened": "2026-12-15",
                "Job_Description": '<h4 style="font-weight:600">What you\'ll do</h4><p>Sell "auto" insurance - daily.</p><p>Closing Date: January 9, 2027</p>'}
        london = self.job("13", "Executive", "London", Country="United Kingdom")
        with_text = self.job("14", "Travel Consultant", "Regina", Job_Description="<p>Plan trips.</p>")
        hidden = self.job("15", "Not shown", "Regina", Publish=False)
        r, saved, asked = run(zoho_recruit, self.SRC, {self.URL: self.listing(broker, london, with_text, hidden),
                                                       self.URL + "/12": self.detail(full)})
        self.assertEqual(r.status, "ok", r.message)
        self.assertEqual(asked, [self.URL, self.URL + "/12"])          # job 14's posting is on the list already
        saved = {p["source_job_id"]: p for p in saved}
        self.assertEqual({k: p["title"] for k, p in saved.items()}, {"12": "Insurance Broker - Saskatoon, SK", "14": "Travel Consultant"})
        job = saved["12"]
        self.assertEqual(job["structured"]["location"], "Saskatoon, Saskatchewan")
        self.assertEqual((job["structured"]["posted_date"], job["structured"]["closing_date"]), ("2026-12-15", "2027-01-09"))
        self.assertIn("What you'll do", job["document_text"])
        self.assertIn('Sell "auto" insurance - daily.', job["document_text"])

    def test_empty_changed_and_wrong_pages(self):
        self.assertEqual(run(zoho_recruit, self.SRC, {self.URL: self.listing()})[0].status, "no_postings_found")
        self.assertEqual(run(zoho_recruit, self.SRC, {self.URL: "<p>Careers</p>"})[0].status, "parse_failed")
        r, _, asked = run(zoho_recruit, {**self.SRC, "url": "https://example.com/jobs/Careers"}, {})
        self.assertEqual((r.status, asked), ("parse_failed", []))


class JobsOnANamedHiringSite(unittest.TestCase):
    """Outward Bound Canada's own page links to its postings on employmenthero.com."""

    def test_only_links_to_that_host_and_path_count(self):
        page = "".join(f'<a href="{u}">x</a>' for u in (
            "https://employmenthero.com/en-ca/jobs/position/outward-bound-canada-instructor-3t/", "/en-ca/jobs/position/outward-bound-canada-x/",
            "https://employmenthero.com/en-ca/jobs/position/other-org-cook-9z/",
            "https://example.com/en-ca/jobs/position/outward-bound-canada-y/"))
        base, path = "https://www.outwardbound.ca/about/careers/", "/en-ca/jobs/position/outward-bound-canada-"
        self.assertEqual(schema_jobs.job_links(page, base, path, "employmenthero.com"),
                         ["https://employmenthero.com/en-ca/jobs/position/outward-bound-canada-instructor-3t/"])
        self.assertEqual(len(schema_jobs.job_links(page, base, path)), 1)      # without it: the page's own site only

    def test_a_place_that_names_canada_twice_says_it_once(self):
        place = lambda town, region: schema_jobs._place({"address": {"addressLocality": town, "addressRegion": region}})
        self.assertEqual([place("Canada", "Canada"), place("Quebec", "Quebec"), place("Mississauga", "ON"), place(None, None)],
                         ["Canada", "Quebec, Quebec", "Mississauga, ON", None])


class Registered(unittest.TestCase):
    def test_in_the_list_of_readers(self):
        self.assertIs(ADAPTERS["easyapply"], easyapply)
        for name, module in (("own_pages", own_pages), ("avanti_plus", avanti_plus), ("pinpoint", pinpoint)):
            self.assertIs(ADAPTERS[name], module)


def pdf(*lines):
    """A small PDF file with these lines of text."""
    draw = "BT /F1 11 Tf 40 760 Td 14 TL " + " ".join(f"({x}) Tj T*" for x in lines) + " ET"
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            f"<< /Length {len(draw)} >>\nstream\n{draw}\nendstream", "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, starts = "%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        starts.append(len(out))
        out += f"{i} 0 obj\n{o}\nendobj\n"
    table = "".join(f"{s:010d} 00000 n \n" for s in starts)
    return (f"{out}xref\n0 6\n0000000000 65535 f \n{table}trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n{len(out)}\n%%EOF").encode()


def docx(*lines, head=""):
    ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    body = "".join(f"<w:p><w:r><w:t>{x}</w:t></w:r></w:p>" for x in lines)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", f"{head}<w:document {ns}><w:body>{body}</w:body></w:document>")
    return buf.getvalue()


class PdfList(unittest.TestCase):
    """A careers page with one PDF or Word file per job (Elizabeth Fry, CMHA Ottawa)."""
    URL = "https://fry.example/careers/"
    SRC = {"id": "f", "company": "F", "url": URL}
    DUTIES = ["Prepares meals for the residents and keeps the kitchen clean and safe every day of the week."] * 4

    def go(self, src, pages, robots=lambda u: True):
        def get(url, **_):
            body = pages[url]
            return Fetched(url, url, 200, "text/html", body if isinstance(body, bytes) else body.encode(), "sha", "2026-12-22T00:00:00+00:00")
        with tempfile.TemporaryDirectory() as tmp:
            r = pdf_list.fetch_source(src, Path(tmp), fetch_fn=get, robots_fn=robots, sleep=lambda s: None)
        return r, {p["title"]: p for p in r.postings}

    def test_titles_places_and_texts(self):
        page = """<nav><a href="/menu.pdf">Menu</a></nav><main><h2>Housing</h2>
          <a href="/a.pdf">Cook – Relief – Rosewood, Surrey, BC (#26-RS-045)</a>
          <h3>Outreach Worker</h3><p>Join us.</p><a href="http://fry.example/b.docx">Click Here</a>
          <h3>Driver</h3><a href="https://files.example/c.pdf">View Posting (PDF)</a>
          <a href="/report.pdf">Annual Report</a></main>"""
        files = {"https://fry.example/a.pdf": pdf("Wage: $22.50 per hour", *self.DUTIES),
                 "https://fry.example/b.docx": docx("Location: Ottawa, ON", "Closing date: January 15, 2027", *self.DUTIES),
                 "https://files.example/c.pdf": pdf("A scan")}
        r, jobs = self.go(dict(self.SRC, skip_links="report"), {self.URL: page, **files})
        self.assertEqual(r.status, "ok", r.message)
        self.assertEqual(list(jobs), ["Cook – Relief – Rosewood, Surrey, BC (#26-RS-045)", "Outreach Worker", "Driver"])
        cook, worker, driver = jobs.values()
        self.assertEqual(cook["structured"]["location"], "Rosewood, Surrey, BC")
        self.assertIn("$22.50", cook["structured"]["salary_text"])
        self.assertIn("Prepares meals", cook["document_text"])
        self.assertEqual((worker["structured"]["location"], worker["structured"]["closing_date"]), ("Ottawa, ON", "2027-01-15"))
        self.assertEqual(driver["posting_url"], self.URL)                # kept on another host: visitors open the page
        self.assertIn("no readable text", driver["retrieval_error"])

    def test_words_that_only_describe_the_link_are_no_title(self):
        for words in ("Click Here", "click here for the full posting.", "Download Job Description", "Learn More", "PDF", "Voir l'offre", "Download a full description of the opportunity here",
                      "Click here for further details.", "See offer", "Téléchargez l’offre ici", "Consultez l'annonce"):
            self.assertTrue(pdf_list.VAGUE.fullmatch(words), words)
        for words in ("Cook", "Information Officer", "Job Developer", "Reader Services Clerk", "Office Clerk"):
            self.assertFalse(pdf_list.VAGUE.fullmatch(words), words)
        self.assertEqual(pdf_list.TAIL.sub("", "Coordinator, GIS View PDF"), "Coordinator, GIS")

    def test_section_headings_numbers_and_dates_are_not_the_title(self):
        page = """<h2>Open Positions:</h2><a href="/a.pdf">PDF</a>
          <h3>Court Clerk</h3><a href="/b.pdf">#WECAS-26-13</a><a href="/b.pdf">Learn More &amp; Apply</a>
          <a href="/c.pdf">2026-096 – Case Manager (Queen West)</a> <a href="/d.pdf">Supervisor – Apply by October 1, 2026</a>
          <a href="/e.pdf">Cutter Casual</a> <a href="/e.docx">Cutter Casual: Word Document</a>"""
        rows = pdf_list.parse_listing(page, self.URL, self.SRC)
        self.assertEqual([(r["title"], r["job_id"], r["closing_text"]) for r in rows],
                         [(None, None, None), ("Court Clerk", None, None), ("Case Manager (Queen West)", "2026-096", None),
                          ("Supervisor", None, "October 1, 2026"), ("Cutter Casual", None, None)])
        job = pdf_list.parse_document(pdf("Position Title: Cook", *self.DUTIES), rows[0])        # the document names it
        self.assertEqual(job["title"], "Cook")
        self.assertEqual(pdf_list.parse_document(pdf(*self.DUTIES), rows[3])["closing_date"], "2026-10-01")
        with self.assertRaises(pdf_list.ParseError):
            pdf_list.parse_document(pdf(*self.DUTIES), rows[0])
        # a card that names the public's last day and pay that stands among other amounts (Sunshine Coast Regional District)
        cards = {**self.SRC, "job_selector": ".card", "row_closing": r"Closing date: (.+?)\s*$"}
        row = pdf_list.parse_listing('<div class="card"><h3>Cook</h3><a href="/f.pdf">here</a><p>Closing date: 4:30pm on Monday, January 4 2027</p></div>',
                                     self.URL, cards)[0]
        job = pdf_list.parse_document(pdf("Internal Closing Date: December 21, 2026", "up to $1250 for massage", "a wage rate of $ 36.24 per hour",
                                          *self.DUTIES), row, pay_pattern=r"wage rate of\s+(\$\s*[\d.]+\s+per hour)")
        self.assertEqual((job["closing_date"], job["salary_text"]), ("2027-01-04", "$36.24 per hour"))
        named = pdf_list.parse_document(pdf("APPLICATIONS ARE INVITED FOR THE POSITION OF", "Nutrition Officer", *self.DUTIES), rows[0],
                                        title_pattern=r"POSITION OF\s+(.+?)\n")
        self.assertEqual(named["title"], "Nutrition Officer")

    def test_a_title_is_only_the_jobs_name(self):
        for shown, name in (("Position: Counselor – Adult", "Counselor – Adult"), ("Cook (Internal/External)", "Cook"),
                            ("Community Service Worker, Full Time | Deadline: December 15, 2026", "Community Service Worker, Full Time"),
                            ("Partnerships Manager (Office: 8210 Yellowhead Trail NW, Edmonton, AB T5B 1G5).", "Partnerships Manager"),
                            ("Sales Associate at ReStore South (4004 – 99 Street NW, Edmonton, AB T6E 3N5)", "Sales Associate at ReStore South"),
                            ("Data Analyst – Sept 2026", "Data Analyst"), ("Manager – Homeshare (Job Description Attached)", "Manager – Homeshare"),
                            ("Senior InHouse Counsel Job Posting – Hybrid Role", "Senior InHouse Counsel – Hybrid Role"),
                            ("Case Manager (12-Month Term)", "Case Manager (12-Month Term)"), ("Position Coordinator", "Position Coordinator"),
                            ("Nurse – External Relations", "Nurse – External Relations"),
                            ("Housing Programs Coordinator – 1 full time position available.", "Housing Programs Coordinator")):
            self.assertEqual(pdf_list.tidy_title(shown), name)
        self.assertEqual(pdf_list._value("Permanent Full -Time Program: Maintenance Start Date: ASAP"), "Permanent Full-time")
        self.assertEqual(pdf_list._value("Surrey, New Westminster Hourly Rate: $31.56"), "Surrey, New Westminster")
        self.assertTrue(pdf_list.VAGUE.fullmatch("Closing date"))
        page = '<main><p>Case Manager</p><p>' + 'The case manager supports young people. ' * 5 + '</p><a href="/a.pdf">LEARN MORE</a></main>'
        self.assertEqual(pdf_list.parse_listing(page, self.URL, {"title_selector": "p"})[0]["title"], "Case Manager")
        for vague in ("Learn more + apply", "Read the job posting for details."):
            self.assertTrue(pdf_list.VAGUE.fullmatch(vague), vague)
        self.assertEqual(pdf_list.tidy_title("Offre d’emploi – Créateur.trice de contenu"), "Créateur.trice de contenu")
        page = '<main><a href="/media/Social Worker (Full Time) 2026.pdf">Social Worker</a></main>'
        self.assertEqual(pdf_list.parse_listing(page, self.URL, {})[0]["url"].rsplit("/", 1)[1], "Social%20Worker%20(Full%20Time)%202026.pdf")

    def test_short_links_start_where_the_page_says(self):
        """Durham North's page has <base href="https://www.cldn.ca/">; an address on another site is not followed."""
        page = '<base href="{}"><h3>Team Leader</h3><a href="docs/leader.pdf">Read more</a>'
        for base, wanted in (("https://org.example/", "https://org.example/docs/leader.pdf"), ("", "https://org.example/about/docs/leader.pdf"),
                             ("https://elsewhere.example/", "https://org.example/about/docs/leader.pdf")):
            rows = pdf_list.parse_listing(page.format(base), "https://org.example/about/careers", {})
            self.assertEqual([r["url"] for r in rows], [wanted], base)
        rows = own_pages.parse_listing('<base href="/"><a href="jobs/cook">Cook</a>', "https://org.example/about/careers", {"job_path": "^/jobs/"})
        self.assertEqual([r["url"] for r in rows], ["https://org.example/jobs/cook"])

    def test_the_postings_number_and_status_are_not_the_jobs(self):
        """KW Habilitation: "(Job ID: 26123189)" in the title, and "Vacancy Status: This posting relates to current vacancies"."""
        page = f"<h1>PART-TIME Worker (Job ID: 26123189)</h1><main>{LONG}<p>Vacancy Status: This posting relates to current vacancies.</p></main>"
        job = own_pages.parse_job_page(page, "https://org.example/jobs/worker", {})
        self.assertEqual((job["title"], job["employment_status"]), ("PART-TIME Worker", None))

    def test_job_pages_that_differ_only_after_the_question_mark(self):
        """St. Andrew's College (and other schools with the same website builder)."""
        page = LONG + "".join(f'<a href="{u}">{n}</a>' for u, n in (("/page/detail?pk=12&nc=3", "Counsellor"), ("/page/detail?pk=13&nc=3", "Custodian"),
                                                              ("/page/detail?sort=name", "By name"), ("/page/news?pk=14", "News")))
        rule = {"job_path": "^/page/detail$", "job_query": r"^pk=\d+"}
        rows = own_pages.parse_listing(page, "https://org.example/careers", rule)
        self.assertEqual([(r["title"], r["url"].split("/")[-1]) for r in rows], [("Counsellor", "detail?pk=12&nc=3"), ("Custodian", "detail?pk=13&nc=3")])
        self.assertEqual(own_pages.parse_listing(page, "https://org.example/careers", {"job_path": "^/page/detail$"}), [])

    def test_invisible_characters_are_not_part_of_a_title(self):
        page = '<h1>F\u200dull Time Recep\u00adtionist</h1>'
        self.assertEqual(own_pages._text(BeautifulSoup(page, "html.parser").h1), "Full Time Receptionist")

    def test_cards_with_the_title_below_the_link(self):
        page = """<div class="card"><a href="/a.pdf">Job Posting</a><h4>Director</h4></div>
                  <div class="card"><a href="/b.pdf">Job Posting</a><h4>Usher</h4></div>"""
        rows = pdf_list.parse_listing(page, self.URL, dict(self.SRC, job_selector=".card"))
        self.assertEqual([(r["title"], r["url"][-6:]) for r in rows], [("Director", "/a.pdf"), ("Usher", "/b.pdf")])

    def test_a_job_that_links_to_another_jobs_document_does_not_rename_it(self):
        card = '<li class="card"><a class="name">{}</a><div><a href="{}">See the posting here</a></div></li>'
        page = card.format("Accountant", "/a.pdf") + card.format("Peer Worker", "/a.pdf") + card.format("Cook", "/b.pdf")
        rows = pdf_list.parse_listing(page, self.URL, dict(self.SRC, job_selector=".card", title_selector=".name"))
        self.assertEqual([(r["title"], r["url"].rsplit("/", 1)[1]) for r in rows], [("Accountant", "a.pdf"), ("Cook", "b.pdf")])

    def test_a_branch_named_at_the_start_gives_the_town(self):
        """YMCA of Central East Ontario: "Hourly – Belleville Branch" is work in Belleville, not at the head office in Peterborough."""
        places, row = {"Balsillie Branch": "Peterborough, ON", "Belleville Branch": "Belleville, ON"}, {"title": "Personal Trainer"}
        for first, place in (("Hourly – Belleville Branch", "Belleville, ON"), ("Hourly – Balsillie Branch", "Peterborough, ON"), ("Hourly", None)):
            self.assertEqual(pdf_list.parse_document(pdf("Personal Trainer", first, *self.DUTIES), row, places)["location"], place)

    def test_a_document_that_cannot_be_read_is_reported(self):
        for body in (b"<html>", docx("Short"), docx(*self.DUTIES)[:60], docx(*self.DUTIES, head="<!DOCTYPE x>"), b"\xd0\xcf\x11\xe0old"):
            with self.assertRaises(pdf_list.ParseError):
                pdf_list.document_text(body)

    def test_a_card_that_is_one_big_link(self):
        page = ('<main><div><p class="t">Director</p></div><a class="card" href="/2026-manager-job-posting/"><p class="t">Senior Manager</p>'
                '<p>Hybrid / Remote</p><p>Creemore, Ontario</p></a></main>')
        rows = pdf_list.parse_listing(page, self.URL, dict(self.SRC, doc_path="job-posting", job_selector="a.card", title_selector=".t"))
        self.assertEqual([(r["title"], r["url"]) for r in rows], [("Senior Manager", "https://fry.example/2026-manager-job-posting/")])

    def test_no_documents_is_an_empty_list_only_when_the_page_says_so(self):
        page = {self.URL: "<main><p>There are no openings right now.</p></main>"}
        self.assertEqual(self.go(self.SRC, page)[0].status, "parse_failed")
        self.assertEqual(self.go(dict(self.SRC, empty_text="no openings"), page)[0].status, "no_postings_found")

    def test_robots_rules_are_kept(self):
        self.assertEqual(self.go(self.SRC, {}, robots=lambda u: False)[0].status, "blocked_by_robots")
        page = {self.URL: '<main><a href="/a.pdf">Cook</a></main>'}
        _, jobs = self.go(self.SRC, page, robots=lambda u: not u.endswith(".pdf"))
        self.assertIn("robots.txt", jobs["Cook"]["retrieval_error"])


class PagesWithoutText(unittest.TestCase):
    """A robot check in place of the careers page: the run says what the page says, and no saved job is touched."""
    CHECK = ("<html><head><title>One moment, please...</title></head><body><h1>Please wait while your request is being verified..."
             "</h1></body></html>")

    def run_reader(self, reader, **source):
        src = {"id": "test", "company": "Test Society", "url": "https://x.org/careers/", **source}
        page = Fetched(src["url"], src["url"], 200, "text/html", self.CHECK.encode(), "sha", "2026-12-23T00:00:00+00:00")
        with tempfile.TemporaryDirectory() as tmp:
            return reader.fetch_source(src, Path(tmp), fetch_fn=lambda *a, **k: page, robots_fn=lambda *a, **k: True, sleep=lambda s: None)

    def test_the_message_names_what_the_page_says(self):
        for reader, source in ((own_pages, {"job_path": "^/jobs/"}), (pdf_list, {})):
            r = self.run_reader(reader, **source)
            self.assertEqual(r.status, "parse_failed", reader.__name__)
            self.assertIn("One moment, please...", r.message)
            self.assertIn("robot check", r.message)
            self.assertNotIn("layout", r.message)

    def test_a_page_that_only_sends_visitors_on(self):
        page = BeautifulSoup('<meta http-equiv="refresh" content="0;/check?r=%2Fcareers"><p></p>', "html.parser")
        self.assertIn('sends visitors on to "0;/check?r=%2Fcareers"', own_pages.says(page))


class ListedTitles(unittest.TestCase):
    def test_invisible_characters_are_not_part_of_a_title(self):
        """Energy Safety Canada's ADP list: a search for the title would not find it. The same for a title from the job's own page."""
        source = {"id": "x", "company": "X", "url": "https://org.example/careers"}
        rows = [{"url": f"https://org.example/{i}", "job_id": str(i), "title": "\u200b\u200bH2S Alive Instructor\u200b", "text": "t" * 300} for i in (1, 2)]
        with tempfile.TemporaryDirectory() as d:
            listed_jobs.save(source, d, rows)
            saved = json.loads((Path(d) / "raw/x/postings.json").read_text())["postings"]
            self.assertEqual({p["title"] for p in saved}, {"H2S Alive Instructor"})
            listed_jobs.save(source, d, rows, read=lambda r: {"title": "H2S\u200b Instructor", "text": "t" * 300})
            saved = json.loads((Path(d) / "raw/x/postings.json").read_text())["postings"]
            self.assertNotIn("\u200b", "".join(p["title"] for p in saved))

    def test_a_copy_that_never_had_a_name_goes_when_its_link_is_gone(self):
        """Habitat for Humanity Edmonton: a file no page or document named made every collection fail."""
        source = {"id": "x", "company": "X", "url": "https://org.example/careers"}
        row = lambda i, title: {"url": f"https://org.example/{i}.pdf", "job_id": None, "title": title, "text": "t" * 300}
        with tempfile.TemporaryDirectory() as d:
            titles = lambda: [(p["title"], p["listed_now"]) for p in json.loads((Path(d) / "raw/x/postings.json").read_text())["postings"]]
            listed_jobs.save(source, d, [row(1, "Cook"), row(2, None), row(3, "Driver")])
            self.assertIn((None, True), titles())                       # while it is listed, the failure is reported
            listed_jobs.save(source, d, [row(1, "Cook")])
            self.assertEqual(titles(), [("Cook", True), ("Driver", False)])


class UkgCards(unittest.TestCase):
    def test_the_title_stands_on_the_card_when_the_link_says_learn_more(self):
        """YW Calgary: without its title a practicum could not be left out by "skip_titles"."""
        job = ("https://recruiting.ultipro.ca/ABC1000YW/JobBoard/e680e1fa-7418-48fc-b6dc-39c22c9f3110/OpportunityDetail?opportunityId="
               "504381d7-b27c-45a0-9970-402d0991da0")
        page = LONG + "".join(f'<article><h6>{name}</h6><p>About it.</p><a href="{job}{n}">Learn More</a></article>'
                              for n, name in ((1, "Childcare Worker"), (2, "Childcare Practicum")))
        rows = ukg_jobs.parse_listing(page, "https://org.example/careers/")
        self.assertEqual([r["title"] for r in rows], ["Childcare Worker", "Childcare Practicum"])


class OnePage(unittest.TestCase):
    """All jobs on one page, each in a block that opens (YMCA of Hamilton Burlington Brantford)."""
    URL = "https://ymca.example/jobs"
    SRC = {"id": "y", "company": "Y", "url": URL, "job_selector": ".accordion-item", "title_selector": "h4"}

    @staticmethod
    def block(title, text=LONG, link=""):
        return f'<div class="accordion-item"><h4><button>{title}</button></h4><div>{text}{link}</div></div>'

    def test_each_block_is_a_job_with_an_address_that_stays_the_same(self):
        apply = '<a href="https://hiring.example/42">View Posting</a>'
        page = (self.block("Éducateur - Hamilton", "<p><strong>Location</strong>: 79 James St South, Hamilton, ON</p>"
                           "<p><strong>Rate of Pay:</strong> $19.25 per hour</p>" + LONG, apply)
                + self.block("Cook") + self.block("Cook") + self.block("Volunteer", "<p>Call us.</p>"))
        r, saved, _ = run(one_page, self.SRC, {self.URL: page})
        self.assertEqual(r.status, "ok", r.message)
        self.assertEqual([p["canonical_url"] for p in saved],
                         [f"{self.URL}#educateur-hamilton", f"{self.URL}#cook", f"{self.URL}#cook-2"])
        first = saved[0]
        self.assertEqual((first["title"], first["posting_url"], first["application_url"]),
                         ("Éducateur - Hamilton", self.URL, "https://hiring.example/42"))
        self.assertIn("Hamilton, ON", first["structured"]["location"])
        self.assertIn("$19.25", first["structured"]["salary_text"])
        self.assertIn("Provides care", first["document_text"])

    def test_a_long_text_is_split_at_its_headings(self):
        page = (f"<main><h2>About us</h2><p>Hello.</p><div class='jobs'><div><h3>Cook</h3></div><p>{LONG}</p><ul><li>Cooks well</li></ul>"
                f"<div><h3>Coordinator</h3><h3>Outreach Program</h3><section>{LONG}</section></div></div>"
                "<h3>Volunteer</h3><p>Call us.</p><form>Name</form><p>Our address</p></main>")
        src = {k: v for k, v in self.SRC.items() if "selector" not in k}
        rows = one_page.parse_page(page, self.URL, dict(src, heading_selector="h3", until="form"))
        self.assertEqual([r["title"] for r in rows], ["Cook", "Coordinator – Outreach Program"])
        self.assertIn("Cooks well", rows[0]["text"])
        self.assertNotIn("Hello", rows[0]["text"])
        self.assertNotIn("Our address", rows[1]["text"])
        rows = one_page.parse_page(self.block("Support Worker (Click to Expand)"), self.URL, self.SRC)
        self.assertEqual(rows[0]["title"], "Support Worker")

    def test_the_menu_of_the_site_is_not_part_of_the_only_job(self):
        menu = "<ul><li>Shop</li><li>Donate</li></ul>"
        page = (f"<div><a href='#main'>Skip to content</a><header><nav>{menu}</nav>Cart 0</header><main><header>Posted by the office</header>"
                f"<h3>Cook</h3><p>{LONG}</p></main><footer>Our address</footer></div>")
        src = {k: v for k, v in self.SRC.items() if "selector" not in k}
        text = one_page.parse_page(page, self.URL, dict(src, heading_selector="h3"))[0]["text"]
        self.assertIn("Posted by the office", text)
        for gone in ("Shop", "Skip to content", "Cart 0", "Our address"):
            self.assertNotIn(gone, text)
        page = f"<div><footer>{menu}<h3>Cook</h3><p>{LONG}</p></footer></div>"            # the job itself stands in the footer
        self.assertEqual([r["title"] for r in one_page.parse_page(page, self.URL, dict(src, heading_selector="h3"))], ["Cook"])

    def test_part_time_in_a_title_is_not_a_country(self):
        for title, place in (("Custodian, PT", None), ("Elementary EA - PT", None), ("Analyst - IT", None), ("Cook - Regina, SK", "Regina, SK")):
            row = one_page.parse_page(self.block(title), self.URL, self.SRC)[0]
            self.assertEqual((row["title"], row["location"]), (title, place))
        self.assertIsNone(pdf_list.place_in_title("Elementary EA - PT"))

    def test_a_job_marked_as_filled_is_left_out(self):
        page = self.block("Cook") + self.block("Navigator").replace("<p>", "<p>(POSITION FILLED)</p><p>", 1)
        self.assertEqual([r["title"] for r in one_page.parse_page(page, self.URL, self.SRC)], ["Cook", "Navigator"])
        self.assertEqual([r["title"] for r in one_page.parse_page(page, self.URL, dict(self.SRC, skip_text="position filled"))], ["Cook"])

    def test_a_block_with_only_a_link_is_read_from_its_document(self):
        doc = "https://ymca.example/media/4977"
        page = '<div class="accordion-item"><h4>Cook Lead</h4><a href="/media/4977">View Posting</a></div>'

        def get(url, **_):
            body = page.encode() if url == self.URL else pdf("Location: Haliburton, ON", *PdfList.DUTIES)
            return Fetched(url, url, 200, "text/html", body, "sha", "2026-12-22T00:00:00+00:00")
        with tempfile.TemporaryDirectory() as tmp:
            r = one_page.fetch_source(self.SRC, Path(tmp), fetch_fn=get, robots_fn=lambda u: True, sleep=lambda s: None)
        job = r.postings[0]
        self.assertEqual((r.status, job["title"], job["posting_url"], job["structured"]["location"]), ("ok", "Cook Lead", doc, "Haliburton, ON"))
        self.assertIn("Prepares meals", job["document_text"])

    def test_no_blocks_is_an_empty_list_only_when_the_page_says_so(self):
        page = {self.URL: "<main><p>There are no openings right now.</p></main>"}
        self.assertEqual(run(one_page, self.SRC, page)[0].status, "parse_failed")
        self.assertEqual(run(one_page, dict(self.SRC, empty_text="no openings"), page)[0].status, "no_postings_found")

    def test_a_second_page_that_changed_marks_nothing_gone(self):
        more = "https://ymca.example/pool-jobs"
        src = dict(self.SRC, pages=[more])
        both = {self.URL: self.block("Cook"), more: self.block("Lifeguard")}

        def get(pages):
            return lambda url, **_: Fetched(url, url, 200, "text/html", pages[url].encode(), "sha", "2026-12-22T00:00:00+00:00")
        with tempfile.TemporaryDirectory() as tmp:
            for pages in (both, dict(both, **{more: "<p>New layout</p>"})):
                r = one_page.fetch_source(src, Path(tmp), fetch_fn=get(pages), robots_fn=lambda u: True, sleep=lambda s: None)
        self.assertEqual(r.status, "ok", r.message)
        self.assertEqual({p["title"]: p["listed_now"] for p in r.postings}, {"Cook": True, "Lifeguard": True})
        self.assertIn("layout may have changed", r.message)

    def test_robots_rules_are_kept(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = one_page.fetch_source(self.SRC, Path(tmp), fetch_fn=lambda *a, **k: self.fail("opened anyway"),
                                      robots_fn=lambda u: False, sleep=lambda s: None)
        self.assertEqual(r.status, "blocked_by_robots")


if __name__ == "__main__":
    unittest.main()
