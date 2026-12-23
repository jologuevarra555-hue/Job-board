"""Stage 2 tests.

The text samples below are short excerpts of REAL postings from the same employer (older postings found
online, so their wording is real). They are NOT your current PDFs: how well extraction works on those is
what `python -m pipeline.cli report` tells you. The raw-record tests use small hand-made records."""
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline import storage
from pipeline.extract import extract_fields, find_date
from pipeline.normalize import normalize_all
from pipeline.validate import validate_job

# Labels run together on one line (as some extractors produce them).
RUN_TOGETHER = (
    "Vancouver Police DepartmentForensic Video AnalystCOMPETITION: #24148-50072021TITLE: Forensic Video Analyst"
    "Classification: Forensic Video AnalystDEPARTMENT: Vancouver Police DepartmentDIVISION: Investigation"
    "SECTION: Forensic Services, Forensic Video UnitSTATUS: Regular Full-TimeHOURS OF WORK: Tuesday to Friday, "
    "0700-1600SALARY: Pay Grade 23 - $40.34 to $47.62 per hourCOMP. END DATE: Thursday, November 28, 2024 "
    "?NOT JUST A JOB . . .\n\nSome body text. Relocation: not offered.")

# Labels lost, pay shown as two grades, competition number with spaces.
NO_LABELS = (
    "COMPETITION: #2022 - 220722 \n \nTITLE:   Crime Analyst or Senior \nCrime Analyst \n \n"
    "Classification: Crime Analyst or Senior \nCrime Analyst \n \nDEPARTMENT: Vancouver Police \nDepartment \n \n"
    "DIVISION: Investigation\n\nat time of posting\n\n"
    "Crime Analyst Pay Grade 28\u2013 $45.68 - $53.97 per hour\n    Crime Analyst Pay Grade 26\u2013 $41.98 - $49.61 per hour\n\n"
    "Each application should include a completed Analyst Competition Application Package\n\n"
    "to vpd.civilian.jobs@vpd.ca by 4:30 p.m.\n\nmailto:vpd.civilian.jobs@vpd.ca?subject=Competition%20Number%20")

# Only a SECTION line and the apply instruction survived.
SPARSE = ("FORENSIC VIDEO ANALYST\n\nSECTION: Forensic Services, Forensic Video Unit\n\n"
          "Responsible for supporting VPD members.\n\n"
          "Applicants should submit a resume via email to vpd.civilian.jobs@vpd.ca by 4:30 p.m.\n\n"
          "mailto:vpd.civilian.jobs@vpd.ca?subject=Competition%20Number%20\n\nforensic-video-analyst-01")


