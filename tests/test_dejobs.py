"""Stantec (stantec.jobs, made by DirectEmployers): one data file per address, one job in many towns (samples of 2026-12-22,
texts shortened)."""
import json
import tempfile
import unittest
from pathlib import Path

from pipeline.fetch import Fetched, FetchError
from pipeline.sources import dejobs as d
from pipeline.storage import read_json

FILES = json.loads((Path(__file__).parent / "fixtures" / "dejobs_stantec.json").read_text(encoding="utf-8"))
ALBERTA, BC, BURNABY = "42A8DF50E15E4F4E8B4C53CF1D76DF2C", "03495CD371494C5DB042E71C82DDC333", "0CF613D1C7064129AB26636C49C7895E"
FRENCH, CALGARY = "3F18DB8E58094CF4AAF82D6057F3E893", "72989C81DD0C463C855A49404AFBD675"
SITE = "https://stantec.jobs"
SRC = {"id": "stantec", "company": "Stantec", "url": SITE + "/", "sitemap_url": SITE + "/sitemaps/index.xml", "job_path": "/job/",
       "job_pattern": r"^https://stantec\.jobs/[^/]*-(ab|bc|qc|can)/", "data_folder": "stantec-jobs", "refresh_hours": 336}
GEO = "geotechnical-engineering-professional-cold-regions-and-permafrost"
ADDRESS = {ALBERTA: f"alberta-ab/{GEO}", BC: f"british-columbia-can/{GEO}", BURNABY: f"burnaby-bc/{GEO}",
           FRENCH: "alma-qc/chargee-de-projet", CALGARY: "calgary-ab/ac-mitigation-engineer"}


class Stantec(unittest.TestCase):
    def job(self, guid, **changes):
        return d.parse_job(json.dumps({**FILES[guid], **changes}).encode())

    def test_one_data_file(self):
        got = self.job(CALGARY)
        self.assertEqual((got["title"], got["location"], got["requisition"], got["posted_date"], got["language"]),
                         ("AC Mitigation Engineer", "Calgary, AB; Markham, ON", "1007319", "2026-08-24", "en"))
        self.assertIn("$78,900.00 - $114,400.00 Annually", got["salary_text"])
        self.assertEqual(got["employment_status"], "Regular, Full time")
        french = self.job(FRENCH)
        self.assertEqual((french["language"], french["location"]), ("fr", "Chicoutimi, QC; Alma, QC"))
        self.assertNotIn("#", french["text"])

    def test_places(self):
        self.assertEqual(self.job(ALBERTA)["location"], "Burnaby, BC; AB")      # "Canada | AB | Alberta" is the whole province
        self.assertEqual(self.job(BC)["location"], "Burnaby, BC; BC")
        self.assertEqual(d.place("QC", "Quebec"), "Quebec, QC")                  # but this is Québec City
        self.assertEqual(d.places("Other Locations: Canada | ON | Toronto; United States | NY | New York"), ["Toronto, ON"])

    def test_what_is_refused(self):
        with self.assertRaises(d.Elsewhere):
            self.job(CALGARY, country_short="USA")
        for body in (b"<html>", b"[]", b"{}"):
            with self.assertRaises(d.ParseError):
                d.parse_job(body)

    def run_it(self, tmp, guids, **changes):
        """One run with these addresses in the sitemap: (result, the data files that were asked for)."""
        asked = []

        def fetch(url, **kw):
            if url == SRC["sitemap_url"]:
                body = "<urlset>" + "".join(f"<url><loc>{SITE}/{ADDRESS[g]}/{g}/job/</loc></url>" for g in guids) + "</urlset>"
                return Fetched(url, url, 200, "text/xml", body.encode(), "sha", "2026-12-22T12:00:00+00:00")
            guid = url.rsplit("/", 1)[1].removesuffix(".json")
            self.assertEqual(url, f"https://microsites.dejobs.org/stantec-jobs/data/{guid}.json")
            asked.append(guid)
            if guid in changes.get("gone", ()):
                raise FetchError("HTTP 404")
            return Fetched(url, url, 200, "application/json", json.dumps(FILES[guid]).encode(), "sha", "2026-12-22T12:00:00+00:00")
        got = d.fetch_source({**SRC, "max_pages_per_run": changes.get("cap", 100)}, tmp, fetch_fn=fetch,
                             robots_fn=lambda u: True, sleep=lambda s: None)
        return got, asked

    def shown(self, tmp):
        return {p["structured"]["requisition"]: p for p in read_json(Path(tmp) / "raw" / "stantec" / "postings.json")["postings"]
                if p["listed_now"]}

    def test_one_job_with_all_its_towns(self):
        everything = [ALBERTA, BC, BURNABY, FRENCH, CALGARY]
        with tempfile.TemporaryDirectory() as tmp:
            got, asked = self.run_it(tmp, everything, cap=3)
            self.assertEqual((got.status, asked), ("ok", [ALBERTA, FRENCH, CALGARY]))       # one address of each title first
            self.assertEqual(set(self.shown(tmp)), {"1004861", "1003924", "1007319"})
            got, asked = self.run_it(tmp, everything, cap=3)
            self.assertEqual(asked, [BC, BURNABY])
            geo = self.shown(tmp)["1004861"]
            self.assertEqual(len(self.shown(tmp)), 3)
            self.assertEqual(geo["structured"]["location"], "Burnaby, BC; AB; BC")
            self.assertIn("2 copies for other towns", got.message)
            self.assertEqual(self.run_it(tmp, everything)[1], [])                            # nothing is read twice
            # the address that is shown goes: another one of the same job takes its place, and only one is shown
            self.run_it(tmp, [BC, BURNABY, FRENCH, CALGARY])
            self.assertEqual(self.shown(tmp)["1004861"]["structured"]["location"], "Burnaby, BC; BC")
            self.assertEqual(len(self.shown(tmp)), 3)

    def test_an_unreadable_file_is_not_shown_and_is_tried_again(self):
        with tempfile.TemporaryDirectory() as tmp:
            got, _ = self.run_it(tmp, [FRENCH, CALGARY], gone=[CALGARY])
            self.assertEqual((got.status, set(self.shown(tmp))), ("ok", {"1003924"}))
            self.assertEqual(self.run_it(tmp, [FRENCH, CALGARY])[1], [CALGARY])


if __name__ == "__main__":
    unittest.main()
