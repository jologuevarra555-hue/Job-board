"""Private employers that hire in many countries, read from their own sites: H&M (hm_jobs), GM (paged_jobs), Siemens (avature).
The snippets are shortened copies of the real pages of 2026-12-22."""
import json
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs

from pipeline.fetch import FetchError, Fetched
from pipeline.sources import avature, classet_jobs, hm_jobs, paged_jobs, sitemap_pages, smartrecruiters, taleo_business


def page(url, body):
    return Fetched(url, url, 200, "text/html", body if isinstance(body, bytes) else body.encode(), "sha", "2026-12-22T14:00:00+00:00")


def run(reader, source, **kw):
    """(result, saved postings, jobs found abroad)"""
    with tempfile.TemporaryDirectory() as tmp:
        r = reader.fetch_source(source, tmp, robots_fn=kw.pop("robots_fn", lambda u: True), sleep=lambda s: None, **kw)
        folder = Path(tmp) / "raw" / source["id"]
        read = lambda name: json.loads((folder / name).read_text()) if (folder / name).exists() else None      # noqa: E731
        return r, (read("postings.json") or {}).get("postings"), read("elsewhere.json")


class HM(unittest.TestCase):
    SOURCE = {"id": "hm", "company": "H&M", "url": "https://career.hm.com/ca-en/",
              "search_url": "https://career.hm.com/ca-en/wp-json/hm/v1/sr/jobs/search"}

    @staticmethod
    def job(n, code="ca", city="Laval", region="QC"):
        return {"ref_number": f"REF{n}", "sr_id": f"id-{n}", "title": f"Sales Advisor {n}", "city": city, "region_code": region, "country_code": code,
                "created_on": "2026-12-05 01:28:13", "job_description_title": "Job Description", "job_description_text": "<p>Help customers.</p>",
                "qualifications_title": "Qualifications", "qualifications_text": "<p>Friendly.</p>", "type_of_employment_label": "Part-time",
                "permalink": f"https://career.hm.com/ca-en/job/id-{n}/", "apply_on_web_url": f"https://jobs.smartrecruiters.com/HMGroup/{n}"}

    def site(self, jobs, size=9):
        self.asked = []

        def post(url, form):
            q = parse_qs(form)
            self.asked.append((q["page"], q["locations[]"]))
            start = (int(q["page"][0]) - 1) * size
            return page(url, json.dumps({"total": len(jobs), "page": q["page"][0], "jobs": jobs[start:start + size]}))
        return post

    def test_every_page_of_the_canadian_list(self):
        r, saved, _ = run(hm_jobs, self.SOURCE, post_fn=self.site([self.job(n) for n in range(20)]))
        self.assertEqual((r.status, len(saved)), ("ok", 20))
        self.assertEqual(self.asked, [([str(p)], ["cou:ca"]) for p in (1, 2, 3)])
        self.assertEqual(saved[0]["document_text"], "Job Description\nHelp customers.\nQualifications\nFriendly.")
        self.assertEqual({k: saved[0]["structured"][k] for k in ("location", "employment_status", "posted_date")},
                         {"location": "Laval, QC", "employment_status": "Part-time", "posted_date": "2026-12-05"})

    def test_a_filter_that_does_nothing_and_other_changes(self):
        r, saved, _ = run(hm_jobs, self.SOURCE, post_fn=self.site([self.job(n, "jp") for n in range(20)]))
        self.assertEqual((r.status, saved), ("parse_failed", None))
        self.assertIn("did not apply its Location filter", r.message)
        mixed = [self.job(1), self.job(2, "se", "Stockholm", "")]
        self.assertEqual(len(run(hm_jobs, self.SOURCE, post_fn=self.site(mixed))[1]), 1)
        self.assertEqual(run(hm_jobs, self.SOURCE, post_fn=lambda u, f: page(u, "<html></html>"))[0].status, "parse_failed")
        self.assertEqual(run(hm_jobs, self.SOURCE, post_fn=self.site([]), robots_fn=lambda u: False)[0].status, "blocked_by_robots")


