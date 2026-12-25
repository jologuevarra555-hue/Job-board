"""iTacit job sites (Horizon Health Network), as the data was on 2026-12-25."""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from pipeline.sources import itacit

SITE = {"id": "horizonhealth", "company": "Horizon Health Network", "url": "https://horizonnb.itacit.com/itacit-career-ui/postings?CLIENT=7&SID=3"}


def listed(number=222179, title="Miramichi Licensed Practical Nurse (LPNA) PCN 1750938 ", city="Miramichi Area"):
    return {"JOB_POSTING_ID": str(number), "JOB_POSTING_NM": title, "CITY_NM": city, "XS_PROVINCE_STATE_SHORT_NM": "NB",
            "XS_JOB_POSTING_CATEGORY_NM": [{"JOB_CATEGORY_NM": "_Licensed Practical Nurse"}],
            "XS_JOB_POSTING_TYPE_NM": [{"JOB_TYPE_NM": "Temporary Full Time"}]}


def row(**kw):
    return itacit.row(SITE, listed(**kw))


class ITacit(unittest.TestCase):
    def test_a_row(self):
        r = row()
        self.assertEqual((r["title"], r["location"], r["category"], r["employment_status"]),
                         ("Licensed Practical Nurse (LPNA)", "Miramichi, NB", "Licensed Practical Nurse", "Temporary Full Time"))
        self.assertEqual(r["posting_url"], "https://horizonnb.itacit.com/itacit-career-ui/postings/222179?CLIENT=7&SID=3&LANGUAGE=en")

    def test_titles(self):
        self.assertEqual(row(title="Registered Nurse PCN 100, 200 & 300")["title"], "Registered Nurse")
        self.assertEqual(row(title="Miramichi")["title"], "Miramichi")
        self.assertEqual(row(title="Cook", city=None)["location"], "NB")
        self.assertEqual(row(title="Cook", city="Upper River Valley Area - Perth")["location"], "Perth, NB")

    def test_pay(self):
        self.assertEqual(itacit._pay({"SALARY_RANGE_LOW_TX": "30.10", "SALARY_RANGE_HIGH_TX": "$36.50", "SALARY_TYPE_ID": "H"}), "$30.10 to $36.50 an hour")
        self.assertEqual(itacit._pay({"SALARY_DETAIL_TX": "As per the agreement"}), "As per the agreement")
        self.assertEqual(itacit._pay({"SALARY_RANGE_LOW_TX": "28", "SALARY_DETAIL_TX": "(Pay Band 8)"}), "$28 (Pay Band 8)")
        self.assertIsNone(itacit._pay({}))

    def test_a_changed_site_is_reported(self):
        for body in (b"<html>", b"[]", b'{"error": 1}', b'{"data": [{"JOB_POSTING_ID": "1"}]}'):
            with self.subTest(body), self.assertRaises(itacit.ParseError):
                itacit.parse_list(body, SITE)

    def run_it(self, jobs, count=None, page=2):
        asked = []

        def fetch(url, **kw):
            asked.append(url)
            if "/job?" in url:
                start = int(url.split("START=")[1].split("&")[0])
                body = {"count": len(jobs) if count is None else count, "data": jobs[start:start + page]}
            else:
                body = {"JOB_POSTING_ID": "1", "JOB_POSTING_DESC_TX": "<p>Cares for patients.</p>" * 10, "DEADLINE_DTT": "2027-01-05T23:59:00-04:00",
                        "POSTED_DT": "24 Dec 2026"}
            return SimpleNamespace(body=json.dumps(body).encode(), sha256="x")
        with tempfile.TemporaryDirectory() as d:
            return itacit.fetch_source(SITE, Path(d), fetch_fn=fetch, robots_fn=lambda u: True, sleep=lambda s: None), asked

    def test_every_page_of_the_list_is_read(self):
        done, asked = self.run_it([listed(n) for n in range(1, 6)])
        self.assertEqual((done.status, len(done.postings), sum("/job?" in u for u in asked)), ("ok", 5, 3))
        self.assertEqual({(p["structured"]["posted_date"], p["structured"]["closing_date"]) for p in done.postings}, {("2026-12-24", "2027-01-05")})
        self.assertIn("The list showed 5 of the 9 jobs", self.run_it([listed(n) for n in range(1, 6)], count=9)[0].message)
        self.assertEqual(self.run_it([])[0].status, "no_postings_found")


if __name__ == "__main__":
    unittest.main()
