"""scripts/find_sites.py: only links from the employer's official site count, and hiring systems are recognised."""
import importlib.util
import unittest
from pathlib import Path

from pipeline import own_scraper

spec = importlib.util.spec_from_file_location("find_sites", Path(__file__).resolve().parent.parent / "scripts" / "find_sites.py")
fs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fs)


class FindSites(unittest.TestCase):
    def test_official_domain(self):
        self.assertTrue(fs.official("www.toronto.ca", "toronto.ca"))
        self.assertTrue(fs.official("jobs.toronto.ca", "toronto.ca"))
        self.assertFalse(fs.official("toronto.ca.evil.com", "toronto.ca"))
        self.assertFalse(fs.official("faketoronto.ca", "toronto.ca"))

    def test_a_charitys_own_jobs_come_before_its_help_for_job_seekers(self):
        """Dixon Hall, TNG and Kerry's Place: "Employment Services" is a program for others, "Careers" is the job list."""
        html = ('<a href="/employment-services/">Employment Services</a><a href="/programs/employment/">Employment</a>'
                '<a href="/need-a-job/">Need a job?</a><a href="/join-our-team/">Join our team</a><a href="/careers/">Careers</a>')
        got = fs.career_links(html, "https://hall.example/", "hall.example")
        self.assertEqual(got[:2], ["https://hall.example/careers/", "https://hall.example/join-our-team/"])
        self.assertEqual(len(got), 5)

    def test_career_links_keep_official_and_known_systems_only(self):
        html = ('<a href="/careers">Careers</a><a href="https://scam-jobs.example/apply">Jobs here</a>'
                '<a href="https://td.wd3.myworkdayjobs.com/TD_Bank_Careers">Search jobs</a><a href="/news">News</a>')
        got = fs.career_links(html, "https://www.td.com/", "td.com")
        self.assertEqual(got[0], "https://td.wd3.myworkdayjobs.com/TD_Bank_Careers")
        self.assertIn("https://www.td.com/careers", got)
        self.assertFalse(any("scam-jobs" in u for u in got))
        self.assertFalse(any("news" in u for u in got))

    def test_outside_links_are_reported_but_not_social_or_official_ones(self):
        html = ('<a href="https://apply.newsystem.example/town">Current job openings</a><a href="/jobs">Jobs</a>'
                '<a href="https://www.linkedin.com/company/town/jobs">Jobs on LinkedIn</a>'
                '<a href="https://weather.example/">Weather</a><iframe src="https://boards.example/jobs?c=9"></iframe>')
        self.assertEqual(fs.outside_links(html, "https://www.town.ca/careers", "town.ca"),
                         ["https://apply.newsystem.example/town", "https://boards.example/jobs?c=9"])

    def test_start_pages_come_first_and_must_be_official(self):
        opened = []

        class Page:
            def __init__(self, url):
                self.final_url = url
                self.body = (b'<a href="https://x.wd3.myworkdayjobs.com/en-US/Site">Search jobs</a>'
                             if url == "https://town.ca/work" else b"<p>hello</p>")

        def fake(url, **_):
            opened.append(url)
            return Page(url)

        old = fs.fetch, fs.robots_allows
        fs.fetch, fs.robots_allows = fake, lambda url: True
        try:
            r = fs.find({"name": "Town", "domain": "town.ca", "start": ["https://evil.example/jobs", "https://town.ca/work"]})
        finally:
            fs.fetch, fs.robots_allows = old
        self.assertNotIn("https://evil.example/jobs", opened)
        self.assertEqual(r["platforms"][0]["platform"], "workday")
        self.assertEqual(r["links"], ["https://x.wd3.myworkdayjobs.com/en-US/Site"])

    def test_careers_link_that_only_stands_on_the_about_page(self):
        pages = {"https://www.shelter.example/": '<a href="/services/employment">Employment</a><a href="/about">About us</a>'
                                                 '<a href="https://other.example/about">About them</a>',
                 "https://www.shelter.example/about": '<a href="/about/join-us/careers">Careers</a>',
                 "https://www.shelter.example/about/join-us/careers": '<a href="https://shelter.bamboohr.com/careers">Openings</a>'}
        opened = []

        class Page:
            def __init__(self, url):
                self.final_url, self.body = url, pages[url].encode()

        def fake(url, **_):
            opened.append(url)
            if url not in pages:
                raise fs.FetchError(f"{url}: HTTP 404")
            return Page(url)

        old = fs.fetch, fs.robots_allows
        fs.fetch, fs.robots_allows = fake, lambda url: True
        try:
            r = fs.find({"name": "Shelter", "domain": "shelter.example"})
        finally:
            fs.fetch, fs.robots_allows = old
        self.assertEqual(r["platforms"][0]["platform"], "bamboohr")
        self.assertEqual(r["found_on"], "https://www.shelter.example/about/join-us/careers")
        self.assertNotIn("https://other.example/about", opened)
        self.assertLessEqual(len(opened), fs.MAX_REQUESTS)

    def test_name_of_workdays_canada_filter(self):
        import json
        from types import SimpleNamespace
        from unittest import mock
        from pipeline.sources import workday
        body = json.dumps({"total": 9, "jobPostings": [], "facets": [
            {"facetParameter": "timeType", "values": [{"descriptor": "Full time", "id": "1", "count": 9}]},
            {"facetParameter": "locationMainGroup", "values": [{"facetParameter": "locationHierarchy1", "values": [
                {"descriptor": "Canada", "id": "abc", "count": 4}, {"descriptor": "France", "id": "f", "count": 5}]}]}]})
        with mock.patch.object(workday, "post_json", return_value=SimpleNamespace(body=body.encode())):
            got = fs.canada_filters({"host": "x.wd3.myworkdayjobs.com", "tenant": "x", "site": "S"})
        self.assertEqual(got, [("locationHierarchy1", "abc", 4)])

    def test_one_odd_page_does_not_stop_the_others(self):
        import contextlib
        import io
        from unittest import mock
        opened = []

        class Page:
            def __init__(self, url):
                self.final_url = url
                self.body = b'<a href="/jobs/open jobs.html">Jobs</a>' if url.endswith(".ca/") else b""

        def fetch(url, **k):
            opened.append(url)
            if "odd" in url:
                raise ValueError("something nobody expected")
            return Page(url)
        with mock.patch.object(fs, "fetch", fetch), mock.patch.object(fs, "robots_allows", return_value=True), \
                contextlib.redirect_stderr(io.StringIO()) as log:
            got = [fs.find_one({"name": n, "kind": "city", "province": "AB", "domain": f"{n}.ca"}) for n in ("odd", "town")]
        self.assertEqual([r["status"] for r in got], ["crashed", "careers_page_only"])
        self.assertIn("https://www.town.ca/jobs/open%20jobs.html", opened)
        self.assertEqual(log.getvalue().count("FOUND {"), 2)

    WHO = {"name": "Hospice Exemple", "names": ["Hospice Exemple", "Hospice Exemple Niagara"], "kind": "nonprofit", "province": "ON",
           "city": "St. Catharines", "postal": "L2N1L5"}

    def test_a_page_proves_whose_it_is(self):
        """A charity without a website in the government's list: the page has to show its name and its registered place."""
        who = self.WHO
        self.assertEqual(fs.shows_who("<title>Hospice Exemple</title><footer>403 Ontario St., L2N&nbsp;1L5</footer>", who), "postal")
        self.assertEqual(fs.shows_who("<h1>HOSPICE EXEMPLE NIAGARA</h1><p>in St. Catharines</p>", who), "town")
        self.assertEqual(fs.shows_who("<h1>Hospice Exemple</h1><p>in St. Catharines</p>", who), "name")      # two words are too common
        self.assertEqual(fs.shows_who("<h1>Hospice Exemple Niagara</h1>", who), "name")
        self.assertEqual(fs.shows_who('<meta name="description" content="Hospice Exemple Niagara, St. Catharines">', who), "town")
        self.assertEqual(fs.shows_who("<p>L2N 1L5</p><script>'Hospice Exemple'</script>", who), "address")   # not enough either
        self.assertEqual(fs.shows_who("<title>hospiceexemple.ca is for sale</title>L2N 1L6", who), "")
        self.assertEqual(fs.plain_words("L'Atelier La Flèche & Fils"), "l atelier la fleche and fils")

    def test_a_website_found_by_name_needs_proof(self):
        import contextlib
        import io
        from types import SimpleNamespace
        from unittest import mock
        pages = {"https://parked.ca/": ("https://parked.ca/", "<title>Hospice Exemple</title> Buy this domain"),
                 "https://social.ca/": ("https://www.facebook.com/x", "Hospice Exemple L2N 1L5"),
                 "https://hospice.org/": ("https://www.hospice-exemple.org/", 'Hospice Exemple <a href="/contact/">Contact us</a>'),
                 "https://www.hospice-exemple.org/contact/": ("", "403 Ontario St, L2N 1L5"),
                 "https://www.hospice-exemple.org/": ("https://www.hospice-exemple.org/", '<a href="/careers">Careers</a>'),
                 "https://www.hospice-exemple.org/careers": ("https://www.hospice-exemple.org/careers", "Cook")}

        def fetch(url, **k):
            if url not in pages:
                raise fs.FetchError("404")
            return SimpleNamespace(final_url=pages[url][0], body=pages[url][1].encode())

        def lookup(host, *a, **k):
            if host == "nothing.ca":
                raise OSError("no such name")
        with mock.patch.object(fs, "fetch", fetch), mock.patch.object(fs, "robots_allows", return_value=True), \
                mock.patch.object(fs.socket, "getaddrinfo", lookup), contextlib.redirect_stderr(io.StringIO()) as log:
            got = fs.find_by_name(self.WHO | {"try": ["nothing.ca", "parked.ca", "social.ca", "hospice.org"]})
            self.assertIsNone(fs.find_by_name(self.WHO | {"try": ["nothing.ca", "parked.ca", "social.ca"]}))
        self.assertEqual((got["domain"], got["proof"], got["careers_url"]),
                         ("hospice-exemple.org", "postal", "https://www.hospice-exemple.org/careers"))
        self.assertIn('"proof": "postal"', log.getvalue())
        self.assertIn('NOSITE "Hospice Exemple" ["parked.ca (name): Hospice Exemple"]', log.getvalue())      # for a person to look at

    def test_dump_follows_only_matching_links_on_the_same_site(self):
        html = ('<a href="/view?rid=1&amp;x=2">A</a><a href="/about">B</a><a href="https://other.example/view?rid=9">C</a>'
                '<a href="/view?rid=2">D</a><a href="/view?rid=3">E</a>')
        self.assertEqual(fs.follow_links(html, "https://jobs.example/list", "rid="),
                         ["https://jobs.example/view?rid=1&x=2", "https://jobs.example/view?rid=2"])

    def test_other_lists_are_read_too_and_a_domain_counts_once(self):
        import json
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            for name, rows in (("candidates", [("City", "city.ca")]), ("candidates_private", [("Shop", "shop.ca"), ("City 2", "City.ca")]),
                               ("other", [("No", "no.ca")])):
                (Path(tmp) / f"{name}.json").write_text(json.dumps({"candidates": [{"name": n, "domain": d} for n, d in rows]}))
            self.assertEqual([c["name"] for c in fs.load_candidates(Path(tmp) / "candidates.json")], ["City", "Shop"])

    def test_every_candidate_starts_on_its_own_website(self):
        for c in fs.load_candidates(Path(__file__).resolve().parent.parent / "discover" / "candidates.json"):
            self.assertTrue(c["name"] and c["kind"] and c["province"], c)
            self.assertRegex(c["domain"], r"^[a-z0-9.-]+\.[a-z]+$")

    def test_detect(self):
        names = lambda html, url="https://x.ca/": [p["platform"] for p in fs.detect(html, url)]
        self.assertEqual(names("", "https://ucalgary.wd3.myworkdayjobs.com/careers"), ["workday"])
        self.assertIn("taleo", names('<a href="https://tbs.taleo.net/careersection/2/jobsearch.ftl">x</a>'))
        self.assertIn("schema_jobposting", names('{"@type": "JobPosting"}'))
        self.assertEqual(names('<script src="https://tbcdn.talentbrew.com/x.js"></script>'), ["talentbrew"])
        self.assertEqual(names("<p>hello</p>"), [])

    def test_careers_pages_named_in_the_sites_own_list_of_pages(self):
        pages = lambda *urls: "<urlset>" + "".join(f"<url><loc>{u}</loc></url>" for u in urls) + "</urlset>"
        self.assertEqual(fs.listed_pages(pages("https://x.ca/about/join-our-team/", "https://www.x.ca/careers", "https://x.ca/news/new-careers",
                                               "https://x.ca/programs/employment-services", "https://other.ca/careers", "https://x.ca/careers/cook/apply"), "x.ca"),
                         (["https://www.x.ca/careers", "https://x.ca/about/join-our-team/"], []))
        index = pages("https://x.ca/post-sitemap.xml", "https://x.ca/page-sitemap.xml", "https://x.ca/product-sitemap.xml").replace("urlset", "sitemapindex")
        self.assertEqual(fs.listed_pages(index, "x.ca"), ([], ["https://x.ca/page-sitemap.xml"]))
        self.assertEqual(fs.listed_pages("<html>not found</html>", "x.ca"), ([], []))
        shown = {"https://www.x.ca/": "<a href='/donate'>Donate</a><a href='/employment-services'>Employment Services</a>",
                 "https://www.x.ca/sitemap.xml": index, "https://x.ca/page-sitemap.xml": pages("https://x.ca/about/join-our-team/"),
                 "https://x.ca/about/join-our-team/": "<script src='https://x.bamboohr.com/js/embed.js'></script>"}

        def fake(url, **_):
            if url not in shown:
                raise fs.FetchError(f"{url}: HTTP 404")
            return type("Page", (), {"final_url": url, "body": shown[url].encode()})
        old = fs.fetch, fs.robots_allows
        fs.fetch, fs.robots_allows = fake, lambda url: True
        try:
            found = fs.find({"name": "X", "domain": "x.ca"})
        finally:
            fs.fetch, fs.robots_allows = old
        self.assertEqual((found["status"], found["careers_url"], found["platforms"][0]["platform"]), ("found", "https://x.ca/about/join-our-team/", "bamboohr"))

    def test_more_addresses_to_guess(self):
        self.assertEqual(fs.guesses("www.x.ca", "x.ca", "Laval, QC")[:5],
                         ["https://www.x.ca/carrieres", "https://www.x.ca/emplois", "https://www.x.ca/carriere", "https://carrieres.x.ca/", "https://emplois.x.ca/"])
        self.assertEqual(fs.guesses("www.x.ca", "x.ca", "ON")[0], "https://www.x.ca/employment")
        self.assertEqual(sorted(fs.guesses("x.ca", "x.ca", "QC")), sorted(fs.guesses("x.ca", "x.ca")))
        self.assertTrue(all(fs.official(fs.urlsplit(u).hostname, "x.ca") for u in fs.guesses("www.x.ca", "x.ca")))

    def test_a_site_that_answers_every_address_has_no_careers_page_there(self):
        for html, work in (("<title>X | Page not found</title><h1>Careers</h1>", False), ("<title>X</title><h1>Welcome</h1>", False), ("<title>X</title><h1>Travailler chez X</h1>", True),
                           ("<title>X</title><h2>Career opportunities</h2>", True), ("<script src='https://x.bamboohr.com/js/embed.js'></script>", True)):
            self.assertEqual(fs.about_work(html, "https://x.ca/carrieres"), work, html)

    def test_browser_first_and_slow_hold_for_this_look_only(self):
        import threading

        class Memory:
            wrote = []

            def needs_browser(self, url):
                return "hard" in url

            def browser_worked(self, url):
                self.wrote.append(url)

            def other(self):
                return "as before"

        class Pace:
            slept = []

            def sleep(self, seconds):
                self.slept.append(seconds)

            def wait(self, url):
                self.slept.append("its own pause")
        memory, pace = own_scraper._BrowserFirst(Memory()), own_scraper._Unhurried(Pace())
        with own_scraper.by("browser"):
            elsewhere = []
            t = threading.Thread(target=lambda: elsewhere.append(memory.needs_browser("https://x.ca")))
            t.start()
            t.join()
            self.assertEqual((memory.needs_browser("https://x.ca"), elsewhere), (True, [False]))       # the other workers go on as usual
            memory.browser_worked("https://x.ca")
        memory.browser_worked("https://hard.ca")
        self.assertEqual((memory.needs_browser("https://x.ca"), memory.needs_browser("https://hard.ca"), Memory.wrote, memory.other()), (False, True, ["https://hard.ca"], "as before"))
        with own_scraper.by("slow"):
            pace.wait("https://x.ca")
        pace.wait("https://x.ca")
        self.assertEqual(Pace.slept, [own_scraper.LONGER, "its own pause", "its own pause"])                    # never less than its own

    def test_job_lists_built_into_the_page(self):
        """Hospice Niagara (ADP) and Kitchener-Waterloo Multicultural Centre (Collage): no link leads to the list."""
        page = ("<script src='https://workforcenow.adp.com/mascsr/default/mdf/recwebcomponents/recruitment/main-config/recruitment.js'></script>"
                "<recruitment-current-openings cid='50fd4c2d-25ec' ccid='19000101_000003' host='DP'></recruitment-current-openings>")
        got = fs.detect(page, "https://hospice.example/careers")
        self.assertEqual([f["platform"] for f in got], ["adp"])
        self.assertIn("cid='50fd4c2d-25ec' ccid='19000101_000003'", got[0]["evidence"])
        self.assertEqual(fs.detect("<script>collageEmbed('kwmc', 'en')</script>", "https://c.example/")[0]["evidence"], "collageEmbed('kwmc")

    def test_a_list_that_a_script_puts_into_the_page(self):
        seen = lambda html: [(p["platform"], p["evidence"]) for p in fs.detect(html, "https://x.ca/careers/")]
        self.assertEqual(seen('<div id="BambooHR" data-domain="x.bamboohr.com"></div><script src="https://x.bamboohr.com/js/embed.js"></script>'),
                         [("bamboohr", "x.bamboohr.com")])
        self.assertEqual(seen('<script src="//app.jazz.co/widgets/basic/create/xcentre"></script>'),
                         [("jazzhr", "app.jazz.co/widgets/basic/create/xcentre")])
        self.assertEqual(seen("<script src='https://x-foundation.breezy.hr/embed/js?inline=true'></script>")[0][0], "breezy")
        self.assertEqual(seen(r'{"collageUrl":"https:\/\/api.collage.co\/v1\/positions\/xrail"}'), [("collage", "api.collage.co/v1/positions/xrail")])
        self.assertEqual(seen('<a href="https://x.easyapply.co/">Jobs</a>')[0][0], "easyapply")
        self.assertEqual(seen('<a href="https://ats.rippling.com/x/jobs">Jobs</a>')[0][0], "rippling")
        self.assertEqual(seen('<a href="https://x.talentnest.com/en">Jobs</a>')[0][0], "talentnest")
        self.assertEqual(seen('<a href="https://careers.risepeople.com/x/en">Jobs</a>')[0][0], "no_reader")
        self.assertEqual(seen('<link href="https://api.digitalrecruiters.com/careers/v1/careers-sites/jobs.x.com/css">')[0][0], "digital_recruiters")
        self.assertEqual(seen('<a href="https://x.bamboohr.com/careers">Jobs</a>'), [("bamboohr", "https://x.bamboohr.com/careers")])
        for page in ('<a href="https://www.bamboohr.com/">Our HR system</a>', '<style>.BambooHR-ATS-board a{}</style>', '<img src="https://assets-cdn.breezy.hr/x.png">'):
            self.assertEqual(seen(page), [], page)


