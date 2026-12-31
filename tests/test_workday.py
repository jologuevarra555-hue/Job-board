"""pipeline/sources/workday.py: Workday's public job data (shape as Workday's careers pages receive it)."""
import json
import tempfile
import unittest
from unittest import mock
from pathlib import Path

from pipeline.fetch import Fetched, FetchError
from pipeline import workday_place
from pipeline.locations import resolve
from pipeline.sources import workday
from pipeline.sources.listed_jobs import ParseError

SRC = {"id": "td", "company": "TD Bank", "adapter": "workday", "host": "td.wd3.myworkdayjobs.com", "tenant": "td",
       "site": "TD_Bank_Careers", "official_domain": "td.com", "url": "https://td.wd3.myworkdayjobs.com/TD_Bank_Careers"}
LIST = {"total": 3, "jobPostings": [
    {"title": "Personal Banking Associate", "externalPath": "/job/Edmonton-AB/Personal-Banking-Associate_R1001",
     "locationsText": "Edmonton, Alberta", "postedOn": "Posted Today", "bulletFields": ["R1001"]},
    {"title": "Analyst", "externalPath": "/job/Toronto-ON/Analyst_R1002", "locationsText": "2 Locations",
     "bulletFields": ["R1002"]},
    {"title": "", "externalPath": "/job/x_R1"}]}
DETAIL = {"jobPostingInfo": {"title": "Personal Banking Associate", "jobDescription": "<p>Help <b>customers</b>.</p>",
                             "location": "Edmonton, Alberta", "additionalLocations": ["Calgary, Alberta"],
                             "timeType": "Full time", "startDate": "2026-12-10", "endDate": "2026-12-31",
                             "jobReqId": "R1001"}}


def fetched(obj, url="u"):
    b = json.dumps(obj).encode()
    return Fetched(url, url, 200, "application/json", b, "sha", "2026-12-15T00:00:00+00:00")


