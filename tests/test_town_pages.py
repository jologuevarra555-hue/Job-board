"""Towns and counties that list jobs on their own website: postings as PDF files, and CivicPlus' Jobs.aspx (chat 5, 2026-12-22)."""
import json
import tempfile
import unittest
from pathlib import Path

from pipeline.extract import extract_fields
from pipeline.fetch import Fetched, FetchError
from pipeline.sources import civicplus, listed_jobs, one_page, own_pages, pdf_list, smartrecruiters, ukg_jobs

NOW = "2026-12-22T12:00:00+00:00"
HOME = "https://www.town.ca/careers/"


def pdf(*lines):
    """A PDF with these lines of text."""
    said = " ".join(f"({x}) Tj T*" for x in lines)
    stream = f"BT /F1 12 Tf 14 TL 40 700 Td {said} ET"
    parts = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
             "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
             f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream", "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, starts = "%PDF-1.4\n", []
    for n, p in enumerate(parts, 1):
        starts.append(len(out))
        out += f"{n} 0 obj\n{p}\nendobj\n"
    at = len(out)
    out += "xref\n0 6\n0000000000 65535 f \n" + "".join(f"{s:010d} 00000 n \n" for s in starts)
    return (out + f"trailer << /Size 6 /Root 1 0 R >>\nstartxref\n{at}\n%%EOF\n").encode("latin-1")