class WestFraser(unittest.TestCase):
    SITE = "https://www.westfraser.com"
    SOURCE = {"id": "westfraser", "company": "West Fraser", "url": SITE + "/careers", "sitemap_url": SITE + "/sitemap.xml",
              "job_path": "^/jobs/([a-z0-9-]+)$", "text_selector": ".node--type-job-posting .copy-max",
              "place_selector": ".node--type-job-posting .address", "facts_selector": ".node--type-job-posting"}
    PLACES = {"millwright": ("Chetwynd", "BC", "Canada"), "operator": ("Blackshear", "GA", "United States"), "clerk": ("Quesnel", "BC", "")}

    def fetch(self, url, **k):
        self.asked.append(url)
        if url.endswith("/sitemap.xml"):
            paths = ["/careers", "/news/jobs/x", *(f"/jobs/{n}" for n in self.PLACES)]
            return page(url, '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + "".join(
                f"<url><loc>{self.SITE}{p}</loc><lastmod>2026-12-15T10:00Z</lastmod></url>" for p in paths) + "</urlset>")
        name = url.rsplit("/", 1)[1]
        town, region, country = self.PLACES[name]
        return page(url, f'<article class="node--type-job-posting"><div>Posted Dec 5,  2026</div><div>Full-Time</div><div><span>Requisition number:'
                         f'</span> CERTI018352</div><p class="address"><span class="address-line1">The Mill</span> <span class="locality">{town}</span>, '
                         f'<span class="administrative-area">{region}</span> <span class="country">{country}</span></p><h1>{name.title()}</h1>'
                         f'<div class="copy-max"><p>{"Repair the saws. " * 12}</p></div><div>Apply Now</div></article>')

    def test_canadian_jobs_only(self):
        self.asked = []
        r, saved, elsewhere = run(sitemap_pages, self.SOURCE, fetch_fn=self.fetch)
        self.assertEqual((r.status, len(self.asked)), ("ok", 4), r.message)
        self.assertEqual([(p["title"], p["structured"]["location"], p["structured"]["posted_date"], p["structured"]["employment_status"])
                          for p in saved], [("Millwright", "Chetwynd, BC", "2026-12-05", "Full-Time")])
        self.assertNotIn("Apply Now", saved[0]["document_text"])
        self.assertEqual([v["countries"] for v in elsewhere.values()], [["United States"]])
        self.assertIn("does not say in which country", r.message)               # Quesnel without a country: reported, not shown

    def test_refusals_and_changes(self):
        empty = lambda u, **k: page(u, "<urlset></urlset>")
        self.assertEqual(run(sitemap_pages, self.SOURCE, fetch_fn=empty)[0].status, "no_postings_found")
        self.assertEqual(run(sitemap_pages, self.SOURCE, fetch_fn=lambda u, **k: page(u, "<html><p>"))[0].status, "parse_failed")
        self.assertEqual(run(sitemap_pages, self.SOURCE, fetch_fn=empty, robots_fn=lambda u: False)[0].status, "blocked_by_robots")


class GM(unittest.TestCase):
    SOURCE = {"id": "gm", "company": "General Motors Canada", "url": "https://search-careers.gm.com/en/jobs/",
              "list_url": "https://search-careers.gm.com/en/jobs/?page={page}&country=Canada", "row_selector": ".card-job",
              "place_selector": ".job-meta li:nth-of-type(2)", "job_id_pattern": "/jobs/([^/]+)/"}
    PLACES = {1: ("Oshawa, Ontario", [("Oshawa", "Ontario", "Canada")]), 2: ("Toledo, Ohio", [("Toledo", "Ohio", "United States of America")]),
              3: ("Arlington, Texas plus 1 location", [("Arlington", "Texas", "United States of America"), ("Markham", "Ontario", "Canada")]),
              4: ("Gravataí, Rio Grande do Sul", [("Gravataí", "Rio Grande do Sul", "Brazil")])}

    def fetch(self, url, **k):
        self.asked.append(url)
        if "?page=" in url:
            n = int(url.split("page=")[1].split("&")[0])
            here = {1: (1, 2), 2: (3, 4)}.get(n, (3, 4))                 # past the end the site shows its last page again
            return page(url, "".join(
                f'<div class="card card-job"><button>Save</button><ul class="job-meta"><li>Engineering</li><li>{self.PLACES[i][0]}</li></ul>'
                f'<h2><a href="/en/jobs/jr-{i}/engineer/">Engineer {i}</a></h2></div>' for i in here))
        i = int(url.split("/jr-")[1].split("/")[0])
        places = [{"@type": "Place", "address": [{"addressLocality": t, "addressRegion": p, "addressCountry": c}]} for t, p, c in self.PLACES[i][1]]
        return page(url, '<script type="application/ld+json">' + json.dumps({
            "@type": "JobPosting", "title": f"Engineer {i}", "datePosted": "2026-12-21", "description": "<p>Build cars.</p>" * 20,
            "jobLocation": places}) + "</script>")

    def test_only_canadian_places(self):
        self.asked = []
        r, saved, elsewhere = run(paged_jobs, self.SOURCE, fetch_fn=self.fetch)
        self.assertEqual(r.status, "ok", r.message)
        self.assertEqual({p["source_job_id"]: p["structured"]["location"] for p in saved}, {"jr-1": "Oshawa, Ontario", "jr-3": "Markham, Ontario"})
        self.assertFalse(any("/jr-2/" in u for u in self.asked))               # Toledo, Ohio is not opened at all
        self.assertEqual([v["countries"] for v in elsewhere.values()], [["Brazil"]])
        self.assertEqual(sum("?page=" in u for u in self.asked), 3)

    def test_a_page_whose_place_names_canada_but_no_country(self):              # Dropbox
        def job(town):
            return '<script type="application/ld+json">' + json.dumps({
                "@type": "JobPosting", "title": "Engineer", "description": "<p>Build things.</p>" * 20,
                "jobLocation": {"@type": "Place", "address": {"@type": "PostalAddress", "addressLocality": town}}}) + "</script>"
        self.assertEqual(paged_jobs.parse_job(job("Remote - Canada: Select locations"), self.SOURCE)["location"], "Remote - Canada: Select locations")
        with self.assertRaises(paged_jobs.ParseError):
            paged_jobs.parse_job(job("London"), self.SOURCE)
        with self.assertRaises(paged_jobs.listed_jobs.Elsewhere) as away:       # said to be abroad: not opened again
            paged_jobs.parse_job(job("Remote - US: All locations"), self.SOURCE)
        self.assertNotIsInstance(away.exception, paged_jobs.ParseError)

    def test_a_site_that_counts_its_pages_from_zero(self):                      # Ferrero
        self.asked = []
        run(paged_jobs, {**self.SOURCE, "first_list_page": 0}, fetch_fn=self.fetch)
        self.assertEqual([u.split("page=")[1].split("&")[0] for u in self.asked if "?page=" in u][0], "0")

    def test_refusals_and_changes(self):
        def no(url, **k):
            raise FetchError(f"{url}: HTTP 403")
        self.assertEqual(run(paged_jobs, self.SOURCE, fetch_fn=no)[0].status, "fetch_failed")
        self.assertEqual(run(paged_jobs, self.SOURCE, fetch_fn=lambda u, **k: page(u, "<html></html>"))[0].status, "parse_failed")


