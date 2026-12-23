"""Readers for private employers with a careers site of their own: Amazon and Apple. The fixtures are shortened copies of
the real pages of 2026-12-22."""
import json
import tempfile
import unittest
from pathlib import Path

from pipeline.normalize import once_each
from pipeline.fetch import FetchError, Fetched
from pipeline.sources import amazon_jobs, apple_jobs, camh_oracle, job_board_api, listed_jobs, own_pages, pinpoint
from pipeline.sources.listed_jobs import ParseError

FIX = Path(__file__).parent / "fixtures"
AMAZON = (FIX / "amazon_jobs.json").read_bytes()
LIST = (FIX / "apple_jobs_list.html").read_bytes()
JOB = (FIX / "apple_jobs_job.html").read_bytes()


def run(module, source, answer, robots=lambda u: True, before=0):
    """Runs a reader against answer(url) -> bytes; returns (result, saved file, addresses opened)."""
    opened = []

    def fetch(url, **k):
        opened.append(url)
        body = answer(url)
        return Fetched(url, url, 200, "text/html", body, "sha", "2026-12-22T05:30:00+00:00")
    with tempfile.TemporaryDirectory() as tmp:
        r = module.fetch_source(source, tmp, fetch_fn=fetch, robots_fn=robots, sleep=lambda s: None)
        file = Path(tmp) / "raw" / source["id"] / "postings.json"
        return r, json.loads(file.read_text(encoding="utf-8")) if file.exists() else None, opened


class Amazon(unittest.TestCase):
    source = {"id": "amazon", "company": "Amazon", "url": "https://www.amazon.jobs/en/locations/canada"}

    def test_rows(self):
        rows, count, total = amazon_jobs.parse_list(AMAZON)
        self.assertEqual((count, total, len(rows)), (3, 343, 3))
        jr = rows[1]
        self.assertEqual(jr["url"], "https://www.amazon.jobs/en/jobs/10633697")       # the number only: titles get reworded
        self.assertTrue(jr["posting_url"].startswith("https://www.amazon.jobs/en/jobs/10633697/jr-software"))
        self.assertEqual((jr["location"], jr["employment_status"], jr["posted_date"], jr["salary_text"]),
                         ("Vancouver, BC", "Part Time", "2026-12-18", "$48,960 per year"))
        self.assertIn("\nBasic qualifications\n", jr["text"])
        self.assertIsNone(rows[0]["salary_text"])

    def test_pay_range_hourly_and_the_same_line_twice(self):
        self.assertEqual(amazon_jobs._pay("Toronto, ON, CAN - 118,600.00 - 160,000.00 CAD Annually\n"
                                          "Vancouver, BC, CAN - 118,600.00 - 160,000.00 CAD Annually"), "$118,600 to $160,000 per year")
        self.assertEqual(amazon_jobs._pay("Whitby, ON, CAN - 24.50 CAD Hourly"), "$24.50 per hour")

    def test_places_abroad_are_left_out(self):
        data = json.loads(AMAZON)
        place = json.loads(data["jobs"][0]["locations"][0])
        us = json.dumps({**place, "normalizedCountryCode": "USA", "normalizedCityName": "Seattle", "region": "WA"})
        data["jobs"][0]["locations"].append(us)
        data["jobs"][1]["locations"] = [us]
        rows, count, _ = amazon_jobs.parse_list(json.dumps(data).encode())
        self.assertEqual((count, [r["location"] for r in rows]), (3, ["Whitby, ON", "Toronto, ON"]))

    def test_every_page_is_read(self):
        def answer(url):
            data = json.loads(AMAZON)
            start = int(url.split("offset=")[1].split("&")[0])
            one = data["jobs"][0]
            data["hits"] = 150
            data["jobs"] = [dict(one, id_icims=str(n), job_path=f"/en/jobs/{n}/x") for n in range(start, min(150, start + 100))]
            return json.dumps(data).encode()
        r, saved, opened = run(amazon_jobs, self.source, answer)
        self.assertEqual((r.status, len(saved["postings"]), len(opened)), ("ok", 150, 2))
        self.assertTrue(all(p["document_text"] and not p["retrieval_error"] for p in saved["postings"]))

    def test_a_changed_format_is_reported_and_nothing_saved(self):
        for body in (b"<html>", b'{"jobs": [{"title": "x"}], "hits": 1}', b'{"error": "no", "jobs": [], "hits": 0}'):
            r, saved, _ = run(amazon_jobs, self.source, lambda u, b=body: b)
            self.assertEqual((r.status, saved), ("parse_failed", None))

    def test_robots(self):
        r, saved, opened = run(amazon_jobs, self.source, lambda u: AMAZON, robots=lambda u: False)
        self.assertEqual((r.status, saved, opened), ("blocked_by_robots", None, []))


