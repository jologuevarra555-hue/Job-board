"""UKG job boards, read only for employers with "read_anyway" (pipeline/sources/ukg_jobs.py)."""
import json
import tempfile
import unittest
from types import SimpleNamespace

from pipeline.fetch import FetchError
from pipeline.sources import ukg_jobs

BOARD = "https://recruiting.ultipro.ca/BRU5000BRUY/JobBoard/0e290721-e4a1-4958-8468-f3fa26bc66d0"
SOURCE = {"id": "x", "company": "X", "adapter": "ukg_jobs", "url": BOARD + "/?q=&o=postedDateDesc", "default_location": "Ottawa, ON"}


def job_id(n):
    return f"{n:08d}-0000-4000-8000-000000000000"


def service(total, page=ukg_jobs.PAGE):
    asked = []

    def post(url, payload):
        skip = payload["opportunitySearch"]["Skip"]
        asked.append((url, skip))
        some = [{"Id": job_id(n), "Title": f" Nurse  {n}"} for n in range(skip, min(total, skip + page))]
        return SimpleNamespace(body=json.dumps({"opportunities": some, "totalCount": total}).encode(), sha256="s")
    return post, asked


class Board(unittest.TestCase):
    def read(self, post, robots=lambda u: True):
        return ukg_jobs.read_board(BOARD, robots, lambda s: None, 1, post)

    def test_every_page_of_the_list(self):
        post, asked = service(120)
        rows, _ = self.read(post)
        self.assertEqual((len(rows), [s for _, s in asked]), (120, [0, 50, 100]))
        self.assertEqual(asked[0][0], BOARD + "/JobBoardView/LoadSearchResults")
        self.assertEqual(rows[1]["title"], "Nurse 1")
        self.assertTrue(ukg_jobs.JOB.match(rows[1]["url"]))

    def test_a_list_cut_short_is_an_error(self):
        post, _ = service(120)
        with self.assertRaisesRegex(ukg_jobs.ParseError, "50 of its 120"):
            self.read(lambda url, payload: post(url, {"opportunitySearch": {"Skip": 0}}))

    def test_without_the_owners_yes_robots_txt_counts(self):
        with self.assertRaisesRegex(FetchError, "robots.txt"):
            self.read(service(3)[0], robots=lambda u: "JobBoardView" not in u)
        with tempfile.TemporaryDirectory() as tmp:
            r = ukg_jobs.fetch_source(SOURCE, tmp, robots_fn=lambda u: "JobBoardView" not in u, post=service(3)[0])
        self.assertEqual(r.status, "blocked_by_robots")

    def test_jobs_with_their_text(self):
        page = ('<script>var opportunity = new US.Opportunity.CandidateOpportunityDetail({"Title": "Nurse 0", "Description": "<p>'
                + "Cares for patients. " * 20 + '</p>", "FullTime": true, "PostedDate": "2026-12-20T10:00:00Z", "Locations": [{"Address": '
                '{"City": "Ottawa", "State": {"Code": "ON"}, "Country": {"Code": "CAN"}}}]});</script>').encode()
        with tempfile.TemporaryDirectory() as tmp:
            r = ukg_jobs.fetch_source(SOURCE, tmp, robots_fn=lambda u: True, post=service(1)[0], sleep=lambda s: None,
                                      fetch_fn=lambda url, **kw: SimpleNamespace(body=page, sha256="s", final_url=url, fetched_at="2026-12-25T00:00:00+00:00"))
        self.assertEqual(r.status, "ok", r.message)
        self.assertEqual((r.postings[0]["title"], r.postings[0]["structured"]["location"]), ("Nurse 0", "Ottawa, ON"))

    def test_an_empty_board(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = ukg_jobs.fetch_source(SOURCE, tmp, robots_fn=lambda u: True, post=service(0)[0])
        self.assertEqual(r.status, "no_postings_found")


if __name__ == "__main__":
    unittest.main()