class Fields(unittest.TestCase):
    def test_run_together_labels(self):
        f, by = extract_fields(RUN_TOGETHER)
        self.assertEqual(f["source_job_id"], "24148-50072021")
        self.assertEqual(f["employment_status"], "Regular Full-Time")
        self.assertEqual(f["division"], "Investigation")
        self.assertEqual(f["unit"], "Forensic Services, Forensic Video Unit")
        self.assertEqual(f["salary_text"], "Pay Grade 23 - $40.34 to $47.62 per hour")
        self.assertEqual(f["closing_date"], "2024-11-28")
        self.assertIsNone(f["document_location"])          # "Relocation:" is not a location label
        self.assertEqual(by["salary_text"], "label")

    def test_unlabelled_pay_and_spaced_competition_number(self):
        f, by = extract_fields(NO_LABELS)
        self.assertEqual(f["source_job_id"], "2022-220722")
        self.assertEqual(f["salary_text"],
                         "Crime Analyst Pay Grade 28\u2013 $45.68 - $53.97 per hour; "
                         "Crime Analyst Pay Grade 26\u2013 $41.98 - $49.61 per hour")
        self.assertEqual(by["salary_text"], "pattern")
        self.assertEqual(f["application_email"], "vpd.civilian.jobs@vpd.ca")
        self.assertIsNone(f["closing_date"])               # "by 4:30 p.m." names no date

    def test_sparse_posting_leaves_unknowns_empty(self):
        f, _ = extract_fields(SPARSE)
        self.assertEqual(f["unit"], "Forensic Services, Forensic Video Unit")
        self.assertEqual(f["application_email"], "vpd.civilian.jobs@vpd.ca")
        for k in ("source_job_id", "salary_text", "closing_date", "closing_date_text", "employment_status"):
            self.assertIsNone(f[k], k)

    def test_a_date_after_until_filled_is_not_the_deadline(self):
        for text, said in (("Closing Date: Until Filled\nVacancy Date: Immediately - August 18, 2027", "Until filled"),
                           ("Deadline: Open until filled. Interviews start on November 23, 2026.", "Open until filled"),
                           ("Closing date: Open until a suitable candidate is found\nPosition end date: August 31, 2027",
                            "Open until a suitable candidate is found")):
            f, _ = extract_fields(text)
            self.assertEqual((f["closing_date"], f["closing_date_text"]), (None, said))
        f, _ = extract_fields("Closing Date: January 5, 2027\nOpen until filled")
        self.assertEqual(f["closing_date"], "2027-01-05")

    def test_closing_date_variants(self):
        sub = "Applicants should submit a resume via email to hr@example.ca by 4:30 p.m. on "
        self.assertEqual(extract_fields(sub + "Friday, October 31, 2026.")[0]["closing_date"], "2026-10-31")
        self.assertEqual(extract_fields("Closing on: Jan 29, 2027\nDownload the PDF")[0]["closing_date"], "2027-01-29")     # WP Job Openings
        f, by = extract_fields(sub + "Friday, October 31.")        # no year: never guessed
        self.assertEqual((f["closing_date"], f["closing_date_text"]), (None, "October 31"))
        f, _ = extract_fields("Posting closing date: Open Until Filled\n\nBody")
        self.assertEqual((f["closing_date"], f["closing_date_text"]), (None, "Open until filled"))
        self.assertEqual(find_date("Closes 5 Nov. 2026")[0], "2026-11-05")
        self.assertEqual(find_date("closes 2026-02-31")[0], None)   # impossible date rejected

    def test_empty_text(self):
        f, by = extract_fields(None)
        self.assertTrue(all(v is None for v in f.values()))
        self.assertEqual(by, {})


def raw_post(title, url, text, **kw):
    return {"canonical_url": url, "source_job_id": None, "title": title, "section": "Permanent",
            "company": "Test Dept", "posting_url": url, "listing_url": "https://example.ca/careers/",
            "application_url": None, "first_seen": "2026-10-01T00:00:00+00:00", "last_seen": "2026-10-13T00:00:00+00:00",
            "listed_now": True, "document_text": text, "document_sha256": "x", "document_pages": 1,
            "document_fetched_at": "2026-10-13T00:00:00+00:00", "retrieval_error": None, **kw}


SOURCE = {"id": "t", "company": "Test Dept", "adapter": "vpd_civilian", "url": "https://example.ca/careers/",
          "default_location": "Vancouver, BC"}


