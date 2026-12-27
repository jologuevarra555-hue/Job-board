"""Private employers read by the readers that exist already: what each entry in sources.json relies on (chat 4)."""
import base64
import contextlib
import gzip
import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from pipeline import browser
from pipeline.sources import one_page, own_pages, pdf_list, schema_jobs, sobeys_jobs
from scripts import find_sites


def json_ld(value, until):
    return ('<script type="application/ld+json">{"@type":"JobPosting","title":"Account Manager","datePosted":"2026-12-01",'
            f'"validThrough":"{until}","jobLocation":{{"address":{{"addressLocality":"Montreal"}}}},"baseSalary":{{"currency":"CAD",'
            f'"value":{{"value":"{value}","unitText":"HOUR"}}}},"description":"<p>Sell golf software.</p>"}}</script>')


class Lightspeed(unittest.TestCase):
    def test_pay_without_a_number_is_no_pay(self):
        self.assertIsNone(schema_jobs.parse_job_page(json_ld("TBD", "2026-12-08"))["salary_text"])
        self.assertEqual(schema_jobs.parse_job_page(json_ld("25", "2026-12-08"))["salary_text"], "$25 per hour")
        for value, unit, shown in (("18.50", "Hourly", "$18.50 per hour"), ("55000.00", "Yearly", "$55,000 per year"), ("0", "HOUR", "0 per hour")):   # Enterprise
            self.assertEqual(schema_jobs._salary({"currency": "CAD", "value": {"value": value, "unitText": unit}}), shown)

    def test_a_closing_date_the_system_made_up_is_not_shown(self):
        self.assertIsNone(schema_jobs.parse_job_page(json_ld("TBD", "2026-12-08"), None, 7)["closing_date"])
        self.assertEqual(schema_jobs.parse_job_page(json_ld("TBD", "2026-12-20"), None, 7)["closing_date"], "2026-12-20")


class RemotePlaces(unittest.TestCase):
    def test_shopify_names_no_town(self):
        page = '<main><article><header><h1>Engineering Manager</h1><p>{}</p></header><section class="copy">' + "Lead, coach and grow a team of senior engineers, with a high bar for craft and ownership. " * 5 + '</section></article></main>'
        entry = {"text_selector": ".copy", "location_selector": "header h1 + p"}
        at = "https://www.shopify.com/careers/engineering-manager_1"
        self.assertEqual(own_pages.parse_job_page(page.format("Remote - Americas"), at, entry)["location"], "Remote - Americas")
        self.assertIsNone(own_pages.parse_job_page(page.format("In person."), at, entry)["location"])

    def test_a_place_abroad_is_kept_so_the_job_can_go(self):                 # Supremex: plants in Illinois and Massachusetts
        page = '<main><h1>Folder-Gluer Operator</h1><div class="copy"><p>1500 Shore Rd</p><p>{}</p><p>' + "Runs and maintains the machine. " * 12 + '</p></div></main>'
        entry = {"text_selector": ".copy", "place_pattern": r"^[A-Z][\w .'-]+, [A-Z]{2}, \w+(?: \w+)?$"}
        for line in ("Naperville, IL, 60563", "Mississauga, ON, L5T 1K5"):
            self.assertEqual(own_pages.parse_job_page(page.format(line), "https://example.ca/job/1", entry)["location"], line)

    def test_its_own_links_written_the_old_way(self):                       # Johnston Group: http:// links on an https:// page
        page = '<main>' + "<p>Work with us in Winnipeg.</p>" * 10 + '<a href="http://example.ca/careers/analyst">Analyst</a><a href="http://other.ca/careers/cook">Cook</a></main>'
        rows = own_pages.parse_listing(page, "https://example.ca/careers/", {"job_path": "^/careers/[a-z-]+$"})
        self.assertEqual([r["url"] for r in rows], ["https://example.ca/careers/analyst"])

    def test_the_town_in_the_first_line_of_a_block(self):                    # Troy Life & Fire Safety
        page = "<ul class='jobs'><li><h4>Estimator</h4><p>Ottawa, Ontario |</p><p>" + "Prices fire alarm work for our branches. " * 8 + "</p></li></ul>"
        source = {"job_selector": ".jobs > li", "title_selector": "h4", "place_pattern": r"^[A-Z][\w .'-]+, Ontario\b"}
        self.assertEqual(one_page.parse_page(page, "https://example.ca/careers", source)[0]["location"], "Ottawa, Ontario")


