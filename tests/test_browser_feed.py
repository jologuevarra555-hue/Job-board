"""Offline WD3 feed tests. No employer or GitHub calls."""
import json
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from pipeline.browser_feed import SCHEMA, admitted, merge_browser_jobs
from pipeline.validate import validate_job


NOW = datetime(2026, 12, 17, 21, 0, tzinfo=timezone.utc)
TODAY = NOW.date()
AT = "2026-12-17T20:00:00Z"
HOST = "cibc.wd3.myworkdayjobs.com"
SRC = dict(id="cibc", company="CIBC", adapter="workday", enabled=True, host=HOST, site="search",
           url=f"https://{HOST}/search", official_domain="cibc.com")
SOURCES = {"cibc": SRC}
URL = f"https://{HOST}/en-US/search/job/Edmonton-AB/Account-Manager_2625983-1"


def record(**kwargs):
    row = dict(source="cibc", id="2625983", url=URL, title="Account Manager", location="Edmonton, AB",
               observed=AT, details=dict(id="2625983", apply=True, at=AT, ends=["2027-01-10"]))
    row.update(kwargs)
    return row


def accept(rows, sources=SOURCES):
    return admitted(rows, sources, TODAY, NOW)


class BrowserFeedTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "pipeline" / "browser_jobs.json"
        self.path.parent.mkdir()

    def merge(self, jobs):
        return merge_browser_jobs(self.root, jobs, SOURCES, TODAY, NOW)

    def write(self, *rows):
        self.path.write_text(json.dumps({"schema": SCHEMA, "records": rows}), encoding="utf-8")

    def test_public_metadata_only(self):
        raw = record(private="secret", description="private raw content", company="Untrusted",
                     application_url="https://untrusted.example/", cookie="sensitive")
        raw["details"]["html"] = "<script>bad</script>"
        self.assertEqual(accept([raw]), [record()])
        self.write(raw)
        merged = self.merge([])
        self.assertEqual(len(merged), 1)
        job = merged[0]
        self.assertFalse(validate_job(job))
        self.assertEqual((job["company"], job["posting_url"], job["closing_date"]), ("CIBC", URL, "2027-01-10"))
        self.assertIsNone(job["description"])
        self.assertIsNone(job["application_url"])
        self.assertNotIn("private", str(job))

    def test_closed_and_existing_jobs_win_even_when_url_changes(self):
        self.write(record())
        old = {"source_id": "cibc", "listed_now": False, "source_job_id": "End Date: January 10, 2027",
               "job_key": URL.replace("/en-US/", "/fr-CA/").replace("Account-Manager", "New-Title")[:-2]}
        self.assertEqual(self.merge([old]), [old])
        other = dict(old, job_key="unknown", posting_url=URL+"?tracking=test")
        self.assertEqual(self.merge([other]), [other])
        saved = dict(old, listed_now=True, source_job_id="2625983", job_key=None)
        self.assertEqual(self.merge([saved]), [saved])
        self.assertEqual(len(self.merge([dict(old, source_id="different")])), 2)
        already = self.merge([])
        self.assertEqual(self.merge(already), already)

    def test_duplicate_locales_and_distinct_requisitions(self):
        localized = record(url=URL.replace("/en-US/", "/"))
        another = record(id="2625984", url=URL.replace("2625983", "2625984"))
        another["details"]["id"] = "2625984"
        self.assertEqual(len(accept([record(), localized, another])), 2)
        self.assertFalse(accept([record(), record(title="Different role")]))
        later = record()
        later["details"]["ends"] = ["2027-02-03"]
        self.assertFalse(accept([record(), later]))

    def test_wrong_job_or_domain(self):
        for bad in [URL+"/apply", URL+"?session=secret", URL+"#fragment", URL.replace("cibc", "other"),
                    URL.replace("search", "different"), URL.replace("2625983", "2625986"),
                    URL.replace("https:", "http:"), URL.replace("/job/", "/job/../"),
                    URL.replace("Edmonton", "%2F"), URL.replace("Edmonton", "%252F"),
                    URL.replace(HOST, HOST+"@example.org"), URL.replace("/job/", "/apply/")]:
            with self.subTest(url=bad):
                self.assertFalse(accept([record(url=bad)]))
        for diff in [dict(enabled=False), dict(adapter="other"), dict(official_domain=""),
                     dict(site="secret"), dict(url="https://example.org/search")]:
            self.assertFalse(accept([record()], {"cibc": {**SRC, **diff}}))
        other = HOST.replace("wd3", "wd10")
        self.assertFalse(accept([record(url=URL.replace(HOST, other))],
                                {"cibc": dict(SRC, host=other, url=f"https://{other}/search")}))

    def test_time_windows_dates_and_missing_apply(self):
        for invalid in [(NOW-timedelta(hours=24)).isoformat(), (NOW+timedelta(seconds=1)).isoformat(),
                        "2026-12-17T20:00:00", "bad", None]:
            self.assertFalse(accept([record(observed=invalid)]))
            self.assertFalse(accept([record(details=dict(record()["details"], at=invalid))]))
        for patch in [dict(apply=False), dict(apply=1), dict(id="other"), dict(ends=[]),
                      dict(ends=["2026-12-16"]), dict(ends=["2026-12-17"]), dict(ends=["2027-02-31"]),
                      dict(ends=["2027-01-10", "2027-01-11"]), dict(location="Vancouver, BC")]:
            self.assertFalse(accept([record(details=dict(record()["details"], **patch))]))
        self.assertFalse(accept([record(ends=["2027-01-11"])]))
        self.assertEqual(len(accept([record(observed="2026-12-17T10:00:00-07:00")])), 1)

    def test_untrusted_fields_and_nonjobs(self):
        for title in ["Talent Pool", "Recruitment event", "Hiring Event", "Committee", "Instructor (Evergreen)",
                      "<svg onload=alert(1)>", "Apply via Telegram", "apply@private.example", "No Interview Required",
                      "https://other.test", "Earn $500 a day", "Title pending", "=function()"]:
            with self.subTest(title=title):
                self.assertFalse(accept([record(title=title)]))
        for flag in ("event", "special", "closed", "changed", "flags", "removed_by_site"):
            self.assertFalse(accept([record(**{flag: True})]))
        for location in ["3 Locations", "Columbus, OH", "Ontario, CA", "US-TX-Houston", ""]:
            self.assertFalse(accept([record(location=location)]))
        for location in ["CA-AB-Calgary", "CA-NL-St. John's", "Edmonton, Alberta", "North York, ON, CAN",
                         "Montréal, QC", "ENMAX Place, Calgary, AB", "Winnipeg, MB • Edmonton, AB"]:
            self.assertEqual(len(accept([record(location=location)])), 1)

    def test_bad_file_or_row_keeps_existing_jobs(self):
        original = [{"source_id": "unrelated"}]
        self.assertEqual(self.merge(original), original)
        for bad in ["", "not JSON", "[]", '{"schema":"wrong"}', '{"schema":"wd3-browser-v1","records":42}']:
            self.path.write_text(bad, encoding="utf-8")
            self.assertEqual(self.merge(original), original)
        self.write(None, 13, {}, record(details=None), record(title=["invalid"]), record(details={"id": []}),
                   record(url=123), record(source=[]), record())
        self.assertEqual(len(self.merge(original)), 2)
        self.assertEqual(original, [{"source_id": "unrelated"}])


if __name__ == "__main__":
    unittest.main()