class Apple(unittest.TestCase):
    source = {"id": "apple", "company": "Apple", "url": "https://jobs.apple.com/en-ca/search?location=canada-CANC"}

    def test_rows(self):
        rows, total = apple_jobs.parse_list(LIST.decode())
        self.assertEqual((len(rows), total), (5, 5))
        self.assertEqual(rows[0]["posting_url"], "https://jobs.apple.com/en-ca/details/114438004/ca-specialist")
        self.assertIsNone(rows[0]["posted_date"])                       # an always-open job is dated today every day
        self.assertEqual((rows[1]["location"], rows[1]["posted_date"]), ("Montreal", "2026-12-19"))
        self.assertEqual(rows[2]["location"], "Edmonton, AB")            # Southgate Centre
        joined = apple_jobs.join_places(rows)
        self.assertEqual((len(joined), joined[-1]["location"]), (4, "Montreal; Brossard, QC"))      # one job, two stores

    def test_job(self):
        job = apple_jobs.parse_job(JOB.decode(), "114438004")
        self.assertEqual((job["title"], job["posted_date"], job["category"]), ("CA - Specialist", "2026-02-17", "Apple Retail"))
        self.assertIn("\nMinimum qualifications\nYou should have availability", job["text"])
        with self.assertRaises(ParseError):
            apple_jobs.parse_job(JOB.decode(), "200695587")
        with self.assertRaises(ParseError):
            apple_jobs.parse_job("<html></html>", "114438004")

    def test_run(self):
        def answer(url):
            if "/search?" in url:
                return LIST
            if "114438004" in url:
                return JOB
            raise FetchError(f"{url}: HTTP 404", status=404)
        r, saved, opened = run(apple_jobs, self.source, answer)
        self.assertEqual((r.status, len(saved["postings"])), ("ok", 4))
        self.assertEqual(len(opened), 5)                                 # one list page, four jobs
        by = {p["source_job_id"]: p for p in saved["postings"]}
        self.assertTrue(by["114438004"]["document_text"])
        self.assertEqual(by["200607540"]["structured"]["location"], "Montreal; Brossard, QC")

    def test_a_later_page_that_fails_closes_nothing(self):
        many = LIST.decode().replace('\\"totalRecords\\": 5', '\\"totalRecords\\": 26').encode()
        self.assertNotEqual(many, LIST)

        def answer(url):
            if "page=2" in url:
                raise FetchError(f"{url}: HTTP 500", status=500)
            return many if "/search?" in url else JOB
        r, _, _ = run(apple_jobs, self.source, answer)
        self.assertIn("nothing was marked as no longer listed", r.message)


class OracleWorldwide(unittest.TestCase):
    """Employers on Oracle's hiring system that hire in many countries (Hilton, Marriott): "country": "CA"."""
    source = {"id": "hilton", "company": "Hilton", "url": "https://x.example/jobs", "host": "x.example", "site_number": "CX_1009",
              "site_name": "CX_1009", "country": "CA"}

    def job(self, n, country, place, *others):
        return {"Id": str(n), "Title": f"Job {n}", "PostedDate": "2026-12-22", "PrimaryLocationCountry": country, "PrimaryLocation": place,
                "secondaryLocations": [{"CountryCode": c, "Name": p} for c, p in others]}

    def answer(self, *jobs):
        def answer(url):
            if "Details" in url:
                return json.dumps({"items": [{"Title": "Job", "PrimaryLocation": "Dubai, United Arab Emirates",
                                              "ExternalDescriptionStr": "<p>Welcome guests.</p>"}]}).encode()
            return json.dumps({"items": [{"TotalJobsCount": len(jobs), "requisitionList": list(jobs)}]}).encode()
        return answer

    def test_only_jobs_in_canada_and_their_canadian_places(self):
        r, saved, opened = run(camh_oracle, self.source, self.answer(
            self.job(1, "AE", "Dubai, United Arab Emirates"), self.job(2, "CA", "Toronto, ON, Canada"),
            self.job(3, "US", "Buffalo, NY, United States", ("CA", "Niagara Falls, ON, Canada"), ("US", "Erie, PA, United States"))))
        self.assertEqual([p["structured"]["location"] for p in saved["postings"]], ["Toronto, ON", "Niagara Falls, ON"])
        self.assertEqual(len(opened), 3)                               # the list and two jobs: Dubai is not opened

    def test_none_in_canada_closes_nothing(self):
        r, saved, _ = run(camh_oracle, self.source, self.answer(self.job(1, "AE", "Dubai, United Arab Emirates")))
        self.assertEqual((r.status, saved), ("no_postings_found", None))