class Normalize(unittest.TestCase):
    def setup(self, d, posts):
        raw = Path(d) / "raw" / "t" / "postings.json"
        raw.parent.mkdir(parents=True)
        raw.write_text(json.dumps({"source_id": "t", "retrieved_at": "2026-10-13T00:00:00+00:00", "postings": posts}))
        return raw

    def posts(self):
        return [raw_post("Forensic Video Analyst I", "https://example.ca/a.pdf", RUN_TOGETHER),
                raw_post("Crime Analyst", "https://example.ca/b.pdf", NO_LABELS),
                raw_post("Scanned Posting", "https://example.ca/c.pdf", None, retrieval_error="PDF has no extractable text")]

    def load(self, d):
        return storage.read_jobs(Path(d) / "normalized" / "jobs.json")["jobs"]

    def test_an_accent_written_as_a_code_is_shown_as_the_letter(self):
        """AtkinsRéalis, 2026-12-23: 194 titles stood on the board as "Ing&#233;nieur(e)"."""
        with tempfile.TemporaryDirectory() as d:
            self.setup(d, [raw_post("Ing&#233;nieur(e) &amp; analyste", "https://example.ca/a.pdf", NO_LABELS)])
            normalize_all(d, [SOURCE])
            self.assertEqual([j["title"] for j in self.load(d)], ["Ingénieur(e) & analyste"])

    def test_records_are_valid_and_honest(self):
        with tempfile.TemporaryDirectory() as d:
            self.setup(d, self.posts())
            res = normalize_all(d, [SOURCE])
            self.assertEqual((res.total, res.rejected, res.problems), (3, [], []))
            a, b, c = self.load(d)
            for j in (a, b, c):
                self.assertEqual(validate_job(j), [], j["title"])
            self.assertEqual(a["source_job_id"], "24148-50072021")
            self.assertEqual((a["location"], a["location_basis"]), ("Vancouver, BC", "source_config"))
            self.assertEqual(a["text_hash"], hashlib.sha256(RUN_TOGETHER.encode()).hexdigest())
            self.assertEqual(a["gaps"], ["application_email"])
            self.assertEqual(c["description"], None)                       # nothing invented for the scan
            self.assertIn("no_document_text", c["warnings"])
            self.assertIn("salary_text", c["gaps"])
            self.assertEqual(c["posting_url"], "https://example.ca/c.pdf")  # URL comes from the fetched source

    def test_repeat_runs_change_nothing_and_raw_is_untouched(self):
        with tempfile.TemporaryDirectory() as d:
            raw = self.setup(d, self.posts())
            raw_before = raw.read_bytes()
            self.assertTrue(normalize_all(d, [SOURCE]).wrote)
            out = Path(d) / "normalized" / "jobs.json"
            first = out.read_bytes()
            res = normalize_all(d, [SOURCE])
            self.assertFalse(res.wrote)
            self.assertEqual(out.read_bytes(), first)
            self.assertEqual(raw.read_bytes(), raw_before)

    def test_unreadable_raw_file_keeps_previous_records(self):
        with tempfile.TemporaryDirectory() as d:
            raw = self.setup(d, self.posts())
            normalize_all(d, [SOURCE])
            out = Path(d) / "normalized" / "jobs.json"
            before = out.read_bytes()
            raw.write_text("{ this is damaged")
            res = normalize_all(d, [SOURCE])
            self.assertEqual(len(res.problems), 1)
            self.assertEqual(out.read_bytes(), before)

    def test_invalid_record_is_rejected_and_older_version_kept(self):
        with tempfile.TemporaryDirectory() as d:
            self.setup(d, self.posts())
            normalize_all(d, [SOURCE])
            bad = self.posts()
            bad[0]["title"] = "   "
            self.setup_overwrite(d, bad)
            res = normalize_all(d, [SOURCE])
            self.assertEqual(len(res.rejected), 1)
            self.assertEqual(len(self.load(d)), 3)
            self.assertEqual(self.load(d)[0]["title"], "Forensic Video Analyst I")

    def setup_overwrite(self, d, posts):
        (Path(d) / "raw" / "t" / "postings.json").write_text(
            json.dumps({"source_id": "t", "retrieved_at": "2026-10-13T00:00:00+00:00", "postings": posts}))

    def test_duplicate_competition_number_is_flagged_not_merged(self):
        with tempfile.TemporaryDirectory() as d:
            self.setup(d, [raw_post("One", "https://example.ca/1.pdf", RUN_TOGETHER),
                           raw_post("Two", "https://example.ca/2.pdf", RUN_TOGETHER)])
            normalize_all(d, [SOURCE])
            jobs = self.load(d)
            self.assertEqual(len(jobs), 2)
            self.assertTrue(all("same_source_job_id_as_another_posting" in j["warnings"] for j in jobs))

    def test_validator_catches_bad_shapes(self):
        with tempfile.TemporaryDirectory() as d:
            self.setup(d, self.posts()[:1])
            normalize_all(d, [SOURCE])
            good = self.load(d)[0]
        for change, fragment in (({"closing_date": "2026-13-45"}, "closing_date"),
                                 ({"posting_url": "ftp://x"}, "web address"),
                                 ({"application_email": "nobody"}, "email"),
                                 ({"salary_text": ""}, "salary_text"),
                                 ({"description": "edited"}, "text_hash")):
            errs = validate_job({**good, **change})
            self.assertTrue(any(fragment in e for e in errs), (change, errs))


if __name__ == "__main__":
    unittest.main(verbosity=2)