class Siemens(unittest.TestCase):
    SOURCE = {"id": "siemens", "company": "Siemens Canada", "url": "https://jobs.siemens.com/en_US/externaljobs/SearchJobs/Canada",
              "per_page": 6, "page_names": ["folderRecordsPerPage", "folderOffset"], "places_on_page": True}
    JOBS = {1: ("Multiple Locations", "Any Siemens location in", ["Canada"]), 2: ("Toronto , Ontario , Canada", "Location(s)", ["Toronto - Ontario - Canada"]),
            3: ("Multiple Locations", "Location(s)", ["Oakville - Ontario - Canada", "Austin - Texas - United States of America"]),
            4: ("Multiple Locations", "Location(s)", ["Munich - Bavaria - Germany"])}

    def fetch(self, url, **k):
        self.asked.append(url)
        if "SearchJobs" in url:
            rows = "".join(f'<article class="article article--result"><h3><a class="link" href="https://jobs.siemens.com/en_US/externaljobs/JobDetail/{i}">'
                           f'Job {i}</a></h3><div class="article__header__text__subtitle"><span class="list-item-location">{j[0]}</span></div></article>'
                           for i, j in self.JOBS.items())
            return page(url, f"<div>4 results</div>{rows}")
        i = int(url.rsplit("/", 1)[1])
        _, label, places = self.JOBS[i]
        return page(url, f"""<div class="article__content__view__field"><div class="article__content__view__field__label">Job ID</div>
            <div class="article__content__view__field__value">{i}</div></div><div class="article__content__view__field tf_locations">
            <div class="article__content__view__field__label">{label}</div><div class="article__content__view__field__value">
            <ul class="list list--bullet list--locations">{''.join(f'<li class="list__item"> {p} </li>' for p in places)}</ul></div></div>
            <div class="article__content__view__field"><div class="article__content__view__field__value"><p>Change the future with us.</p></div></div>""")

    def test_the_job_page_says_where(self):
        self.asked = []
        r, saved, elsewhere = run(avature, self.SOURCE, fetch_fn=self.fetch)
        self.assertEqual(r.status, "ok", r.message)
        self.assertEqual(self.asked[0], self.SOURCE["url"] + "/?folderRecordsPerPage=6&folderOffset=0")
        self.assertEqual({p["source_job_id"]: p["structured"]["location"] for p in saved}, {"1": "Canada", "2": "Toronto, Ontario", "3": "Oakville, Ontario"})
        self.assertEqual([v["countries"] for v in elsewhere.values()], [["Germany"]])