class PdfPostings(unittest.TestCase):
    SRC = {"id": "town", "company": "Town", "url": HOME, "job_path": r"^/media/.*\.pdf$"}

    def titles(self, page, **more):
        return [r["title"] for r in own_pages.parse_listing(f"<main>{page}</main>" + "<p>Town careers</p>" * 20, HOME, {**self.SRC, **more})]

    def test_titles(self):
        for page, expected in [
                ('<a href="/media/a1/planner.pdf?sfvrsn=3a1e">Planner II (PDF)</a>', ["Planner II"]),
                ('<a href="/media/a1/x.pdf">Job Posting – Custodian Worker</a>', ["Custodian Worker"]),
                ('<h3>Deputy Clerk</h3><a href="/media/a1/dc.pdf">Full Job Description</a>', ["Deputy Clerk"]),
                ('<table><tr><td>Lifeguard</td><td>Dec 30</td><td><a href="/media/b/l.pdf">View</a></td></tr></table>', ["Lifeguard"]),
                # a heading over several files is the page's, not a job's: the files' names then
                ('<h3>Public Works</h3><a href="/media/a1/2026-54-truck-driver-external-job-posting-july-2026.pdf">Posting</a>'
                 '<a href="/media/a2/2026-55-mechanic-job-posting.pdf">Posting</a>', ["Truck driver", "Mechanic"]),
                # the posting and its job description: one job
                ('<h3>Mechanic</h3><a href="/media/a/mechanic-posting.pdf">Posting</a> <a href="/media/a/mechanic-job-description.pdf">'
                 'Job Description</a>', ["Mechanic"]),
                ('<a href="/media/a/e.pdf">Employment Application Form</a><a href="/media/a/cupe-agreement.pdf">CUPE Agreement</a>'
                 '<a href="/media/a/p.pdf">Hiring Policy</a><a href="/media/a/b.pdf">By-law Officer</a>', ["By-law Officer"])]:
            self.assertEqual(self.titles(page), expected)
        page = '<h3>Fire Department</h3><a href="/media/a1/clerk-summer-student-summary.pdf">Posting</a>'
        self.assertEqual(self.titles(page), ["Fire Department"])
        self.assertEqual(self.titles(page, pdf_titles="file"), ["Clerk summer student"])

    def test_links_that_are_left_out(self):
        page = ('<a href="/media/a/clerk-2026.pdf"> </a><a href="/media/a/clerk-2027.pdf">Clerk</a><table>'
                '<tr><td><a href="/media/a/a.pdf">Leadhand</a></td><td>Internal Posting - employees only</td><td>Open</td></tr>'
                '<tr><td><a href="/media/a/b.pdf">Custodian</a></td><td>Internal/External Posting</td><td>Filled</td></tr>'
                '<tr><td><a href="/media/a/c.pdf">Lifeguard</a></td><td>Internal/External Posting</td><td>Open Until Filled</td></tr></table>')
        self.assertEqual(self.titles(page, skip_rows=r"\bInternal Posting\b|(?<!Until )Filled$"), ["Clerk", "Lifeguard"])

    def test_a_job_page_that_only_links_to_a_pdf(self):
        """Hay River's job page has the title, the day, and two PDFs: the posting and the job description."""
        source = {"id": "town", "company": "Town", "url": HOME, "job_path": "^/opportunity/[a-z-]+$", "pdf_on_page": True}
        pages = {HOME: '<main><a href="/opportunity/manager">Manager</a> We are hiring.</main>' + "<p>Town</p>" * 60,
                 "https://www.town.ca/opportunity/manager": '<main><h1>Project Manager</h1><p><a href="/up/manager-jd.pdf">JD</a>'
                                                            '<a href="/up/manager-ad.pdf">Ad</a></p></main>'}
        asked = []

        def fetch(url, **kw):
            asked.append(url)
            body = pages[url].encode() if url in pages else pdf(*["You will lead the building of the new water plant."] * 6)
            return Fetched(url, url, 200, "text/html", body, "sha", NOW)
        with tempfile.TemporaryDirectory() as tmp:
            own_pages.fetch_source(source, tmp, fetch_fn=fetch, robots_fn=lambda u: True, sleep=lambda s: None)
            job = json.loads((Path(tmp) / "raw" / "town" / "postings.json").read_text(encoding="utf-8"))["postings"][0]
        self.assertEqual((job["title"], asked[-1]), ("Project Manager", "https://www.town.ca/up/manager-ad.pdf"))
        self.assertIn("the new water plant", job["document_text"])

    def test_a_pdf_that_the_website_provider_keeps(self):
        """Community Builders: "Download PDF" leads to cdn.prod.website-files.com. Only the host named in sources.json is opened."""
        said = '<div class="job">Apply by December 17, 2026 <a href="https://%s/cook.pdf">Download PDF</a></div>'
        for host, read in (("files.example", True), ("elsewhere.example", False)):
            source = {"id": "town", "company": "Town", "url": HOME, "job_path": "^/job/[0-9]+$", "pdf_on_page": True,
                      "pdf_host": "files.example", "text_selector": ".job"}

            def fetch(url, **kw):
                body = (pdf(*["You will cook for the people of the house."] * 8) if url.endswith(".pdf")
                        else (f"<h1>Cook</h1>{said % host}").encode() if url != HOME else b'<main><a href="/job/7">Cook</a></main>' + b"<p>Town</p>" * 60)
                return Fetched(url, url, 200, "text/html", body, "sha", NOW)
            with tempfile.TemporaryDirectory() as tmp:
                own_pages.fetch_source(source, tmp, fetch_fn=fetch, robots_fn=lambda u: True, sleep=lambda s: None)
                job = json.loads((Path(tmp) / "raw" / "town" / "postings.json").read_text(encoding="utf-8"))["postings"][0]
            self.assertEqual("cook for the people" in (job["document_text"] or ""), read)

    def test_a_posting_whose_document_address_does_not_end_in_pdf(self):
        """Taber: "To view the full posting please click on the link below", to /home/showpublisheddocument/15851/639312."""
        source = {"id": "town", "company": "Town", "url": HOME, "job_path": "^/job/[0-9]+$", "pdf_on_page": "/showpublisheddocument/"}
        said = "Type: Full Time. To view the full posting please click on the link below. " * 4
        page = f'<main><h1>Clerk</h1><p>{said}</p><a href="/home/showpublisheddocument/15851/639312">JP26-044</a></main>'
        for word_file in (False, True):
            def fetch(url, **kw):
                if "document" in url and word_file:
                    raise FetchError(f"{url}: expected a PDF but got application/msword")
                body = (pdf(*["You will lead the building of the new water plant."] * 6) if "document" in url
                        else page.encode() if url != HOME else b'<main><a href="/job/7">Clerk</a></main>' + b"<p>Town</p>" * 60)
                return Fetched(url, url, 200, "text/html", body, "sha", NOW)
            with tempfile.TemporaryDirectory() as tmp:
                own_pages.fetch_source(source, tmp, fetch_fn=fetch, robots_fn=lambda u: True, sleep=lambda s: None)
                job = json.loads((Path(tmp) / "raw" / "town" / "postings.json").read_text(encoding="utf-8"))["postings"][0]
            self.assertIn("To view the full posting", job["document_text"])
            self.assertEqual("the new water plant" in job["document_text"], not word_file)

    def test_an_employer_in_several_towns(self):
        """Regional District of Central Kootenay: the third line of each posting names the town."""
        page = "<h1>Lifeguard</h1><main><p>Job Posting</p><p>Creston &amp; District Community Complex</p><p>Creston, BC</p>" + "<p>Swim.</p>" * 60
        source = {"company": "RDCK", "place_pattern": r"^[A-Z][A-Za-z .'-]+, BC$"}
        self.assertEqual(own_pages.parse_job_page(page, HOME, source)["location"], "Creston, BC")
        self.assertIsNone(own_pages.parse_job_page(page.replace("<p>Creston, BC</p>", ""), HOME, source)["location"])

    def test_a_title_just_before_its_block(self):
        """Wilmot and Kincardine: p.tab with the title, then the job's text beside it, for each job."""
        text = "Assists students in safely crossing roadways on their way to and from school. " * 4
        page = (f'<div class="accordion"><p class="tab"><a>FMT – Crossing Guard</a></p><div class="info"><p>{text}</p></div>'
                f'<p class="tab"><a>Labourer</a></p><div class="info"><p>{text}</p></div></div>')
        source = {"job_selector": ".accordion > .info", "title_before": "p.tab", "title_prefix": "FMT – "}
        rows = one_page.parse_page(page, HOME, source)
        self.assertEqual([(r["title"], r["url"]) for r in rows],
                         [("Crossing Guard", HOME + "#crossing-guard"), ("Labourer", HOME + "#labourer")])
        source = {"heading_selector": "h4", "title_suffix": r"\s*·.*"}
        page = f"<main><h4>Registered Nurse · $41.42/hour based on experience</h4><p>{text}</p><h4>Cook</h4><p>{text}</p></main>"
        self.assertEqual([r["title"] for r in one_page.parse_page(page, HOME, source)], ["Registered Nurse", "Cook"])

    def test_postings_for_the_towns_own_staff_only(self):
        """Frontenac writes "Internal Competition: <number>" in every posting: only the ones that never speak of outside applicants go."""
        source = next(s for s in json.loads(Path("sources.json").read_text(encoding="utf-8"))["sources"] if s["id"] == "frontenaccounty")
        block = ('<div class="accordion-item"><h3 class="accordion-item__toggle">{} – {}</h3><p>{}</p><p>Position/Status: Casual '
                 'Internal Competition: {}</p><p>' + "Prepares and serves meals to the residents. " * 8 + "</p></div>")
        page = ('<div class="sb-jobs-api">' + block.format("FMTDAD", "Dietary Aide", "Questions for\nexternal applicants.", "FMT-26-139")
                + block.format("HMSOPS", "Ferry Operator", "Existing vacancy.", "MS-26-004") + "</div>")
        rows = one_page.parse_page(page, HOME, source)
        self.assertEqual([(r["title"], r["job_id"], r["employment_status"]) for r in rows], [("Dietary Aide", "FMT-26-139", "Casual")])

    def test_the_number_of_an_internal_competition(self):
        found = extract_fields("Status: Permanent Full-time Internal Competition: MS-26-004 Hourly Rate: $29.10 per hour")[0]
        self.assertEqual((found["employment_status"], found["source_job_id"]), ("Permanent Full-time", "MS-26-004"))

    def test_download_buttons(self):
        """Town of Bonnyville, WordPress Download Manager: the button's address holds a number that is new at every visit."""
        card = ('<div class="card"><h3 class="package-title"><a href="/download/{0}/">{1}</a></h3><div>1 file(s) 91.06 KB</div>'
                '<a class="wpdm-download-link" data-downloadurl="https://www.town.ca/download/{0}/?wpdmdl={2}&amp;refresh=6b25{3}" href="#">Download</a></div>')
        page = card.format("hr-manager", "Human Resources Director", 292215, "a") + card.format("lifeguard-2", "Lifeguard", 292034, "b")
        for visit in (page, page.replace("refresh=6b25", "refresh=77")):
            self.assertEqual([(r["title"], r["url"]) for r in pdf_list.parse_listing(visit, HOME, {})],
                             [("Human Resources Director", "https://www.town.ca/download/hr-manager/?wpdmdl=292215"),
                              ("Lifeguard", "https://www.town.ca/download/lifeguard-2/?wpdmdl=292034")])
        plain = '<h3>Shelter Cook</h3><a href="https://www.town.ca/download/cook/?wpdmdl=535&amp;refresh=6b2e8">Download</a>'    # The Hope Centre
        self.assertEqual([r["url"] for r in pdf_list.parse_listing(plain, HOME, {})], ["https://www.town.ca/download/cook/?wpdmdl=535"])

    def test_jobs_on_ukg_that_the_employers_own_page_links_to(self):
        """Muskoka: its own page has the links; UKG's job page holds the posting as data."""
        job = ("https://recruiting.ultipro.ca/ABC1000TOWN/JobBoard/94fe342c-80bc-4a0d-a1a7-2c820290d10d/OpportunityDetail?opportunityId="
               "504381d7-b27c-45a0-9970-402d0991da0")
        page = (f'<p>{"Work with us. " * 30}</p><a href="{job}4">Nurse</a><a href="{job}4">Apply</a><a href="{job}5">Planner</a>'
                '<a href="https://recruiting.ultipro.ca/ABC1000TOWN/JobBoard/94fe342c-80bc-4a0d-a1a7-2c820290d10d/?q=">All jobs</a>')
        with self.assertRaisesRegex(listed_jobs.ParseError, "One moment, please"):              # not "no jobs"
            ukg_jobs.parse_listing("<title>One moment, please...</title>", HOME)
        rows = ukg_jobs.parse_listing(page, HOME)
        self.assertEqual([(r["title"], r["url"][-1]) for r in rows], [("Nurse", "4"), ("Planner", "5")])
        data = {"Title": "Nurse", "Description": "<p>Care for our residents.</p><p>Closing Date: January 20, 2027</p>", "FullTime": False,
                "PostedDate": "2026-12-16T17:02:03.224Z", "JobCategoryName": "Nursing", "PayRangeVisible": True,
                "PayRange": {"PayRangeMinimum": "36.37", "PayRangeMaximum": "38.91"}, "SupervisorName": {"DisplayNameFull": "A Person"},
                "Locations": [{"Address": {"City": "Bracebridge", "State": {"Code": "ON"}, "Country": {"Code": "CAN"}}}]}

        def html(d):
            return f"<script>var x = new US.Opportunity.CandidateOpportunityDetail({json.dumps(d)});</script>"
        got = ukg_jobs.parse_job(html(data))
        self.assertEqual((got["title"], got["location"], got["salary_text"], got["closing_date"], got["posted_date"], got["employment_status"]),
                         ("Nurse", "Bracebridge, ON", "$36.37 - $38.91 per hour", "2027-01-20", "2026-12-16", "Part time"))
        self.assertNotIn("A Person", str(got))
        data["Locations"][0]["Address"]["Country"]["Code"] = "USA"
        with self.assertRaises(listed_jobs.Elsewhere):
            ukg_jobs.parse_job(html(data))
        with self.assertRaises(listed_jobs.ParseError):
            ukg_jobs.parse_job("<p>This job is no longer available.</p>")

    def test_a_small_employers_list_on_smartrecruiters(self):
        """County of Grande Prairie and Merritt: one plain list instead of groups by place."""
        item = ('<li class="opening-job job"><a href="https://jobs.smartrecruiters.com/TownOfX/{0}-clerk"><h4>Clerk {0}</h4>'
                '<ul><li class="job-desc">Finance</li><li class="job-desc">Full-time</li></ul></a></li>')

        def page(n):
            items = "".join(item.format(100 + i) for i in range(n))
            return f'<ul class="opening-jobs js-openings-load" data-more="/TownOfX/api/more" data-page="0">{items}</ul>'
        rows, stated, pages = smartrecruiters.parse_groups(page(2), "TownOfX")
        self.assertEqual([(r["title"], r["employment_status"], r["group"]) for r in rows],
                         [("Clerk 100", "Full-time", None), ("Clerk 101", "Full-time", None)])
        self.assertEqual((stated, pages), (2, 1))
        self.assertGreater(smartrecruiters.parse_groups(page(10), "TownOfX")[1], 10)          # there may be more: nothing is closed
        self.assertEqual(smartrecruiters.parse_groups("<p>Welcome</p>", "TownOfX"), ([], 0, None))

    def test_links_that_start_from_the_pages_own_base_address(self):
        """Sainte-Julie: <base href> says where links start, so "uploads/x.pdf" is not below the careers page's own folder."""
        source = {"company": "Ville de X", "job_path": r"^/uploads/.*\.pdf$"}
        page = '<head><base href="{}"></head><p>' + "Emplois. " * 40 + '</p><a href="uploads/2026/jardinier.pdf">Jardinier</a>'
        for base in ("https://ville.example.ca/", "/"):
            rows = own_pages.parse_listing(page.format(base), "https://ville.example.ca/administration/emplois", source)
            self.assertEqual([r["url"] for r in rows], ["https://ville.example.ca/uploads/2026/jardinier.pdf"], base)
        self.assertEqual(own_pages.parse_listing(page.format("https://elsewhere.example.com/"),
                                                 "https://ville.example.ca/administration/emplois", source), [])

    def test_title_without_the_towns_name(self):
        page = "<title>Accounting Generalist - Region of Queens Municipality</title><main>" + "The Generalist supports us. " * 20 + "</main>"
        job = own_pages.parse_job_page(page, HOME, {"company": "Region of Queens Municipality"})
        self.assertEqual(job["title"], "Accounting Generalist")

    def test_the_text_of_a_pdf(self):
        text = ["The Town is hiring a Planner to review applications & plans.", "Salary: $40.10 - $45.20 per hour",
                "Closing Date: January 15, 2027"] + ["You will meet residents and write reports for council."] * 4
        listing = '<main><a href="/media/a1/planner.pdf?v=2">Planner II</a> <a href="/media/a1/scan.pdf">Clerk</a></main>' + "<p>Town</p>" * 60
        asked = []

        def fetch(url, **kw):
            asked.append((url, kw.get("expect")))
            body = pdf(*text) if "planner" in url else pdf("") if "scan" in url else listing.encode()
            return Fetched(url, url, 200, "text/html", body, "sha", NOW)
        with tempfile.TemporaryDirectory() as tmp:
            own_pages.fetch_source(self.SRC, tmp, fetch_fn=fetch, robots_fn=lambda u: True, sleep=lambda s: None)
            saved = json.loads((Path(tmp) / "raw" / "town" / "postings.json").read_text(encoding="utf-8"))["postings"]
        self.assertIn(("https://www.town.ca/media/a1/planner.pdf", "pdf"), asked)
        self.assertEqual([p["title"] for p in saved], ["Planner II", "Clerk"])
        self.assertIn("review applications & plans", json.dumps(saved[0], ensure_ascii=False))
        self.assertIn("the PDF has no text", json.dumps(saved[1]))              # a scan: listed by its title, its text not guessed at
        self.assertEqual(saved[0]["structured"]["closing_date"], "2027-01-15")