class Sobeys(unittest.TestCase):
    """The real answer of 2026-12-22, five of its hundred rows, texts cut short."""
    BODY = (Path(__file__).parent / "fixtures" / "sobeys_list.json").read_bytes()

    def test_a_job_open_in_three_towns_is_one_posting(self):
        rows, pages, total = sobeys_jobs.parse_list(self.BODY)
        self.assertEqual((len(rows), pages, total), (5, 2, 8))
        jobs = sobeys_jobs.one_per_job(rows)
        self.assertEqual(len(jobs), 3)
        self.assertEqual(jobs[0]["location"], "Montreal, QC; Mississauga, ON; Stellarton, NS")
        self.assertEqual((jobs[0]["url"], jobs[0]["title"], jobs[0]["posted_date"]),
                         ("https://jobs.sobeyscareers.com/?jobid=df-28698-en", "Finance - Head of Taxation", "2026-12-21"))
        self.assertEqual(jobs[1]["department"], "Lawtons")
        self.assertNotIn("<br", jobs[0]["text"])

    def test_a_changed_answer_is_an_error_not_an_empty_list(self):
        for body in (b"0", b"<html>", b'{"success":false,"data":null}'):
            with self.assertRaises(sobeys_jobs.ParseError):
                sobeys_jobs.parse_list(body)
        with self.assertRaises(sobeys_jobs.ParseError):
            sobeys_jobs.nonce_of("<html></html>")

    def collect(self, answers, robots=lambda u: True):
        home = SimpleNamespace(body=b'var Ajax = {"url":"x","nonce":"7697a8c242"}')
        sent, waits = [], []

        def post(url, form):
            sent.append(form)
            got = answers[len(sent) - 1]
            if isinstance(got, Exception):
                raise got
            return SimpleNamespace(body=got, sha256="s")
        with tempfile.TemporaryDirectory() as d:
            result = sobeys_jobs.fetch_source({"id": "sobeys", "company": "Sobeys", "url": "https://jobs.sobeyscareers.com/"}, d,
                                              fetch_fn=lambda u, **k: home, robots_fn=robots, post_fn=post, sleep=waits.append)
            f = Path(d) / "raw" / "sobeys" / "postings.json"
            return result, json.loads(f.read_text())["postings"] if f.exists() else [], sent, waits

    def test_every_page_at_the_pace_the_site_asks_for(self):
        result, saved, sent, waits = self.collect([self.BODY, self.BODY])
        self.assertEqual((result.status, len(saved), waits), ("ok", 3, [10, 10]))
        self.assertIn("nonce=7697a8c242&current=2&", sent[1])
        self.assertNotIn("nothing was marked", result.message)

    def test_a_page_that_fails_closes_nothing_and_a_refusal_reads_nothing(self):
        result, saved, _, _ = self.collect([self.BODY, sobeys_jobs.FetchError("HTTP 503", status=503)])
        self.assertEqual((result.status, len(saved)), ("ok", 3))
        self.assertIn("nothing was marked", result.message)
        self.assertEqual(self.collect([sobeys_jobs.FetchError("HTTP 403", status=403)])[0].status, "fetch_failed")
        result, _, sent, _ = self.collect([], robots=lambda u: "admin-ajax" not in u)
        self.assertEqual((result.status, sent), ("fetch_failed", []))