class Workday(unittest.TestCase):
    def test_list(self):
        rows, total = workday.parse_list(json.dumps(LIST).encode(), lambda p: "https://td.wd3.myworkdayjobs.com/TD_Bank_Careers" + p)
        self.assertEqual(total, 3)
        self.assertEqual([r["job_id"] for r in rows], ["R1001", "R1002"])
        self.assertTrue(rows[0]["url"].endswith("/TD_Bank_Careers/job/Edmonton-AB/Personal-Banking-Associate_R1001"))

    def test_a_list_with_the_place_where_others_have_the_number(self):
        """Michael Kors and Thomson Reuters say "Burnaby" or "Frisco; Toronto" in that field; GoodLife says "Regular"."""
        jobs = [{"title": "T", "externalPath": f"/job/x/T_R{i}", "bulletFields": [b]} for i, b in enumerate(("Burnaby", "Frisco; Toronto", "Regular", "R9"))]
        rows, _ = workday.parse_list(json.dumps({"total": 4, "jobPostings": jobs}).encode(), str)
        self.assertEqual([(r["location"], r["job_id"]) for r in rows], [("Burnaby", "R0"), ("Frisco; Toronto", "R1"), (None, "Regular"), (None, "R9")])

    def test_the_town_in_a_jobs_address(self):
        """Addresses of 2026-12-23. The page, once read, says the place in full; until then the board had no town for 340 jobs."""
        at = lambda words: workday_place.place(f"https://x.wd3.myworkdayjobs.com/Careers/job/{words}/Analyst_R1")
        for words, town in {"Toronto-40-King-St-W-Corp": "Toronto, ON", "Canada-Toronto-Ontario": "Toronto, ON", "Montral-Quebec-CAN": "Montréal, QC",
                            "CAN-Ontario-Waterloo-500-King-Street-North": "Waterloo, ON", "ParaMed---Thunder-Bay-Ontario": "Thunder Bay, ON",
                            "Qualicum-Beach-BC": "Qualicum Beach, BC", "Ontario---St-Catharines": "St. Catharines, ON", "Lvis": "Lévis, QC"}.items():
            self.assertEqual(at(words), town, words)
        for words in ("Mount-Laurel-New-Jersey", "Houston-1301-Fannin-Corp", "Vancouver-WA", "Quebec-Canada", "United-States-of-America-Frisco-Texas",
                      "Richmond", "CAN-Quebec---Full-Time-Remote", "Dallas-Infomart-Office-DAI", "Ottawa-IL"):
            self.assertIsNone(at(words), words)
        self.assertIsNone(workday_place.place("https://x.wd3.myworkdayjobs.com/Careers"))
        job = "https://accenture.wd103.myworkdayjobs.com/AccentureCareers/job/Toronto-40-King-St-W-Corp/Principal_R1"
        self.assertEqual(resolve("accenture", "", "", job, "Principal")[0], {"ON": ["Toronto"]})
        self.assertEqual(resolve("accenture", "3 Locations", "", job, "Principal"), ({"ON": ["Toronto"]}, "more"))      # and others, not named yet
        self.assertEqual(resolve("accenture", "Halifax, NS", "", job, "Principal")[0], {"NS": ["Halifax"]})

    def test_shared_workday_address(self):
        s = {"host": "wd10.myworkdaysite.com", "tenant": "leduc", "site": "EXT"}
        self.assertEqual(workday.page_base(s), "https://wd10.myworkdaysite.com/recruiting/leduc/EXT")
        self.assertEqual(workday.api_base(s), "https://wd10.myworkdaysite.com/wday/cxs/leduc/EXT")
        self.assertEqual(workday.page_base(SRC), "https://td.wd3.myworkdayjobs.com/TD_Bank_Careers")

    def test_detail(self):
        d = workday.parse_detail(json.dumps(DETAIL).encode())
        self.assertEqual(d["closing_date"], "2026-12-31")
        self.assertEqual(d["location"], "Edmonton, Alberta; Calgary, Alberta")
        self.assertIn("Help customers.", d["text"])
        self.assertIn("Job type: Full time", d["text"])

    def test_changed_format_is_a_parse_error(self):
        with self.assertRaises(ParseError):
            workday.parse_list(b'{"something": []}', str)
        with self.assertRaises(ParseError):
            workday.parse_detail(b"<html>")

    def test_fetch_source_end_to_end(self):
        posts, gets = [], []

        def post(url, payload):
            posts.append((url, payload["offset"]))
            return fetched(LIST if payload["offset"] == 0 else {"total": 0, "jobPostings": []})

        def get(url, **kw):
            gets.append(url)
            return fetched(DETAIL, url)
        with tempfile.TemporaryDirectory() as tmp:
            r = workday.fetch_source(SRC, tmp, fetch_fn=get, robots_fn=lambda u: True, sleep=lambda s: None,
                                     post_fn=post)
            self.assertEqual(r.status, "ok", r.message)
            saved = json.loads((Path(tmp) / "raw" / "td" / "postings.json").read_text())
        self.assertEqual(posts[0], ("https://td.wd3.myworkdayjobs.com/wday/cxs/td/TD_Bank_Careers/jobs", 0))
        self.assertTrue(all(u.startswith("https://td.wd3.myworkdayjobs.com/wday/cxs/td/TD_Bank_Careers/job/") for u in gets))
        self.assertEqual(len(saved["postings"]), 2)

    def test_places_left_out(self):
        first = {**LIST, "jobPostings": [{**LIST["jobPostings"][0], "locationsText": "Colombia"}, *LIST["jobPostings"][1:]]}
        with tempfile.TemporaryDirectory() as tmp:
            r = workday.fetch_source({**SRC, "skip_locations": "^colombia$"}, tmp, fetch_fn=lambda u, **k: fetched(DETAIL, u),
                                     robots_fn=lambda u: True, sleep=lambda s: None,
                                     post_fn=lambda u, p: fetched(first if p["offset"] == 0 else {"total": 0, "jobPostings": []}))
            self.assertEqual(r.status, "ok", r.message)
            saved = json.loads((Path(tmp) / "raw" / "td" / "postings.json").read_text())
        self.assertEqual([p["source_job_id"] for p in saved["postings"]], ["R1002"])

    def test_applied_facets_filter_the_list_like_the_careers_page(self):
        sent = []

        def post(url, payload):
            sent.append(payload["appliedFacets"])
            return fetched(LIST if payload["offset"] == 0 else {"total": 0, "jobPostings": []})
        canada = {**SRC, "applied_facets": {"Location_Country": ["canada-id"]}}
        with tempfile.TemporaryDirectory() as tmp:
            for src in (SRC, canada):
                workday.fetch_source(src, tmp, fetch_fn=lambda u, **k: fetched(DETAIL, u), robots_fn=lambda u: True,
                                     sleep=lambda s: None, post_fn=post)
        self.assertEqual(sent[0], {})                                      # no filter unless sources.json asks
        self.assertEqual(sent[-1], {"Location_Country": ["canada-id"]})

    def _with_filter(self, answers):
        """(result, the filters sent) for an employer whose filter is called locationCountry in sources.json."""
        sent = []

        def post(url, payload):
            sent.append(payload["appliedFacets"])
            got = answers(payload["appliedFacets"])
            if isinstance(got, Exception):
                raise got
            return fetched(got)
        with tempfile.TemporaryDirectory() as tmp:
            result = workday.fetch_source({**SRC, "applied_facets": {"locationCountry": ["ca"]}}, tmp, post_fn=post, sleep=lambda s: None,
                                          fetch_fn=lambda u, **k: fetched(DETAIL, u), robots_fn=lambda u: True)
        return result, sent

    def test_an_empty_filtered_list_is_checked_against_the_sites_own_filter(self):      # AIG, 2026-12-28: 15 jobs, then none
        boxes = {"total": 9, "jobPostings": LIST["jobPostings"], "facets": [{"facetParameter": "Location_Country", "values": [{"id": "ca"}]}]}
        empty = {"total": 0, "jobPostings": []}
        result, sent = self._with_filter(lambda f: LIST if f == {"Location_Country": ["ca"]} else empty if f else boxes)
        self.assertEqual((result.status, sent[-1]), ("ok", {"Location_Country": ["ca"]}), result.message)
        for whole in ({**boxes, "facets": []}, FetchError("HTTP 429", status=429)):      # really none, or the second look was refused
            result, sent = self._with_filter(lambda f: empty if f else whole)
            self.assertEqual((result.status, sent), ("no_postings_found", [{"locationCountry": ["ca"]}, {}]))

    def test_a_site_without_a_country_filter_is_asked_for_its_canadian_places(self):     # Canopy Growth, 2026-12-29
        def whole(*places):
            box = {"facetParameter": "locations", "values": [{"id": f"p{n}", "descriptor": p} for n, p in enumerate(places)]}
            return {"total": 9, "jobPostings": LIST["jobPostings"], "facets": [{"facetParameter": "locationMainGroup", "values": [box]}]}

        def answers(site):
            return lambda f: site if not f else FetchError("HTTP 400", status=400) if "locationCountry" in f else LIST
        result, sent = self._with_filter(answers(whole("Calgary, AB", "Frankfurt, Germany", "Montreal, QC")))
        self.assertEqual((result.status, sent[-1]), ("ok", {"locations": ["p0", "p2"]}), result.message)
        self.assertEqual(self._with_filter(answers(whole("Frankfurt, Germany", "Austin, TX")))[0].status, "no_postings_found")
        self.assertEqual(self._with_filter(answers(whole("Frankfurt, Germany", "Head office")))[0].status, "fetch_failed")    # cannot tell

    def test_a_filter_the_site_does_not_have_names_the_ones_it_has(self):               # Canopy Growth, 2026-12-28
        whole = {"total": 9, "jobPostings": LIST["jobPostings"], "facets": [{"facetParameter": "locations", "values": [{"id": "x"}]}]}
        result, _ = self._with_filter(lambda f: FetchError("HTTP 400", status=400) if f else whole)
        self.assertEqual(result.status, "fetch_failed")
        self.assertIn("(its filters: locations)", result.message)

    def test_stops_asking_after_repeated_too_many_requests(self):
        from pipeline.fetch import FetchError
        many = {"total": 8, "jobPostings": [{"title": f"Job {i}", "externalPath": f"/job/x_R{i}", "bulletFields": [f"R{i}"]}
                                            for i in range(8)]}
        gets = []

        def get(url, **kw):
            gets.append(url)
            raise FetchError(f"{url}: HTTP 429", status=429)
        with tempfile.TemporaryDirectory() as tmp:
            r = workday.fetch_source(SRC, tmp, fetch_fn=get, robots_fn=lambda u: True, sleep=lambda s: None,
                                     post_fn=lambda u, p: fetched(many if p["offset"] == 0 else {"jobPostings": []}))
        self.assertEqual(len(gets), workday.GIVE_UP_AFTER_429)      # the other 5 wait for the next run
        self.assertIn("8 failed", r.message)

    def test_time_budget_per_employer(self):
        many = {"total": 4, "jobPostings": [{"title": f"Job {i}", "externalPath": f"/job/x_R{i}", "bulletFields": [f"R{i}"]}
                                            for i in range(4)]}
        now, gets = [0.0], []

        def get(url, **kw):
            gets.append(url)
            now[0] += 10 * 60                                       # each job page "takes" 10 minutes
            return fetched(DETAIL, url)
        with tempfile.TemporaryDirectory() as tmp:
            workday.fetch_source(SRC, tmp, fetch_fn=get, robots_fn=lambda u: True, sleep=lambda s: None,
                                 post_fn=lambda u, p: fetched(many if p["offset"] == 0 else {"jobPostings": []}),
                                 clock=lambda: now[0])
        self.assertEqual(len(gets), 2)                              # 15-minute budget

    def test_slow_mode_reads_a_moving_slice_of_a_long_list(self):
        slow = dict(SRC, slow=True, list_pages_per_run=2)
        covered = set()
        for hour in range(10):                                      # 10 hourly runs over a 200-job list
            asked = []

            def post(url, payload, **kw):
                asked.append(payload["offset"])
                o = payload["offset"]
                return fetched({"total": 200 if o == 0 else 0, "jobPostings": [
                    {"title": f"J{i}", "externalPath": f"/job/x_R{i}", "bulletFields": [f"R{i}"]} for i in range(o, o + 20)]})
            with tempfile.TemporaryDirectory() as tmp:
                workday.fetch_source(slow, tmp, fetch_fn=lambda u, **k: fetched(DETAIL, u), robots_fn=lambda u: True,
                                     sleep=lambda s: None, post_fn=post, now=lambda: hour * 3600)
            self.assertEqual(asked[0], 0)
            self.assertEqual(len(asked), 3)                         # the newest page + a 2-page slice
            covered.update(asked)
        self.assertEqual(covered, set(range(0, 200, 20)))           # the whole list within 10 runs

    def test_the_owners_computer_reads_larger_portions(self):
        asked, gets = [], []

        def post(url, payload, **kw):
            o = payload["offset"]
            asked.append(o)
            return fetched({"total": 1000 if o == 0 else 0, "jobPostings": [
                {"title": f"J{i}", "externalPath": f"/job/x_R{i}", "bulletFields": [f"R{i}"]} for i in range(o, o + 20)]})

        def get(url, **kw):
            gets.append(url)
            return fetched(DETAIL, url)
        for own, lists, jobs in ((None, 6, 15), ("1", 50, 30)):
            asked.clear()
            gets.clear()
            with tempfile.TemporaryDirectory() as tmp, mock.patch("pipeline.own_scraper.on", return_value=bool(own)):
                workday.fetch_source(dict(SRC, slow=True, max_pages_per_run=15), tmp, fetch_fn=get, robots_fn=lambda u: True,
                                     sleep=lambda s: None, post_fn=post, now=lambda: 0)
            self.assertEqual((len(asked), len(gets)), (lists, jobs))

    def test_the_owners_computer_closes_what_left_a_long_list(self):       # TD, 2026-12-31: 1,645 jobs, not one ever closed
        jobs = list(range(1000))

        def post(url, payload, **kw):
            o = payload["offset"]
            return fetched({"total": len(jobs) if o == 0 else 0, "jobPostings": [
                {"title": f"J{i}", "externalPath": f"/job/x_R{i}", "bulletFields": [f"R{i}"]} for i in jobs[o:o + 20]]})
        with tempfile.TemporaryDirectory() as tmp, mock.patch("pipeline.own_scraper.on", return_value=True):
            for _ in range(2):
                r = workday.fetch_source(dict(SRC, slow=True), tmp, fetch_fn=lambda u, **k: fetched(DETAIL, u), robots_fn=lambda u: True,
                                         sleep=lambda s: None, post_fn=post, now=lambda: 0)
                closed = [p["title"] for p in r.postings if not p["listed_now"]]
                jobs.remove(500) if 500 in jobs else None
        self.assertEqual((r.status, closed), ("ok", ["J500"]))

    def test_slow_mode_stops_at_the_first_refusal(self):
        from pipeline.fetch import FetchError
        gets = []

        def get(url, **kw):
            gets.append(kw)
            raise FetchError(f"{url}: HTTP 429", status=429)
        with tempfile.TemporaryDirectory() as tmp:
            workday.fetch_source(dict(SRC, slow=True), tmp, fetch_fn=get, robots_fn=lambda u: True,
                                 sleep=lambda s: None, post_fn=lambda u, p, **k: fetched(LIST if p["offset"] == 0 else {}))
        self.assertEqual(gets, [{"retries": 0}])

    def test_robots_refusal(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = workday.fetch_source(SRC, tmp, robots_fn=lambda u: False, post_fn=None)
        self.assertEqual(r.status, "blocked_by_robots")


if __name__ == "__main__":
    unittest.main()