class CivicPlus(unittest.TestCase):
    BASE = "https://www.rdcounty.ca/Jobs.aspx"

    @staticmethod
    def job(name, title, days, where="jobTitle"):
        link = f"/Jobs.aspx?UniqueId=98&amp;From=All&amp;CommunityJobs=False&amp;JobID={name}"
        return (f'<div class="job"><h3><a href="{link}" id="{where}_{name[-3:]}">{title}</a></h3><span style="display:none;">12/7/2026 12:00:00 AM</span>'
                f'<span>Posted {days}</span><p>The start of the text... <a href="{link}">Full Description<span class="visuallyhidden"> for {title}</span></a></p></div>')

    def page(self, *parts):
        return f'<body><div id="divJobContentListingDetails"><div class="detailPanel">{"".join(parts)}</div></div></body>'

    def test_list(self):
        clerk = ("Tax-Clerk-264", "Tax Clerk", "December 7, 2026 |  Closes December 23, 2026 12:01 AM")
        page = self.page('<div class="featured"><h2>Featured Job Opportunities</h2>', self.job(*clerk, "jobTitleFeatured"), "</div>",
                         '<div class="listing"><h2>Board Opportunities</h2>', self.job("PAC-259", "Advisory", "November 27, 2026 2:00 PM"), "</div>",
                         '<div class="listing"><h2>Career Opportunities</h2>', self.job(*clerk),
                         self.job("Volunteer-Firefighter-099", "Volunteer Firefighter", "May 1, 2026 |  Open Until Filled"),
                         self.job("Mechanic-250", "Mechanic", "September 3, 2026 11:00 AM |  Open Until Filled"), "</div>")
        rows = civicplus.parse_listing(page, self.BASE)
        self.assertEqual([(r["title"], r["url"], r["posted_date"], r["closing_date"]) for r in rows], [
            ("Tax Clerk", "https://www.rdcounty.ca/Jobs.aspx?JobID=Tax-Clerk-264", "2026-12-07", "2026-12-23"),
            ("Mechanic", "https://www.rdcounty.ca/Jobs.aspx?JobID=Mechanic-250", "2026-09-03", None)])
        self.assertEqual(rows[0]["text"], "The start of the text...")
        self.assertEqual(civicplus.parse_listing(self.page(), self.BASE), [])          # Bighorn had no open job
        with self.assertRaises(civicplus.ParseError):
            civicplus.parse_listing("<body><p>Page not found</p></body>", self.BASE)