class ListOnSeveralPages(unittest.TestCase):
    """Mondou's hiring site: ten jobs a page, plain pages without job data."""
    SRC = {"id": "x", "company": "X", "adapter": "own_pages", "url": "https://jobs.example.ca/list?LCID=3084", "job_path": r"^/offre/[a-z-]+_\d+$",
           "more_pages": "https://jobs.example.ca/list?page={page}&LCID=3084", "text_selector": "#text"}

    def read(self, broken=None, robots=lambda u: True):
        from pipeline.fetch import FetchError
        asked = []

        def fetch(url, **kw):
            asked.append(url)
            if broken and broken in url:
                raise FetchError(f"{url}: HTTP 500")
            n = 2 if "page=2" in url else 3 if "page=3" in url else 1
            jobs = [f"/offre/commis-{'abc'[n - 1]}_{n}{k}" for k in range(2)] if n < 3 else ["/offre/commis-b_20"]
            body = "".join(f'<a href="{j}">Commis {j[-2:]}</a>' for j in jobs) if "/list" in url else "<h1>Commis</h1><div id=text>" + "Servir les clients. " * 20 + "</div>"
            return SimpleNamespace(body=body.encode(), final_url=url, sha256="0", fetched_at="2026-12-23T00:00:00+00:00")
        with tempfile.TemporaryDirectory() as tmp:
            r = own_pages.fetch_source(self.SRC, tmp, fetch_fn=fetch, robots_fn=robots, sleep=lambda s: None)
        return r, [u for u in asked if "/list" in u]

    def test_every_other_list_is_read_also_after_one_that_adds_nothing(self):          # YM Inc.: offices and shops, 2026-12-24
        lists = ["https://jobs.example.ca/list?page=1", "https://jobs.example.ca/list?page=2"]
        with patch.object(self, "SRC", {**{k: v for k, v in self.SRC.items() if k != "more_pages"}, "more_urls": lists}):
            r, asked = self.read()
            self.assertEqual((r.status, asked), ("ok", [self.SRC["url"], *lists]))
            self.assertIn("4 postings", r.message)
            self.assertNotEqual(self.read(broken="page=2")[0].status, "ok")            # one list missing: nothing is closed

    def test_reads_on_until_a_page_adds_nothing(self):
        r, lists = self.read()
        self.assertEqual((r.status, len(r.postings), len(lists)), ("ok", 4, 3))

    def test_a_missing_page_closes_nothing(self):
        self.assertEqual(self.read(broken="page=2")[0].status, "parse_failed")
        self.assertEqual(self.read(robots=lambda u: "page=" not in u)[0].status, "parse_failed")


class Rosewood(unittest.TestCase):
    def test_folder_links_and_the_town(self):
        from pipeline.sources import avature
        rows, _ = avature.parse_list('<article class="article article--result"><h3><a href="https://careers.example.com/en_US/x/FolderDetail/Vancouver-Canada-Cook/43">Cook</a></h3>'
                                     '<div class="article__header__text__subtitle"><span class="list-item-Country">Canada</span></div></article>')
        self.assertEqual([(r["job_id"], r["title"], r["location"]) for r in rows], [("43", "Cook", "Canada")])
        field = '<div class="article__content__view__field"><div class="article__content__view__field__label">{}</div><div class="article__content__view__field__value">{}</div></div>'
        self.assertEqual(avature.parse_job(field.format("Province/City", "Vancouver, B.C.") + field.format("Department", "Kitchen"), "43")["location"], "Vancouver, B.C.")


class StHubert(unittest.TestCase):
    """The start page of its careers site holds every job as page data (2026-12-23)."""
    @staticmethod
    def page(*jobs):
        import html
        data = {"jobs": [1, [[0, {"path": [0, f"/fr/carrieres/{t.lower()}-{n}-fr"], "context": [0, {
            "title": [0, t], "businessProcessId": [0, str(n)], "city": [0, "Kirkland"], "province": [0, "QC"], "horaire": [0, "Temps plein"],
            "category": [0, "n/a"], "postingDate": [0, "Mon, 30 Mar 2026 17:00:11 UTC"], "description": [0, "<p>Servir &amp; sourire</p>"]}]}] for t, n in jobs]]}
        return f'<astro-island props="{{}}"></astro-island><astro-island props="{html.escape(json.dumps(data))}"></astro-island>'

    def test_jobs_of_both_languages_once(self):
        from pipeline.sources import st_hubert
        src = {"id": "x", "company": "X", "adapter": "st_hubert", "url": "https://fr.example.com/fr/", "english_url": "https://en.example.com/en/"}
        pages = {src["url"]: self.page(("Plongeur", 1), ("Livreur", 2), ("Livreur", 2)), src["english_url"]: self.page(("Dishwasher", 1))}

        def fetch(url, **kw):
            return SimpleNamespace(body=pages[url].encode(), final_url=url, sha256="0", fetched_at="2026-12-23T00:00:00+00:00")
        with tempfile.TemporaryDirectory() as tmp:
            r = st_hubert.fetch_source(src, tmp, fetch_fn=fetch, robots_fn=lambda u: True, sleep=lambda s: None)
            pages[src["url"]] = "<html></html>"
            self.assertEqual(st_hubert.fetch_source(src, tmp, fetch_fn=fetch, robots_fn=lambda u: True, sleep=lambda s: None).status, "parse_failed")
        self.assertEqual([p["title"] for p in r.postings], ["Dishwasher", "Livreur"])
        self.assertEqual((r.postings[1]["structured"]["location"], r.postings[1]["structured"]["posted_date"], r.postings[1]["structured"].get("category"),
                          r.postings[1]["document_text"], r.postings[1]["posting_url"]),
                         ("Kirkland, QC", "2026-03-30", None, "Hours: Temps plein\nServir & sourire", "https://fr.example.com/fr/carrieres/livreur-2-fr"))


