"""Readers written for the non-profits: EasyApply, organizations' own pages, and JazzHR pages without job data
(real pages of 2026-12-22, trimmed)."""
import json
import tempfile
import unittest
from pathlib import Path

from pipeline.fetch import FetchError, Fetched
from pipeline.sources import ADAPTERS, avanti_plus, beaumont_jazzhr, easyapply, one_page, own_pages, pinpoint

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

    def test_job_page(self):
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


class Registered(unittest.TestCase):
    def test_in_the_list_of_readers(self):
        self.assertIs(ADAPTERS["easyapply"], easyapply)
        for name, module in (("own_pages", own_pages), ("avanti_plus", avanti_plus), ("pinpoint", pinpoint)):
            self.assertIs(ADAPTERS[name], module)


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
