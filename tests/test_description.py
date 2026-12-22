"""Regression cases from the board's external pages, plus ordinary employer text."""
import unittest

from pipeline.board import _job
from pipeline.description import posting_text


class PostingText(unittest.TestCase):
    def test_saved_gc_talent_posting(self):
        raw = """Closing date: 2026-12-15
Department: Treasury Board
This job is advertised on the department's own site: https://talent.canada.ca/en/jobs/abc
[Canada.ca](https://www.canada.ca/)
- [Sign in](/login)
# IT-02: Security Analyst
1. [Home](/)
## On this page:
- [Minimum education](#education)
Share: Copy link
## Employment details
[Apply now](/apply)
Applicants must submit one example per skill.
## Minimum education
Graduation from a [recognized institution](https://example.org/education).
## Skill requirements
Expand all sections
### Data AnalyticsLevel: Intermediate•Assessed during initial application
Required
### PythonLevel: Intermediate
Optional
## About this role
Your impact
The position is fully remote.
- Prepare technical briefings.
## More information
Expand all sections
### Need help with registration?
## Start an application
Register to start.
Date modified: 2026-12-08"""
        saved = dict(job_key="job", title="Security Analyst", source_id="gcjobs", description=raw,
                     application_url="https://talent.canada.ca/en/jobs/abc")
        job = _job(saved)
        self.assertEqual(saved["description"], raw)
        self.assertEqual(job["apply_url"], saved["application_url"])
        self.assertEqual(job["description"], """About this role
Your impact
The position is fully remote.
- Prepare technical briefings.
Employment details
Applicants must submit one example per skill.
Minimum education
Graduation from a recognized institution.
Skill requirements
- Data Analytics (Required, Intermediate • Assessed during initial application)
- Python (Optional, Intermediate)""")

    def test_other_markdown_employer(self):
        raw = """[Home](/)
[Sign In](/login)
# Technician
![Company logo](/logo.png)
## Qualifications
| **Training** | **Experience** |
| --- | --- |
| First aid | 2 years |
Apply [these standards](/guide_(current)) daily.<br>Share reports.
[Apply Now](/apply)
## Similar jobs
Another role
Cookie Preferences"""
        self.assertEqual(posting_text(raw), "Technician\nQualifications\nTraining — Experience\n"
                         "First aid — 2 years\nApply these standards daily.\nShare reports.")

    def test_plain_text_navigation_and_footer(self):
        text = """Skip to main content
Search by Keyword
Select how often (in days) to receive an alert:
Create Alert
Select how often (in days) to receive an alert:
Apply now »
Analyst
On this page
Duties
Qualifications
Duties
Apply project management techniques.
Qualifications
A diploma.
Find similar jobs:
All Jobs
Privacy"""
        self.assertEqual(posting_text(text), "Analyst\nDuties\nApply project management techniques.\nQualifications\nA diploma.")

    def test_no_invented_description(self):
        for raw in ("", "Home\n[Sign in](/login)\nApply now", "Candidate profile\nInformation alerts\nSign-in issues",
                    "Skip to main content\nSearch\nActions\n[![Company Logo](data:image/png;base64,abc",
                    "Search by Keyword\nSelect how often (in days) to receive an alert:\nSorry, this position has been filled."):
            with self.subTest(raw=raw):
                self.assertEqual(posting_text(raw), "")

    def test_letters_a_pdf_joined_are_taken_apart(self):
        for joined, plain in (("Beneﬁts for oﬃce staﬀ, ﬂexible", "Benefits for office staff, flexible"),
                              ("La personne Ɵtulaire", "La personne titulaire"), ("PosiƟon: MicrosoŌ Oﬃce", "Position: Microsoft Office"),
                              ("AƩendance in a commiƩee seƫng", "Attendance in a committee setting"),
                              ("Straƞord. AŌer hours", "Stratford. After hours"),
                              ("Jobs in Ōtaki and TŌKYŌ, Ʃ = 5", "Jobs in Ōtaki and TŌKYŌ, Ʃ = 5")):     # letters that are meant
            self.assertEqual(posting_text(joined), plain)

    def test_keep_meaningful_text_even_if_it_looks_like_ui(self):
        raw = """Home Care
# of Openings:
2
Language
- English
Apply now if you can work nights.
Share results with the team.
Print reports using C# and C++.
Email: team@example.org"""
        self.assertEqual(posting_text(raw), raw)
        self.assertEqual(posting_text("## Duties\n" + raw + "\n#LI-Hybrid"), "Duties\n" + raw)
        self.assertEqual(posting_text("See https://example.org/long/url.\nhttps://example.org"), "See example.org.")