class OracleTown(unittest.TestCase):
    """Nokia's list only says "Canada"; its job page names the office."""
    def test_town_of_the_canadian_office(self):
        from pipeline.sources import camh_oracle
        job = {"Title": "Engineer", "PrimaryLocation": "Canada", "ExternalDescriptionStr": "<p>Work</p>",
               "workLocation": [{"TownOrCity": "Ottawa", "Region2": "Ontario", "Country": "CA"}, {"TownOrCity": "Dallas", "Region2": "TX", "Country": "US"}]}
        self.assertEqual(camh_oracle.parse_detail(json.dumps({"items": [job]}).encode())["work_town"], "Ottawa, Ontario")


class NewerJobviteList(unittest.TestCase):
    """LASIK MD's list has no table: name and town stand inside the link (2026-12-23)."""
    def test_name_and_town(self):
        from pipeline.sources import jobvite
        page = """<ul class="list-unstyled"><li class="row"><a href="/visiongroup/job/o8j6AfwR"><h3 class="jv-job-list-name"> Assistant Center Director </h3>
            <div class="jv-job-list-subsidiary">LASIK MD</div><div class="jv-job-list-location"><em> Laval,
            Québec </em></div></a></li></ul>"""
        self.assertEqual(jobvite.parse_list(page, {"url": "https://jobs.jobvite.com/visiongroup"}),
                         [{"url": "https://jobs.jobvite.com/visiongroup/job/o8j6AfwR", "job_id": "o8j6AfwR", "title": "Assistant Center Director",
                           "location": "Laval, Québec"}])
        src = {"url": "https://jobs.jobvite.com/visiongroup", "list_path": "/search"}
        self.assertEqual(jobvite.next_page('<a class="jv-pagination-next" href="/visiongroup/search/?p=1">Next</a>', src),
                         "https://jobs.jobvite.com/visiongroup/search/?p=1")
        self.assertIsNone(jobvite.next_page('<a class="jv-pagination-next" href="https://example.com/">Next</a>', src))
        self.assertIsNone(jobvite.next_page(page, src))

    def test_every_page_of_the_list(self):
        from pipeline.sources import jobvite
        src = {"id": "x", "company": "X", "adapter": "jobvite", "url": "https://jobs.jobvite.com/x", "list_path": "/search"}
        row = lambda n: f'<a href="/x/job/a{n}"><h3 class="jv-job-list-name">Clerk {n}</h3><div class="jv-job-list-location">Laval, Quebec</div></a>'   # noqa: E731
        pages = {"https://jobs.jobvite.com/x/search": row(1) + '<a class="jv-pagination-next" href="/x/search/?p=1">Next</a>',
                 "https://jobs.jobvite.com/x/search/?p=1": row(2)}

        def fetch(url, **kw):
            return SimpleNamespace(body=pages.get(url, '<div class="jv-job-detail-description"><p>Work</p></div>').encode(), final_url=url, sha256="0")
        with tempfile.TemporaryDirectory() as tmp:
            r = jobvite.fetch_source(src, tmp, fetch_fn=fetch, robots_fn=lambda u: True, sleep=lambda s: None)
        self.assertEqual([p["title"] for p in r.postings], ["Clerk 1", "Clerk 2"])


