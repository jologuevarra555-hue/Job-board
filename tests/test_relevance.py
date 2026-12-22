"""Tests for keyword matching that reads only the job-specific parts of a posting.

 REAL          - real Alberta and Edmonton postings saved by your probe (tests/fixtures).
 RECONSTRUCTED - the Ski Patrol Supervisor case. The real posting was not available to me, so this posting is
                 rebuilt from what you described (the word 'research' appears only in the link 'Research Alberta
                 Public Service Careers tool') using the real boilerplate lines copied from the real fixtures.
                 Replace it with the real text if you want an exact copy (python -m pipeline.cli show alberta ski).
 LOGIC         - small made-up snippets."""
import copy
import io
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import date
from pathlib import Path

from pipeline import filter_cli
from pipeline.filtering import DEFAULTS, evaluate, load_filters
from pipeline.normalize import normalize_all
from pipeline.relevance import focus_text
from pipeline.sources import edmonton_phenom as ed, goa_successfactors as g

FIX = Path(__file__).parent / "fixtures"
TODAY = date(2026, 10, 14)

SKI_PATROL = """Job Information
Job Title: Ski Patrol Supervisor
Job Requisition ID: 90001
Ministry: Forestry and Parks
Location: Kananaskis
Full or Part-Time: Full Time
Permanent/Temporary: Temporary
Closing Date: October 30, 2026
Forestry and Parks manages Alberta's provincial parks and public lands. We carry out inventory, monitoring and research programs.
Role Responsibilities
Reporting to the Visitor Services Lead, the Ski Patrol Supervisor leads the winter safety team.
The responsibilities of this role include:
Supervising and scheduling ski patrollers and providing first aid on the hill
Conducting avalanche control and slope safety inspections
Coordinating incident response with emergency services
Qualifications
Required:
Current Advanced First Aid certification and two years of ski patrol experience
Assets:
Avalanche Operations Level 2
Notes
A cover letter is required.
Links and information on what we have to offer:
Working for the Alberta Public Service
Management Employee Pension Plan (MEPP)
Alberta Public Service Benefit Information
Professional learning and development
Research Alberta Public Service Careers tool
Positive workplace culture and work-life balance
How To Apply
Candidates are required to apply online. Please see Job Application Resources for more information.
Closing Statement
We thank all applicants for their interest."""


def cfg(include=None, exclude_anywhere=None, scope="focused", include_in=("title", "description")):
    c = copy.deepcopy(DEFAULTS)
    c["keywords"].update(include=include or [], exclude_anywhere=exclude_anywhere or [], scope=scope,
                         include_in=list(include_in))
    return c


def job(title="Ski Patrol Supervisor", description=SKI_PATROL, **kw):
    base = {"job_key": "k", "source_id": "alberta", "title": title, "company": "c", "description": description,
            "closing_date": "2026-10-30", "listed_now": True, "employment_status": None, "location": None}
    return {**base, **kw}


class SkiPatrolTests(unittest.TestCase):
    """RECONSTRUCTED"""

    def test_research_only_in_the_careers_tool_link_does_not_match(self):
        self.assertIn("Research Alberta Public Service Careers tool", SKI_PATROL)
        d = evaluate(job(), cfg(include=["research"]), TODAY)
        self.assertFalse(d["match"])
        self.assertTrue(any("none of research" in r for r in d["reasons"]))

    def test_before_the_change_it_matched(self):
        d = evaluate(job(), cfg(include=["research"], scope="full"), TODAY)
        self.assertTrue(d["match"])        # this is the bug being fixed

    def test_ministry_paragraph_research_does_not_match_either(self):
        self.assertIn("research programs", SKI_PATROL)
        self.assertFalse(evaluate(job(), cfg(include=["research"]), TODAY)["match"])

    def test_real_duties_still_match(self):
        d = evaluate(job(), cfg(include=["avalanche", "first aid"]), TODAY)
        self.assertTrue(d["match"])
        self.assertEqual(d["matched_terms"], ["avalanche", "first aid"])
        self.assertEqual(d["match_scope"], "sections")

    def test_title_still_matches(self):
        self.assertTrue(evaluate(job(), cfg(include=["supervisor"]), TODAY)["match"])

    def test_saved_text_is_untouched(self):
        j = job()
        before = copy.deepcopy(j)
        evaluate(j, cfg(include=["research"]), TODAY)
        self.assertEqual(j, before)
        self.assertIn("Research Alberta Public Service Careers tool", j["description"])

    def test_exclusion_words_in_boilerplate_do_not_exclude(self):
        self.assertTrue(evaluate(job(), cfg(exclude_anywhere=["pension"]), TODAY)["match"])
        self.assertFalse(evaluate(job(), cfg(exclude_anywhere=["avalanche"]), TODAY)["match"])


