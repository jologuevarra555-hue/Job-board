"""Regression tests for two problems found in the real data:
  1. Forensic Video Analyst I: the pay field swallowed "COMPETITION END DATE: Thursday, October 8, 2026,"
     and closing_date stayed empty.
  2. Clerk Reviewer: employment status swallowed the DURATION paragraph.

HONEST NOTE: these inputs are rebuilt from the label names, order and wording quoted in that report, because the
saved raw files live in your Codespace, not here. Pay grades and the DURATION wording are illustrative. To add the
true excerpts, run `python -m pipeline.cli show vpd-civilian "forensic"` and paste the output to me."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline.extract import check_fields, extract_fields, scan_labels
from pipeline.normalize import build_job, normalize_all

HEADER = ("TITLE: Forensic Video Analyst I\nDIVISION: Investigation\n"
          "SECTION: Forensic Services, Forensic Video Unit\nSTATUS: Regular Full-Time\n"
          "HOURS OF WORK: Tuesday to Friday, 0700-1600\nSALARY: Pay Grade 23 - $40.34 to $47.62 per hour\n")

FVA_LINES = HEADER + "COMPETITION END DATE: Thursday, October 8, 2026,\nNOT JUST A JOB . . .\n\nBody text."
FVA_WRAPPED_LABEL = HEADER + "COMPETITION END\nDATE: Thursday,\nOctober 8, 2026,\nNOT JUST A JOB . . .\n\nBody text."
FVA_ONE_LINE = HEADER.replace("\n", "") + "COMPETITION END DATE: Thursday, October 8, 2026, NOT JUST A JOB . . .\n\nBody."

CLERK_PARAGRAPH = ("TITLE: Clerk Reviewer\nSTATUS: Temporary Full-Time\n"
                   "DURATION: Approximately six months, with the possibility of extension depending on\n"
                   "operational requirements and funding.\nSALARY: Pay Grade 12 - $30.00 to $35.00 per hour\n\nBody.")
CLERK_ONE_LINE = "STATUS: Temporary Part-Time DURATION: Up to 12 months SALARY: $30.00 per hour\n\nBody."


class ReportedBugs(unittest.TestCase):
    def check_fva(self, text):
        f, by = extract_fields(text)
        self.assertEqual(f["salary_text"], "Pay Grade 23 - $40.34 to $47.62 per hour")
        self.assertEqual(f["closing_date"], "2026-10-08")
        self.assertEqual(f["employment_status"], "Regular Full-Time")
        self.assertEqual(f["unit"], "Forensic Services, Forensic Video Unit")
        self.assertEqual(by["closing_date"], "label")
        self.assertEqual(check_fields(f), [])

    def test_competition_end_date_is_its_own_field(self):
        self.check_fva(FVA_LINES)

    def test_label_wrapped_over_lines(self):
        self.check_fva(FVA_WRAPPED_LABEL)

    def test_everything_run_together(self):
        self.check_fva(FVA_ONE_LINE)

    def test_duration_paragraph_stays_out_of_status(self):
        f, _ = extract_fields(CLERK_PARAGRAPH)
        self.assertEqual(f["employment_status"], "Temporary Full-Time")
        self.assertEqual(f["salary_text"], "Pay Grade 12 - $30.00 to $35.00 per hour")
        self.assertEqual(check_fields(f), [])
        f, _ = extract_fields(CLERK_ONE_LINE)
        self.assertEqual(f["employment_status"], "Temporary Part-Time")
        self.assertEqual(f["salary_text"], "$30.00 per hour")


class SimilarProblems(unittest.TestCase):
    def test_unknown_all_caps_label_is_a_boundary(self):
        f, _ = extract_fields("STATUS: Regular Full-Time SHIFT: Days and evenings\nSALARY: $40.00 per hour\n\nBody")
        self.assertEqual(f["employment_status"], "Regular Full-Time")
        self.assertEqual(f["salary_text"], "$40.00 per hour")

    def test_trailing_capitals_in_a_value_are_not_taken_for_a_label(self):
        f, _ = extract_fields("STATUS: Regular FT HOURS OF WORK: Mon to Fri\n\nBody")
        self.assertEqual(f["employment_status"], "Regular FT")

    def test_pay_range_wrapped_over_a_line_break_without_a_label(self):
        for benefit in ("Benefits, including $750 per practitioner and $2,000 annually in mental health services.",
                        "In addition, the incumbent will receive the Bilingualism Bonus of $800 per year."):
            self.assertIsNone(extract_fields(benefit)[0]["salary_text"])
            f, _ = extract_fields("Wage range: $33.92 to $41.70 per hour\n\n" + benefit)
            self.assertEqual(f["salary_text"], "Wage range: $33.92 to $41.70 per hour")
        line = "Salary: $86,348 to $106,671 - entitled to an education allowance of $3,850 per year."
        self.assertIn("$86,348", extract_fields(line)[0]["salary_text"])
        f, by = extract_fields("Pay Grade 23: $40.34 to\n$47.62 per hour\n\nat time of posting\n\nBody")
        self.assertEqual(f["salary_text"], "Pay Grade 23: $40.34 to $47.62 per hour")
        self.assertEqual(by["salary_text"], "pattern")

    def test_scan_labels_reports_known_and_other(self):
        items = scan_labels("DURATION: 6 months SHIFT: Days\n\nBody")
        self.assertEqual([(i["key"], i["known"]) for i in items], [("DURATION", True), ("SHIFT", False)])

    def test_self_check_flags_contaminated_values(self):
        bad = {"salary_text": "Pay Grade 23 per hour COMPETITION END DATE: Thursday, October 8, 2026,"}
        self.assertEqual(check_fields(bad), ["salary_text"])
        self.assertEqual(check_fields({"employment_status": "x" * 130}), ["employment_status"])
        self.assertEqual(check_fields({"salary_text": "Pay Grade 23 - $40.34 to $47.62 per hour"}), [])


def raw(title, url, text):
    return {"canonical_url": url, "source_job_id": None, "title": title, "section": "Permanent", "company": "T",
            "posting_url": url, "listing_url": "https://example.ca/c/", "application_url": None,
            "first_seen": "2026-10-01T00:00:00+00:00", "last_seen": "2026-10-13T00:00:00+00:00", "listed_now": True,
            "document_text": text, "document_sha256": "x", "document_pages": 1,
            "document_fetched_at": "2026-10-13T00:00:00+00:00", "retrieval_error": None}


class ThroughNormalize(unittest.TestCase):
    def test_mixed_batch_has_no_contaminated_fields(self):
        posts = [raw("A", "https://e.ca/a.pdf", FVA_LINES), raw("B", "https://e.ca/b.pdf", FVA_WRAPPED_LABEL),
                 raw("C", "https://e.ca/c.pdf", FVA_ONE_LINE), raw("D", "https://e.ca/d.pdf", CLERK_PARAGRAPH),
                 raw("E", "https://e.ca/e.pdf", CLERK_ONE_LINE)]
        src = {"id": "t", "company": "T", "adapter": "vpd_civilian", "url": "https://e.ca/c/"}
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "raw" / "t" / "postings.json"
            p.parent.mkdir(parents=True)
            p.write_text(json.dumps({"source_id": "t", "retrieved_at": "2026-10-13T00:00:00+00:00", "postings": posts}))
            before = p.read_bytes()
            self.assertEqual(normalize_all(d, [src]).rejected, [])
            jobs = json.loads((Path(d) / "normalized" / "jobs.json").read_text())["jobs"]
            self.assertEqual(p.read_bytes(), before)                       # raw data untouched
        self.assertEqual([j["closing_date"] for j in jobs[:3]], ["2026-10-08"] * 3)
        self.assertEqual([j["employment_status"] for j in jobs],
                         ["Regular Full-Time"] * 3 + ["Temporary Full-Time", "Temporary Part-Time"])
        self.assertFalse([w for j in jobs for w in j["warnings"] if w.startswith("check_")])

    def test_several_places_named_on_the_page_are_the_jobs_place(self):
        """National Bank's list says "3 possible locations"; the job's page, saved as "work_address", names them."""
        def place(location, address):
            p = raw("Manager", "https://e.ca/1", "Manage.")
            p["structured"] = {"location": location, "work_address": address}
            return build_job(p, {"id": "t", "company": "T"}, {})["location"]
        self.assertEqual(place("3 possible locations", "Abbotsford, Langley, Surrey"), "Abbotsford, Langley, Surrey")
        self.assertEqual(place("Laval", "1 Main St"), "Laval")
        self.assertEqual(place("2 possible locations", None), "2 possible locations")

    def test_a_deadline_with_last_years_number_does_not_hide_the_job(self):
        def closing(posted, closes):
            p = raw("Clerk", "https://e.ca/1", "Clerk. Closing Date: " + closes)
            p["structured"] = {"posted_date": posted, "closing_date": closes, "closing_date_text": closes + " (as posted)"}
            j = build_job(p, {"id": "t", "company": "T"}, {})
            return j["closing_date"], j["closing_date_text"]
        self.assertEqual(closing("2026-12-17", "2026-01-04"), (None, "2026-01-04 (as posted)"))      # Government of Alberta
        self.assertEqual(closing("2026-12-17", "2027-01-04")[0], "2027-01-04")
        self.assertEqual(closing("2026-12-17", "2026-12-10")[0], "2026-12-10")                       # posted again: really over
        self.assertEqual(closing(None, "2026-01-04")[0], "2026-01-04")
        self.assertEqual(closing("2026-09-21", "2126-09-21"), (None, None))                    # Accor: 100 years = no deadline
        self.assertEqual(closing(None, "2126-09-21"), (None, None))
        self.assertEqual(closing(None, "2030-12-29")[0], "2030-12-29")                          # a GC Jobs inventory


class FrenchDeadline(unittest.TestCase):
    """2026-12-29: 257 saved jobs named their last day only in French, and the board did not show it; 90 of them were over."""

    def job(self, text, first_seen="2026-12-25", posted=None):
        p = raw("Cuisinier", "https://e.ca/1", text)
        p.update(first_seen=first_seen, structured={"posted_date": posted, "closing_date": None, "closing_date_text": None})
        j = build_job(p, {"id": "t", "company": "T"}, {})
        return j["closing_date"], j["closing_date_text"]

    def test_the_last_day_is_read(self):
        for text, day, said in (
                ("Date limite pour postuler : 8 janvier 2027\nEntrée en poste : 29 janvier 2027", "2027-01-08", "8 janvier 2027"),
                ("Date limite :\n1er février 2027", "2027-02-01", "1er février 2027"),
                ("Faites parvenir votre CV à rh@org.ca au plus tard le vendredi 15 janvier 2027.", "2027-01-15", "15 janvier 2027"),
                ("Les personnes intéressées doivent soumettre leur candidature\navant le 20 janvier 2027", "2027-01-20", "20 janvier 2027")):
            self.assertEqual(self.job(text), (day, said))

    def test_another_day_is_not_the_last_day(self):
        for text in ("Postulez dès maintenant! Contrat jusqu'au 31 mars 2027.", "Entrée en fonction au plus tard le 5 janvier 2027",
                     "Date limite d'inscription : 3 mars 2027", "Date limite pour postuler : 31 février 2027",
                     "Postuler maintenant\nDurée du poste: Jusqu'au 31 décembre 2027"):
            self.assertEqual(self.job(text), (None, None), text)

    def test_last_years_number_does_not_hide_the_job(self):
        text = "Date limite pour postuler : 5 janvier 2026"
        self.assertEqual(self.job(text), (None, "5 janvier 2026"))
        self.assertEqual(self.job(text, posted="2026-12-18"), (None, "5 janvier 2026"))
        self.assertEqual(self.job("Date limite pour postuler : 30 mars 2026")[0], "2026-03-30")                  # nobody took it down
        self.assertEqual(self.job("Date limite pour postuler : 5 janvier 2025")[0], "2025-01-05")


class InternalDeadline(unittest.TestCase):
    """2026-12-25: the last day for the employer's own staff was shown as the last day for everyone (AgeCare, Paladin, Vernon, Baycrest)."""

    def test_only_the_public_closing_date_counts(self):
        from pipeline.extract import extract_fields
        for text, day in (("Internal Closing Date: December 30, 2026\nAbout Us", None),
                          ("Internal Closing Date: December 29, 2026\nExternal Closing Date: January 31, 2027\nAbout Us", "2027-01-31"),
                          ("INTERNAL CLOSING DATE: Dec 30, 2026", None),
                          ("Internal Deadline: December 31, 2026\nExternal Deadline: January 4, 2027", "2027-01-04"),
                          ("Internal/External Closing Date: December 30, 2026", "2026-12-30"),
                          ("Closing Date: December 30, 2026", "2026-12-30")):
            self.assertEqual(extract_fields(text)[0]["closing_date"], day, text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