class Towns(unittest.TestCase):
    def test_jobs_abroad_are_counted(self):
        jobs = [{"canonical_url": f"https://example.com/{i}", "posting_url": f"https://example.com/{i}", "title": "Cook", "company": "Example",
                 "listing_url": "https://example.com", "first_seen": "2026-12-23", "last_seen": "2026-12-23",
                 "structured": {"location": place}} for i, place in enumerate(["Houston, TX", "Toronto, ON", "Toronto, ON", None])]
        source = {"id": "example", "company": "Example", "url": "https://example.com"}
        told = fs.towns({"postings": jobs, "retrieved_at": "2026-12-23T00:00:00+00:00"}, source)
        self.assertTrue(told.startswith("1 of 4 clearly abroad; the others: [('Toronto, ON', 2)"), told)


class OnePerson(unittest.TestCase):
    def test_postings_about_one_person_are_pointed_out(self):
        for text in ("Our client is a 24-year-old man who loves swimming.", "help a young lady maneuver herself with a walker",
                     "He enjoys music and uses a wheelchair.", "The individual lives in the south of the city."):
            self.assertTrue(fs.about_one_person(text), text)
        self.assertTrue(fs.about_one_person("Location Description: Extensive health care needs and personal care. Feeding tubes."))
        for text in ("Applicants must be at least 16 years old.", "He/she is responsible for the site.",
                     "Support individuals with disabilities in their homes.", ""):
            self.assertEqual(fs.about_one_person(text), [], text)


class Texts(unittest.TestCase):
    def test_a_text_is_packed_like_a_page(self):
        """texts:<id> puts a posting's whole text in the run log in the same form as a page read with dump:<list>."""
        import base64
        import contextlib
        import gzip
        import io
        out, text = io.StringIO(), "Support Worker\n\n" + "".join(chr(200 + n % 90) for n in range(9000))
        with contextlib.redirect_stderr(out):
            fs.print_packed("text:here/1", "https://here.ca/jobs/1", text.encode())
        note, *lines = out.getvalue().splitlines()
        self.assertTrue(note.startswith("DUMP-NOTE "), note)              # says that the text is data, not instructions
        self.assertEqual((lines[0], lines[-1]), ("DUMP-BEGIN text:here/1 https://here.ca/jobs/1", "DUMP-END"))
        self.assertEqual(gzip.decompress(base64.b64decode("".join(x[5:] for x in lines[1:-1]))).decode(), text)


if __name__ == "__main__":
    unittest.main()