class RealPostingTests(unittest.TestCase):
    """REAL"""

    def text(self, kind, n):
        mod, name = (g, "alberta") if kind == "ab" else (ed, "edmonton")
        return mod.parse_job_page((FIX / f"{name}_job_{n}.html").read_text(encoding="utf-8"))["text"]

    def test_manager_financial_operations_research_only_in_the_link(self):
        t = self.text("ab", "606490017")
        self.assertEqual(t.lower().count("research"), 1)
        self.assertIn("Research Alberta Public Service Careers tool", t)
        self.assertFalse(evaluate(job(title="Manager, Financial Operations", description=t), cfg(include=["research"]), TODAY)["match"])
        self.assertTrue(evaluate(job(title="x", description=t), cfg(include=["research"], scope="full"), TODAY)["match"])

    def test_policy_advisor_real_research_duties_are_kept(self):
        t = self.text("ab", "606704617")
        d = evaluate(job(title="Policy Advisor - Continuing Care", description=t), cfg(include=["research"]), TODAY)
        self.assertTrue(d["match"])
        focused, basis = focus_text(t)
        self.assertEqual(basis, "sections")
        self.assertIn("Conduct research, jurisdictional and environmental scans", focused)
        self.assertIn("accurately research and analyze information", focused)
        self.assertNotIn("Research Alberta Public Service Careers tool", focused)

    def test_edmonton_research_duty_is_kept(self):
        t = self.text("ed", "56240")
        focused, basis = focus_text(t)
        self.assertEqual(basis, "sections")
        self.assertIn("Research, prepare, and authenticate", focused)

    def test_benefit_and_application_boilerplate_is_removed_from_all_six(self):
        for kind, n in (("ab", "606490017"), ("ab", "606697817"), ("ab", "606704617"),
                        ("ed", "55777"), ("ed", "56240"), ("ed", "56236")):
            focused, basis = focus_text(self.text(kind, n))
            self.assertEqual(basis, "sections", n)
            for gone in ("Management Employee Pension Plan", "Benefit Information", "bit.ly", "How To Apply",
                         "We thank all applicants"):
                self.assertNotIn(gone, focused, (n, gone))
            self.assertGreater(len(focused), 2000, n)       # the job-specific part is still there

    def test_qualification_sublists_stay_with_qualifications(self):
        focused, _ = focus_text(self.text("ab", "606490017"))
        self.assertIn("A university degree in accounting", focused)
        self.assertIn("professional accounting designation such as CPA", focused)