class GreenhouseWorldwide(unittest.TestCase):
    source = {"id": "geotab", "company": "Geotab", "url": "https://job-boards.greenhouse.io/geotab", "platform": "greenhouse",
              "board": "geotab", "canada_only": True}

    def titles(self, places, **more):
        jobs = [{"id": n, "title": p or "-", "absolute_url": f"https://job-boards.greenhouse.io/geotab/jobs/{n}", "content": "text",
                 "location": {"name": p}} for n, p in enumerate(places, 1)]
        r, saved, _ = run(job_board_api, {**self.source, **more}, lambda u: json.dumps({"jobs": jobs}).encode())
        self.assertNotIn("names_canada", json.dumps(saved))
        return [p["title"] for p in saved["postings"]]

    def test_an_employer_that_writes_the_country(self):
        places = ["Oakville, Ontario - Canada; Atlanta, Georgia - USA", "Remote - Canada", "Dubai - Dubai", "Remote - US"]
        self.assertEqual(self.titles(places), places[:2])
        self.assertEqual(self.titles(places, canada_only=False), places)

    def test_towns_abroad_without_their_country(self):             # Achievers: "Chennai"; PlayStation: "Japan, Tokyo"
        places = ["Toronto", "Remote or Mississauga", "San Francisco, CA • Toronto, ON", "London, Ontario", "Chennai", "Japan, Tokyo", "San Francisco, CA • New York, NY",
                  "Paris", "Sydney; Warsaw", None]
        self.assertEqual(self.titles(places, canadian_places_only=True), places[:4])

    def test_the_safety_limit_counts_the_whole_list(self):
        jobs = [{"id": n, "title": "x", "absolute_url": f"https://job-boards.greenhouse.io/geotab/jobs/{n}", "content": "text",
                 "location": {"name": "Toronto"}} for n in range(1, 503)]
        answer = lambda u: json.dumps({"jobs": jobs}).encode()      # noqa: E731
        self.assertEqual(run(job_board_api, self.source, answer)[0].status, "parse_failed")
        self.assertEqual(run(job_board_api, {**self.source, "max_jobs": 600}, answer)[0].status, "ok")

    def test_an_employer_that_never_writes_it(self):
        self.assertEqual(self.titles(["Toronto", "Calgary, AB"]), ["Toronto", "Calgary, AB"])


class SharedSiteTest(unittest.TestCase):
    """ExxonMobil's site lists Imperial's jobs too: 22 jobs were on the board twice on 2026-12-22."""
    WHOLE = {"id": "exxonmobil", "url": "https://jobs.example.com"}
    PART = {"id": "imperial", "url": "https://jobs.example.com/Imperial"}

    @staticmethod
    def job(source, path):
        url = "https://jobs.example.com" + path
        return {"source_id": source, "job_key": url, "posting_url": url}

    def test_a_job_two_employers_have_is_shown_once_under_its_own(self):
        shared, own = "/Imperial/job/Engineer/1", "/ExxonMobil/job/Technician/2"
        for order in ([self.WHOLE, self.PART], [self.PART, self.WHOLE]):
            jobs = [self.job(s["id"], p) for s in order for p in ((shared, own) if s is self.WHOLE else (shared,))]
            self.assertEqual(sorted((j["source_id"], j["posting_url"][24:]) for j in once_each(jobs, order)),
                             [("exxonmobil", own), ("imperial", shared)])

    def test_the_first_employer_keeps_it_when_neither_address_is_nearer(self):
        jobs = [self.job("a", "/job/1"), self.job("b", "/job/1")]
        self.assertEqual(once_each(jobs, [{"id": "a", "url": "https://a.ca"}, {"id": "b", "url": "https://b.ca"}]), jobs[:1])