class Omterra(unittest.TestCase):
    """Siemens Energy's new site (2026-12-23): country, province and town in three fields, the town with a number behind it."""
    def test_places(self):
        def html(*said):
            return "".join('<div class="article__content__view__field posting-location"><div class="article__content__view__field__value">'
                           f'{v}</div></div>' for v in said)
        self.assertEqual(avature.places_on_page(html("Canada", "Quebec", "Montreal2")), ["Montreal - Quebec - Canada"])
        self.assertEqual(avature.places_on_page(html("Germany", "Bavaria", "Erlangen", "Canada", "Ontario", "Hamilton 14")),
                         ["Hamilton - Ontario - Canada"])
        self.assertEqual(avature.places_on_page(html("Canada")), ["Canada"])
        self.assertEqual(avature.places_on_page(html("Germany", "Bavaria", "Erlangen")), ["Germany"])
        self.assertEqual(avature.places_on_page("<p>Canada</p>"), [])


class Paladin(unittest.TestCase):
    SOURCE = {"id": "paladin", "company": "Paladin Security", "url": "https://call.classet.ai/org/paladin-security-group"}
    BADGE = '<span data-slot="badge"><svg class="lucide lucide-{}"></svg>{}</span>'

    def job(self, posted="Monday, 12/7/2026", closes="External closing date: 12/30/2026"):
        badges = "".join(self.BADGE.format(*b) for b in (("briefcase", "Full-time"), ("map-pin", "Nanticoke, Ontario"), ("banknote", "CA$20.40/hr")))
        return (f'<main><div><h1>Security Guard - Imperial Oil</h1><a href="?start=1">Apply Now</a><div>{badges}</div><p>Posted {posted}</p></div>'
                f'<div><h2>Position Overview</h2><p>{"Patrol the site. " * 20}</p><p>Internal closing date: 12/11/2026</p><p>{closes}</p></div></main>')

    def test_list_and_job(self):
        row = "".join(self.BADGE.format(*b) for b in (("briefcase", "part_time"), ("map-pin", "Leamington, Ontario"), ("banknote", "$20.42/hr")))
        listing = "".join(f'<a href="/job/guard-{i}"><h3>Guard {i}</h3><div>{row}</div><div>2 weeks ago</div></a>' for i in (1, 2)) + '<a href="/privacy">Privacy</a>'
        r, saved, _ = run(classet_jobs, self.SOURCE, fetch_fn=lambda u, **k: page(u, listing if "/org/" in u else self.job()))
        self.assertEqual((r.status, len(saved)), ("ok", 2), r.message)
        self.assertEqual({k: saved[0]["structured"][k] for k in ("title", "location", "employment_status", "salary_text", "posted_date", "closing_date")},
                         {"title": "Security Guard - Imperial Oil", "location": "Nanticoke, Ontario", "employment_status": "Full-time",
                          "salary_text": "CA$20.40/hr", "posted_date": "2026-12-07", "closing_date": "2026-12-30"})
        self.assertNotIn("Apply Now", saved[0]["document_text"])
        self.assertEqual(classet_jobs.parse_list(listing, self.SOURCE)[0]["employment_status"], "Part-time")

    def test_dates_that_cannot_be_trusted_are_left_out(self):
        swapped = classet_jobs.parse_job(self.job(posted="Sunday, 12/7/2026"))         # 12 July 2026 was a Sunday: day first
        self.assertEqual((swapped["posted_date"], swapped["closing_date"]), (None, None))
        self.assertIsNone(classet_jobs.parse_job(self.job(closes=""))["closing_date"])      # never the internal one
        self.assertEqual(run(classet_jobs, self.SOURCE, fetch_fn=lambda u, **k: page(u, "<main></main>"))[0].status, "parse_failed")


class GrantThornton(unittest.TestCase):
    def test_a_taleo_page_without_job_data(self):
        html = ('<div class="well oracletaleocwsv2-job-description"><strong>Accountant, Assurance</strong><div class="row">'
                '<div><span>Office Location</span><strong>London, ON</strong></div><div><span>Alternate Location</span><strong> </strong></div>'
                f'<div><span>Req #</span><strong>12361</strong></div></div></div><div name="cwsJobDescription"><p>{"Join our team. " * 20}</p></div>')
        job = taleo_business.parse_job(html)
        self.assertEqual((job["title"], job["location"]), ("Accountant, Assurance", "London, ON"))
        self.assertIn("Join our team.", job["text"])
        with self.assertRaises(taleo_business.ParseError):
            taleo_business.parse_job(html.replace("Join our team. ", ""))


class Aecom(unittest.TestCase):
    def test_a_province_without_the_country_is_canada(self):
        groups = ("Calgary, AB", "Aurora, Canada", "Afton, TX", "Remote")
        self.assertEqual([smartrecruiters.country(g) for g in groups], ["Canada", "Canada", "TX", None])


if __name__ == "__main__":
    unittest.main()