class LogicTests(unittest.TestCase):
    def test_no_headings_uses_whole_text(self):
        f, basis = focus_text("Plain posting about research and data.\nMore words.")
        self.assertEqual(basis, "full_text")
        self.assertIn("research", f)

    def test_links_and_statements_are_dropped_even_without_headings(self):
        f, basis = focus_text("Do research.\nSee https://example.com/benefits for more\nWe thank all applicants for their interest.")
        self.assertEqual(f, "Do research.")

    def test_headings_but_no_job_section_falls_back_and_says_so(self):
        text = "Notes\nSomething about research.\nHow To Apply\nApply online."
        f, basis = focus_text(text)
        self.assertEqual(basis, "full_text_fallback")
        self.assertIn("research", f)
        d = evaluate(job(description=text), cfg(include=["research"]), TODAY)
        self.assertTrue(d["match"])
        self.assertIn("keywords_matched_in_unfocused_text", d["flags"])

    def test_missing_text_is_still_flagged_not_dropped(self):
        d = evaluate(job(description=None), cfg(include=["research"], exclude_anywhere=["intern"]), TODAY)
        self.assertTrue(d["match"], d["reasons"])
        for f in ("keywords_unchecked_no_text", "exclusions_unchecked_no_text", "no_document_text"):
            self.assertIn(f, d["flags"])
        self.assertEqual(d["match_scope"], "none")

    def test_heading_words_inside_a_sentence_are_not_headings(self):
        f, basis = focus_text("Qualifications\nHas notes about benefits and how to apply knowledge.\nNotes\nignored")
        self.assertIn("how to apply knowledge", f)
        self.assertNotIn("ignored", f)

    def test_text_before_the_first_heading_is_kept(self):
        f, _ = focus_text("Join our team to study glaciers.\nWhat will you do?\nMeasure ice.\nHow to apply\nOnline.")
        self.assertIn("study glaciers", f)
        self.assertIn("Measure ice", f)
        self.assertNotIn("Online", f)

    def test_scope_setting_is_validated_and_loads(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "f.toml"
            p.write_text('[keywords]\ninclude=["a"]\nscope="full"\n')
            self.assertEqual(load_filters(p)["keywords"]["scope"], "full")
            p.write_text('[keywords]\nscope="everything"\n')
            with self.assertRaises(Exception):
                load_filters(p)
            p.write_text('[keywords]\ninclude=["a"]\n')
            self.assertEqual(load_filters(p)["keywords"]["scope"], "focused")


class CompareCommandTests(unittest.TestCase):
    def test_compare_reports_changes_and_changes_nothing(self):
        from tests.test_alberta import FakeSite, SOURCE, run
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            run(FakeSite(), root / "data")
            normalize_all(root / "data", [SOURCE])
            (root / "filters.toml").write_text('[keywords]\ninclude=["research"]\n[closing]\ntimezone="America/Edmonton"\n')
            snap = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
            old = (filter_cli.DATA, filter_cli.FILTERS)
            filter_cli.DATA, filter_cli.FILTERS = root / "data", root / "filters.toml"
            try:
                buf = io.StringIO()
                with redirect_stdout(buf):
                    rc = filter_cli.main(["compare", "--today", "2026-10-14"])
            finally:
                filter_cli.DATA, filter_cli.FILTERS = old
            out = buf.getvalue()
            self.assertEqual(rc, 0)
            self.assertIn("Manager, Financial Operations", out)          # research only in the link: MATCH -> DROPPED
            self.assertIn("before: MATCH", out)
            self.assertIn("after:  DROPPED", out)
            self.assertIn("3 jobs compared: 2 change, 1 unchanged", out)  # Policy Advisor keeps real research duties
            self.assertEqual(snap, {p: p.read_bytes() for p in root.rglob("*") if p.is_file()})


class QuickLook(unittest.TestCase):
    """The plain-text look that comes before the patterns (2026-12-22) must never miss what a pattern finds."""

    def test_odd_letters_and_capitals_are_still_found(self):
        from pipeline.filtering import find_terms
        terms = ["policy", "crime", "risk", "Santé", "C++"]
        self.assertEqual(find_terms("POL\u0130CY, cr\u0131me, r\u0131\u017f\u212a; SANTÉ. c++", terms), terms)
        self.assertEqual(find_terms("Policyholder crimes", terms), [])
        self.assertEqual(find_terms(None, terms), [])

    def test_every_standard_statement_is_still_left_out(self):
        for line in ("See HTTPS://x.example", "WWW.example.org", "at Bit.ly/x", "Equity, Diversity", "EQUAL OPPORTUNITY employer",
                     "Employment Equ\u0131ty", "We THANK all applicants", "may require an accommodation"):
            self.assertEqual(focus_text(f"Duties\nPlan the work\n{line}"), ("Duties\nPlan the work", "sections"), line)
        self.assertEqual(focus_text("Duties\nhttp requests")[0], "Duties\nhttp requests")


if __name__ == "__main__":
    unittest.main()