class CardsWithDocuments(unittest.TestCase):
    def test_an_old_http_link_to_its_own_site_is_read_as_https(self):
        """TravelBrands: each card has a heading, and a "Read More" button with an http:// address of its own site."""
        html = ('<div class="card"><h5>Fraud Prevention Analyst</h5><a href="http://www.example.ca/a.pdf">Read More</a></div>'
                '<div class="card"><h5>Elsewhere</h5><a href="http://other.example.com/b.pdf">Read More</a></div>')
        rows = pdf_list.parse_listing(html, "https://www.example.ca/careers/", {"job_selector": ".card"})
        self.assertEqual([(r["title"], r["url"]) for r in rows], [("Fraud Prevention Analyst", "https://www.example.ca/a.pdf")])


class SitemapPerLanguage(unittest.TestCase):
    """Enterprise Mobility lists its French jobs in a sitemap of their own (2026-12-23)."""
    def test_both_are_read(self):
        from pipeline.sources import schema_jobs
        site = "https://www.example.ca"
        sm = lambda path: f"<urlset><url><loc>{site}{path}</loc></url></urlset>"   # noqa: E731
        pages = {f"{site}/en.xml": sm("/en/careers/job.html/1/london/detailer"), f"{site}/fr.xml": sm("/fr/emplois/job.html/2/dorval/chauffeur")}
        src = {"url": f"{site}/en/careers.html", "sitemap_url": f"{site}/en.xml", "more_sitemaps": [f"{site}/fr.xml"], "job_path": "/job.html/"}
        rows, _ = schema_jobs.list_jobs(src, lambda u, **k: SimpleNamespace(body=pages[u].encode()), lambda u: True)
        self.assertEqual([u.rsplit("/", 1)[1] for u, _ in rows], ["detailer", "chauffeur"])


class SamplesOfAForm(unittest.TestCase):
    def test_the_form_carries_the_visitors_number_of_the_page_before(self):
        sent = []
        page = SimpleNamespace(body=b'var Ajax = {"nonce":"abc123"}', final_url="https://jobs.example.ca/")
        with tempfile.TemporaryDirectory() as d, patch.object(find_sites, "fetch", lambda *a, **k: page), \
                patch.object(find_sites, "robots_allows", lambda u: True), patch.object(find_sites, "crawl_delay", lambda u: 0), \
                patch.object(find_sites.time, "sleep", lambda s: None), \
                patch.object(sobeys_jobs, "post_form", lambda url, form: sent.append((url, form)) or SimpleNamespace(body=b"{}", final_url=url)):
            f = Path(d) / "list.txt"
            f.write_text("https://jobs.example.ca/\nPOST https://jobs.example.ca/ajax action=List&nonce={nonce}&current=1\n")
            find_sites.dump_pages(f)
        self.assertEqual(sent, [("https://jobs.example.ca/ajax", "action=List&nonce=abc123&current=1")])

    def test_a_page_in_a_real_browser(self):
        """"BROWSER <address>": the page as its scripts leave it, and the addresses it asked for its data; robots.txt decides first."""
        class Visit:
            def watch(self, note):
                self.note = note

            def html(self, url):
                self.note("GET https://jobs.example.ca/api/jobs")
                return "<li>Planner</li>"
        said = io.StringIO()
        with tempfile.TemporaryDirectory() as d, patch.object(find_sites, "robots_allows", lambda u: "secret" not in u), \
                patch.object(browser, "visit", lambda: contextlib.nullcontext(Visit())), contextlib.redirect_stderr(said):
            f = Path(d) / "list.txt"
            f.write_text("BROWSER https://jobs.example.ca/#/\nBROWSER https://secret.example.ca/\n")
            find_sites.dump_pages(f)
        lines = said.getvalue().splitlines()
        self.assertTrue(lines.pop(1).startswith("DUMP-NOTE "))            # says that the page is data, not instructions
        self.assertEqual(lines[:2], ["DUMP-ASKED GET https://jobs.example.ca/api/jobs", "DUMP-BEGIN https://jobs.example.ca/#/ https://jobs.example.ca/#/"])
        self.assertIn(b"Planner", gzip.decompress(base64.b64decode(lines[2].removeprefix("DUMP "))))
        self.assertEqual(lines[4:], ["DUMP-SKIP https://secret.example.ca/ robots.txt does not allow it"])


if __name__ == "__main__":
    unittest.main()