class LabelsThatRunTogether(unittest.TestCase):
    """Norfolk General Hospital's PDF postings (2026-12-25): several labels on one line."""
    def test_pay_and_status_end_where_the_next_label_starts(self):
        pay, value = pdf_list._pay, pdf_list._value
        self.assertEqual(pay("$41.15 - $ 58.98 Posting Date: December 22, 2026 Deadline to Apply: December 29, 2026", ""), "$41.15 - $ 58.98")
        self.assertEqual(pay(None, "Rate of Pay: $26.80 to $27.49 Posting No.: 26-209"), "$26.80 to $27.49")
        self.assertEqual(pay(None, "Pay Band: NU09; $38.08 to $45.98 (2025 rates) Posting No.: 26-145RP"), "$38.08 to $45.98 (2025 rates)")
        self.assertIsNone(pay(None, "Pay Band: NU09"))
        self.assertEqual(pay("Step 1 rate: $20.10; Step 2 rate: $22.00", ""), "Step 1 rate: $20.10; Step 2 rate: $22.00")
        self.assertEqual(value("Temporary Full Time -12 to 18 months Posting No.: 26-59"), "Temporary Full Time -12 to 18 months")


class FrenchJobPages(unittest.TestCase):
    """CIUSSS Mauricie-Centre-du-Québec and Loto-Québec (2026-12-25)."""
    def read(self, body, **settings):
        s = {"company": "X", "text_selector": ".info", **settings}
        return own_pages.parse_job_page(f"<title>T</title>{body}", "https://x.example/emplois/1", s)

    def test_a_town_in_the_title_and_a_posting_period(self):
        j = self.read("<h1>Agent(e) administratif(ve)<small>La Tuque</small></h1><div class='info'>Date d'affichage : 10 décembre 2026 au 13 janvier 2027<br>"
                      "Statut de l'emploi : TPO - Temps partiel occasionnel<br>" + "Accueille les usagers. " * 20 + "</div>", location_selector="h1 small")
        self.assertEqual((j["title"], j["location"], j["closing_date"], j["employment_status"]),
                         ("Agent(e) administratif(ve)", "La Tuque", "2027-01-13", "TPO - Temps partiel occasionnel"))

    def test_a_last_day_with_dashes(self):
        body = "<h1>Commis</h1><div class='info'>" + "Sert les clients. " * 20 + "<p>Date de fin d’affichage</p><p>05-01-2027</p><p>Type</p><p>Horaire</p></div>"
        self.assertEqual(self.read(body, day_first=True)["closing_date"], "2027-01-05")
        self.assertIsNone(self.read(body)["closing_date"])                    # not said which comes first: no guess

    def test_a_status_about_the_posting_is_not_the_kind_of_job(self):
        for said, kind in (("Accepting applications", None), ("One (1) existing vacancy", None), ("Two (2) existing vacancies", None),
                           ("Permanent full-time", "Permanent full-time"), ("Open until filled", None)):
            with self.subTest(said):
                self.assertEqual(self.read(f"<h1>Clerk</h1><div class='info'><p>Status: {said}</p>" + "<p>Helps visitors.</p>" * 20 + "</div>")["employment_status"], kind)


if __name__ == "__main__":
    unittest.main()
