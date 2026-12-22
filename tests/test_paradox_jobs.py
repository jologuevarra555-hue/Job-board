"""Careers sites built with Paradox (McDonald's Canada, Nike). The fixtures are shortened copies of the real pages of
2026-12-22, without the restaurant owners' names."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pipeline.fetch import FetchError, Fetched
from pipeline.sources import paradox_jobs as P
from pipeline.sources.schema_jobs import ParseError

FIX = Path(__file__).parent / "fixtures"
LIST = (FIX / "paradox_list.html").read_text(encoding="utf-8")
JOB = (FIX / "paradox_job.html").read_bytes()
URL = "https://careers.mcdonalds.ca/restaurant-jobs"
SITE = "https://careers.mcdonalds.ca/"
SOURCE = {"id": "mcdonalds", "company": "McDonald's Canada", "url": URL, "join_towns": True}


def run(source, answer, times=1, robots=lambda u: True):
    """Runs the reader `times` times into one folder: [(result, saved file, addresses opened)] of each run."""
    out = []
    with tempfile.TemporaryDirectory() as tmp:
        for n in range(times):
            opened = []

            def fetch(url, **k):
                opened.append(url)
                return Fetched(url, url, 200, "text/html", answer(url), "sha", "2026-12-22T05:30:00+00:00")
            r = P.fetch_source(source, tmp, fetch_fn=fetch, robots_fn=robots, sleep=lambda s: None)
            file = Path(tmp) / "raw" / source["id"] / "postings.json"
            out.append((r, json.loads(file.read_text(encoding="utf-8")) if file.exists() else None, opened))
    return out


def answer(url):
    return JOB if "/job/" in url else LIST.encode() if url == URL else LIST.replace("P8-", "Q9-").encode()


class Parse(unittest.TestCase):
    def test_rows_and_canada_only(self):
        rows, total = P.parse_list(LIST, URL)
        self.assertEqual((len(rows), total), (5, 5))
        self.assertEqual(rows[4]["countries"], ["India"])
        here = P.in_countries(rows, ["Canada"])
        self.assertEqual([r["location"] for r in here], ["Edmonton, AB", "Brossard, QC", "Brossard, QC", "Saint-Bruno, QC"])
        self.assertEqual(here[0]["url"], SITE + "17th-tamarack-mcdonald-s-full-time-crew-member/job/P8-126884-0")

    def test_a_changed_page_is_reported(self):
        for page in ("<html></html>", LIST.replace('"jobSearch"', '"other"'), LIST.replace('"jobs": [', '"jobs": 5, "x": [')):
            with self.assertRaises(ParseError):
                P.parse_list(page, URL)

    def test_town_names(self):
        for raw, shown in {"MELVILLE": "Melville", "BroSSard": "Brossard", "SAINT-BRUNO": "Saint-Bruno", "Red Deer": "Red Deer",
                           "ST. JOHN'S": "St. John's", "McBride": "McBride", "L'ASSOMPTION": "L'Assomption",
                           "NIAGARA-ON-THE-LAKE": "Niagara-on-the-Lake", "100 Mile House": "100 Mile House"}.items():
            self.assertEqual(P.town(raw), shown)

    def test_copies_of_an_ad_lose_that_word(self):
        for raw, shown in {"COPY - COPY - Full Time Crew Member": "Full Time Crew Member", "Copy of Shift Manager": "Shift Manager",
                           "Copy Editor": "Copy Editor", "Copywriter": "Copywriter"}.items():
            self.assertEqual(P.COPY.sub("", raw), shown)

    def test_one_row_for_a_post_in_a_town(self):
        rows = P.in_countries(P.parse_list(LIST, URL)[0], ["Canada"])
        joined = P.join_towns(rows)
        self.assertEqual([len(r["everywhere"]) for r in joined], [1, 2, 1])
        first, second = (r["url"] for r in rows[1:3])
        self.assertEqual(joined[1]["url"], min(first, second))
        self.assertEqual(P.join_towns(rows, {max(first, second)})[1]["url"], max(first, second))   # the one on the board stays


class Fetch(unittest.TestCase):
    def test_saves_the_text_with_every_restaurant(self):
        (r, saved, opened), = run(SOURCE, answer)
        self.assertEqual((r.status, len(saved["postings"]), opened[0]), ("ok", 3, URL))
        two = next(p for p in saved["postings"] if p["structured"]["location"] == "Brossard, QC")
        self.assertIn("Open at 2 restaurants in Brossard, QC:", two["document_text"])
        self.assertIn(f"8025 Boulevard Du Quartier: {SITE}assistant-manager-1st-2nd-position/job/", two["document_text"])
        one = next(p for p in saved["postings"] if p["structured"]["location"] == "Edmonton, AB")
        self.assertTrue(one["document_text"].endswith("Address: 835 Tamarack Way N.W."))
        self.assertEqual(one["structured"]["posted_date"], "2026-12-15")

    def test_without_joining_every_job_is_its_own(self):
        (r, saved, _), = run(dict(SOURCE, join_towns=False), answer)
        self.assertEqual(len(saved["postings"]), 4)

    def test_every_page_is_read(self):
        more = LIST.replace('"totalJob": 5', '"totalJob": 10')

        def pages(url):
            return JOB if "/job/" in url else more.encode() if url == URL else more.replace("P8-", "Q9-").replace("R-9", "R-8").encode()
        (r, saved, opened), = run(dict(SOURCE, join_towns=False), pages)
        self.assertEqual([u for u in opened if "/job/" not in u], [URL, URL + "/page/2"])
        self.assertEqual(len(saved["postings"]), 8)

    def test_a_site_that_repeats_its_first_page(self):
        (_, _, opened), = run(SOURCE, lambda u: JOB if "/job/" in u else LIST.replace('"totalJob": 5', '"totalJob": 900').encode())
        self.assertEqual(len([u for u in opened if "/job/" not in u]), 2)

    def test_a_failed_later_page_closes_nothing(self):
        more = LIST.replace('"totalJob": 5', '"totalJob": 10')

        def pages(url):
            if url.endswith("/page/2"):
                raise FetchError("HTTP 500")
            return JOB if "/job/" in url else more.encode()
        (r, _, _), = run(SOURCE, pages)
        self.assertIn("nothing was marked as no longer listed", r.message)

    def test_a_long_list_is_kept_for_some_hours(self):
        source = dict(SOURCE, list_hours=20, max_pages_per_run=1)
        first, second = run(source, answer, times=2)
        self.assertIn(URL, first[2])
        self.assertNotIn(URL, second[2])
        self.assertEqual((len(first[2]), len(second[2])), (2, 1))                    # one job page each run
        self.assertEqual(sum(bool(p["document_text"]) for p in second[1]["postings"]), 2)
        with mock.patch.object(P, "utcnow", side_effect=["2026-12-22T05:00:00+00:00", "2026-12-23T05:00:00+00:00"]):
            self.assertIn(URL, run(source, answer, times=2)[1][2])

    def test_a_long_list_goes_on_where_the_time_ended(self):
        def pages(url):
            if "/job/" in url:
                return JOB
            n = int(url.rsplit("/", 1)[1]) if "/page/" in url else 1
            return LIST.replace('"totalJob": 5', '"totalJob": 20').replace("P8-", f"P{n}-").replace("R-9", f"R{n}-9").encode()
        source = dict(SOURCE, join_towns=False, list_hours=20)
        # the time ends after two list pages, then after one more, then not at all
        with mock.patch.object(P, "exhausted", side_effect=[False, True, True, *[False] * 9]):
            first, second, third, fourth = run(source, pages, times=4)
        lists = [[u.rsplit("/", 1)[1] for u in opened if "/job/" not in u] for _, _, opened in (first, second, third, fourth)]
        self.assertEqual(lists[0], ["restaurant-jobs", "2"])
        self.assertEqual(lists[1], [])                          # no time for even one page: nothing lost
        self.assertEqual(lists[2:], [["3", "4"], []])           # the whole list is known now
        self.assertEqual([len(s["postings"]) for _, s, _ in (first, third)], [8, 16])
        self.assertIn("nothing was marked as no longer listed", first[0].message)
        self.assertNotIn("nothing was marked", third[0].message)

    def test_the_page_to_go_on_with_is_gone(self):          # the list became shorter meanwhile: its jobs are read all the same
        def pages(url):
            if url.endswith("/page/2"):
                raise FetchError("HTTP 404")
            return JOB if "/job/" in url else LIST.replace('"totalJob": 5', '"totalJob": 20').encode()
        with mock.patch.object(P, "exhausted", side_effect=[True, *[False] * 9]):
            first, second = run(dict(SOURCE, join_towns=False, list_hours=20), pages, times=2)
        self.assertEqual((second[0].status, [u.rsplit("/", 1)[1] for u in second[2] if "/job/" not in u]), ("ok", ["2"]))
        self.assertTrue(all(p["document_text"] for p in second[1]["postings"]))
        self.assertIn("nothing was marked as no longer listed", second[0].message)

    def test_refusals_and_changes(self):
        def no(url):
            raise FetchError(f"{url}: HTTP 403")
        self.assertEqual(run(SOURCE, no)[0][0].status, "fetch_failed")
        self.assertEqual(run(SOURCE, answer, robots=lambda u: False)[0][0].status, "blocked_by_robots")
        self.assertEqual(run(SOURCE, lambda u: b"<html></html>")[0][0].status, "parse_failed")
        self.assertEqual(run(dict(SOURCE, countries=["Peru"]), answer)[0][0].status, "no_postings_found")


if __name__ == "__main__":
    unittest.main()