class TownInTheListTest(unittest.TestCase):
    """White Spot and Pan American Silver name the town only in the careers page's row, Baker Tilly only in an attribute."""
    LIST = """<div class="post"><div><h4>Line Cook</h4><h5>Abbotsford</h5></div><a href="/position/line-cook-61">Apply Now</a></div>
              <div class="post"><div><h4>Server</h4><h5>Location: Burnaby</h5></div><a href="/position/server-6">Apply Now</a></div>
              <a href="/position/office">Office</a>"""

    def test_the_row_around_the_link(self):
        rows = own_pages.parse_listing(self.LIST, "https://www.whitespot.ca/careers/open-positions",
                                       {"job_path": "^/position/[a-z0-9-]+$", "row_selector": ".post", "row_location": "h5"})
        self.assertEqual([(r["url"].split("/")[-1], r.get("location")) for r in rows],
                         [("line-cook-61", "Abbotsford"), ("server-6", "Burnaby"), ("office", None)])

    def test_an_attribute_of_the_job_page(self):
        html = ('<main><h1>Tax Manager</h1><div><span title="Sudbury, Timmins, Ontario"><span>Sudbury</span><span>Timmins</span></span></div><p>'
                + "We look for a tax manager. " * 20 + "</p></main>")
        entry = {"job_path": "^/o/", "location_selector": "h1 + div span[title]", "location_attribute": "title"}
        self.assertEqual(own_pages.parse_job_page(html, "https://www.bakertilly.ca/o/tax", entry)["location"], "Sudbury, Timmins, Ontario")


if __name__ == "__main__":
    unittest.main()


class ListMadeShorterTest(unittest.TestCase):
    """Boehringer's search for Canada gave 44 jobs, 39 of them abroad. With a better filter 5 are left: "less than half" would keep the
    39 for ever, so the entry says when its list was changed."""
    ENTRY = {"id": "example", "company": "Example", "url": "https://example.com/jobs"}

    def save(self, folder, n, **more):
        rows = [{"url": f"https://example.com/jobs/{i}", "job_id": str(i), "title": f"Nurse {i}", "text": "Care. " * 40} for i in range(n)]
        return listed_jobs.save({**self.ENTRY, **more}, folder, rows).postings

    def test_the_old_jobs_go(self):
        listed = lambda postings: sum(p["listed_now"] for p in postings)
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(listed(self.save(tmp, 20)), 20)
            self.assertEqual(listed(self.save(tmp, 5)), 20)                                      # not trusted
            changed = {"list_changed": "2026-12-22T00:00"}
            self.assertEqual(listed(self.save(tmp, 5, **changed)), 5)                            # counted anew, once
            self.assertEqual(listed(self.save(tmp, 20, **changed)), 20)
            self.assertEqual(listed(self.save(tmp, 5, **changed)), 20)                           # from then on compared again


class OlderLettersTest(unittest.TestCase):
    def test_a_site_that_is_not_in_utf8(self):
        """UNI's pages (2026-12-23) are written in cp1252: without "encoding" every accent was lost."""
        url, said = "https://example.com/emploi/1", "Chargé de prêts – été"
        for body, expected in ((said.encode("cp1252"), said.encode("utf-8")), (b"%PDF-1.7 \xe9", b"%PDF-1.7 \xe9")):
            page = Fetched(url, url, 200, "text/html", body, "sha", "2026-12-23T21:00:00+00:00")
            self.assertEqual(own_pages.recoded(lambda u, **k: page, "cp1252")(url).body, expected)


class PinpointAbroadTest(unittest.TestCase):
    """Impark's feed (2026-12-23): jobs in Canada and the United States together, places by the employer's own codes."""
    SRC = {"id": "impark", "feed": "https://careers.example.com/jobs.rss", "only_with": "CA\\$",
           "place_codes": {"I5": "Winnipeg, MB"}}

    @staticmethod
    def item(n, place, pay):
        text = f"<p>Location: {place}</p><p>Compensation: {pay} / hour</p><p>Park the cars.</p>"
        return (f"<item><title>Attendant {n}</title><link>https://careers.example.com/jobs/{n}</link>"
                f"<description>{text.replace('<', '&lt;').replace('>', '&gt;')}</description></item>")

    def test_only_jobs_paid_in_canadian_dollars(self):
        feed = "<rss><channel>" + self.item(1, "I5-346_251 DONALD ST", "CA$17.05") + self.item(2, "White Plains, NY", "$17.00") \
            + self.item(3, "I10-D40_PATROL DEPT", "CA$18.79") + "</channel></rss>"
        rows = pinpoint.parse_feed(feed.encode(), self.SRC)
        self.assertEqual([(r["job_id"], r["location"]) for r in rows], [("1", "Winnipeg, MB"), ("3", None)])
        everything = pinpoint.parse_feed(feed.encode(), {"feed": self.SRC["feed"]})
        self.assertEqual([r["location"] for r in everything], [None] * 3)     # neither a code nor an American town is a town here
