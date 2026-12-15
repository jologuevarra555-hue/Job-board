"""Stage 3 (filtering) tests. The job records are small hand-made ones shaped like your normalized records:
they prove the RULES behave (keywords, location, employment, expiry, unknown dates, safe failure). They are not
evidence about your real data: `python -m pipeline.filter_cli run` on your 7 jobs is that check."""
import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline import filtering as F

TODAY = date(2026, 10, 14)


def job(**kw):
    base = {"job_key": "https://e.ca/a.pdf", "source_id": "t", "title": "Crime Analyst", "company": "T",
            "location": "Vancouver, BC", "employment_status": "Regular Full-Time", "listing_section": "Permanent",
            "salary_text": None, "closing_date": "2026-11-01", "closing_date_text": "November 1, 2026",
            "application_email": None, "posting_url": "https://e.ca/a.pdf", "first_seen": "2026-10-01T00:00:00+00:00",
            "description": "Analyse crime data using SQL.", "listed_now": True}
    base.update(kw)
    return base


def cfg(**sections):
    c = json.loads(json.dumps(F.DEFAULTS))
    for name, vals in sections.items():
        c[name].update(vals)
    return c


def ev(j=None, **sections):
    return F.evaluate(j or job(), cfg(**sections), TODAY)


class Keywords(unittest.TestCase):
    def test_default_config_keeps_an_ordinary_job(self):
        d = ev()
        self.assertTrue(d["match"])
        self.assertEqual(d["closing_status"], "open_until_date")

    def test_include_whole_words_any_case(self):
        self.assertTrue(ev(keywords={"include": ["ANALYST"]})["match"])
        self.assertEqual(ev(keywords={"include": ["analyst"]})["matched_terms"], ["analyst"])
        self.assertFalse(ev(job(title="Analytics Lead", description="Builds dashboards and analytics reports"), keywords={"include": ["analyst"]})["match"])
        self.assertTrue(ev(keywords={"include": ["crime analyst"]})["match"])          # phrase

    def test_include_scope(self):
        j = job(title="Clerk", description="You will analyse data with SQL")
        self.assertTrue(ev(j, keywords={"include": ["sql"]})["match"])
        self.assertFalse(ev(j, keywords={"include": ["sql"], "include_in": ["title"]})["match"])

    def test_exclude_title_versus_anywhere(self):
        j = job(title="Records Clerk", description="Reports to the director of records.")
        self.assertTrue(ev(j, keywords={"exclude_title": ["director"]})["match"])
        d = ev(j, keywords={"exclude_anywhere": ["director"]})
        self.assertFalse(d["match"])
        self.assertIn("director", d["reasons"][0])
        self.assertFalse(ev(job(title="Intern Analyst"), keywords={"exclude_title": ["intern"]})["match"])

    def test_symbols_in_keywords(self):
        self.assertTrue(ev(job(description="Knows C++ and Java"), keywords={"include": ["c++"]})["match"])


class LocationAndEmployment(unittest.TestCase):
    def test_location_include_exclude(self):
        self.assertTrue(ev(location={"include": ["vancouver"]})["match"])
        self.assertFalse(ev(location={"include": ["victoria"]})["match"])
        self.assertFalse(ev(location={"exclude": ["BC"]})["match"])

    def test_unknown_location_keep_flags_or_drop(self):
        j = job(location=None)
        d = ev(j, location={"include": ["vancouver"]})
        self.assertTrue(d["match"])
        self.assertIn("location_unknown", d["flags"])
        d = ev(j, location={"unknown": "drop"})
        self.assertFalse(d["match"])
        self.assertIn("location: not stated", d["reasons"])

    def test_employment_uses_status_and_section(self):
        self.assertTrue(ev(employment={"include": ["full-time"]})["match"])
        self.assertTrue(ev(employment={"include": ["permanent"]})["match"])
        j = job(employment_status="Temporary Full-Time", listing_section="Temporary / Casual")
        self.assertFalse(ev(j, employment={"exclude": ["casual"]})["match"])
        self.assertFalse(ev(j, employment={"include": ["permanent"]})["match"])

    def test_unknown_employment_type(self):
        j = job(employment_status=None, listing_section=None)
        self.assertIn("employment_type_unknown", ev(j, employment={"include": ["full-time"]})["flags"])
        self.assertFalse(ev(j, employment={"unknown": "drop"})["match"])

    def test_all_failing_rules_are_reported_together(self):
        d = ev(keywords={"include": ["nurse"]}, location={"include": ["victoria"]})
        self.assertEqual(len(d["reasons"]), 2)


class Closing(unittest.TestCase):
    def test_future_date_open_and_today_still_open(self):
        d = ev(job(closing_date="2026-10-14"))
        self.assertEqual((d["closing_status"], d["days_left"], d["match"]), ("open_until_date", 0, True))

    def test_expired_dropped_or_kept_with_flag(self):
        j = job(closing_date="2026-10-13")
        d = ev(j)
        self.assertEqual((d["closing_status"], d["match"]), ("expired", False))
        self.assertIn("2026-10-13", d["reasons"][0])
        d = ev(j, closing={"expired": "keep"})
        self.assertTrue(d["match"])
        self.assertIn("closing_date_passed", d["flags"])

    def test_missing_date_is_unknown_never_open(self):
        j = job(closing_date=None, closing_date_text=None)
        d = ev(j)
        self.assertEqual(d["closing_status"], "unknown")
        self.assertIn("closing_date_unknown", d["flags"])
        self.assertTrue(d["match"])                                   # kept, but flagged
        self.assertFalse(ev(j, closing={"unknown": "drop"})["match"])

    def test_open_until_filled_and_yearless_text_stay_unknown(self):
        d = ev(job(closing_date=None, closing_date_text="Open until filled"))
        self.assertEqual(d["closing_status"], "unknown")
        self.assertIn("Open until filled", d["closing_note"])
        d = ev(job(closing_date=None, closing_date_text="October 31"))
        self.assertEqual(d["closing_status"], "unknown")

    def test_not_listed_anymore(self):
        j = job(listed_now=False)
        self.assertFalse(ev(j)["match"])
        d = ev(j, closing={"include_not_listed": True})
        self.assertTrue(d["match"])
        self.assertIn("no_longer_listed", d["flags"])


class Config(unittest.TestCase):
    def write(self, text):
        d = tempfile.mkdtemp()
        p = Path(d) / "filters.toml"
        p.write_text(text)
        return p

    def test_empty_file_gives_defaults(self):
        self.assertEqual(F.load_filters(self.write("")), F.DEFAULTS)

    def test_typos_and_bad_values_are_all_reported(self):
        p = self.write('[keywords]\nexclude_titles = ["x"]\ninclude = "analyst"\n'
                       '[closing]\nexpired = "maybe"\ninclude_not_listed = "yes"\ntimezone = "Mars/Base"\n'
                       '[locations]\ninclude = []\n')
        with self.assertRaises(F.FilterError) as cm:
            F.load_filters(p)
        text = "\n".join(cm.exception.messages)
        self.assertIn("Did you mean 'exclude_title'", text)
        self.assertIn("list of words in quotes", text)
        self.assertIn('one of: "drop", "keep"', text)
        self.assertIn("true or false", text)
        self.assertIn("Mars/Base", text)
        self.assertIn("Unknown section [locations]", text)
        self.assertEqual(len(cm.exception.messages), 6)

    def test_invalid_toml_and_missing_file(self):
        with self.assertRaises(F.FilterError):
            F.load_filters(self.write("[keywords\n"))
        with self.assertRaises(F.FilterError):
            F.load_filters(Path(tempfile.mkdtemp()) / "nope.toml")

    def test_values_are_trimmed(self):
        c = F.load_filters(self.write('[keywords]\ninclude = ["  analyst "]\n'))
        self.assertEqual(c["keywords"]["include"], ["analyst"])

    def test_today_in_timezone(self):
        self.assertIsInstance(F.today_in("America/Vancouver"), date)


class EndToEnd(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.norm = self.d / "normalized" / "jobs.json"
        self.norm.parent.mkdir()
        self.jobs = [
            job(job_key="u1", title="Crime Analyst", closing_date="2026-11-01", first_seen="2026-10-01T00:00:00+00:00"),
            job(job_key="u2", title="Records Clerk", closing_date=None, closing_date_text=None,
                first_seen="2026-10-05T00:00:00+00:00"),
            job(job_key="u3", title="Video Analyst", closing_date="2026-10-20", first_seen="2026-10-02T00:00:00+00:00"),
            job(job_key="u4", title="Old Posting", closing_date="2026-09-01"),
            job(job_key="u5", title="Gone Posting", listed_now=False),
        ]
        self.norm.write_text(json.dumps({"jobs": self.jobs}))
        self.filters = self.d / "filters.toml"
        self.filters.write_text("")
        self.matches = self.d / "matches.json"

    def run_it(self, today="2026-10-14"):
        return F.run_filters(self.d, self.filters, today=today)

    def test_matches_saved_separately_and_normalized_untouched(self):
        before = self.norm.read_bytes()
        res = self.run_it()
        self.assertTrue(res.wrote)
        self.assertEqual(self.norm.read_bytes(), before)
        doc = json.loads(self.matches.read_text())
        self.assertEqual(doc["counts"], {"normalized": 5, "matches": 3, "excluded": 2})
        reasons = {e["title"]: e["reasons"] for e in doc["excluded"]}
        self.assertIn("closed", reasons["Old Posting"][0])
        self.assertIn("no longer listed", reasons["Gone Posting"][0])

    def test_order_soonest_first_then_unknown_last(self):
        self.run_it()
        self.assertEqual([m["title"] for m in json.loads(self.matches.read_text())["matches"]],
                         ["Video Analyst", "Crime Analyst", "Records Clerk"])

    def test_repeat_and_next_day_do_not_rewrite_unless_something_changed(self):
        self.run_it()
        first = self.matches.read_bytes()
        self.assertFalse(self.run_it().wrote)
        self.assertFalse(self.run_it(today="2026-10-15").wrote)          # a day later, nothing flipped
        self.assertEqual(self.matches.read_bytes(), first)
        self.assertTrue(self.run_it(today="2026-10-21").wrote)           # Video Analyst closed on the 20th
        titles = [m["title"] for m in json.loads(self.matches.read_text())["matches"]]
        self.assertNotIn("Video Analyst", titles)

    def test_changing_filters_changes_matches_without_touching_normalized(self):
        self.run_it()
        before = self.norm.read_bytes()
        self.filters.write_text('[keywords]\ninclude = ["analyst"]\n')
        res = self.run_it()
        self.assertTrue(res.wrote)
        self.assertEqual({m["title"] for m in res.matches}, {"Crime Analyst", "Video Analyst"})
        self.assertEqual(self.norm.read_bytes(), before)

    def test_bad_filters_change_nothing(self):
        self.run_it()
        before = self.matches.read_bytes()
        self.filters.write_text('[keywords]\nincludes = ["x"]\n')
        with self.assertRaises(F.FilterError):
            self.run_it()
        self.assertEqual(self.matches.read_bytes(), before)

    def test_missing_unreadable_normalized_and_bad_date(self):
        self.norm.unlink()
        with self.assertRaises(F.FilterError) as cm:
            self.run_it()
        self.assertIn("normalize", cm.exception.messages[0])
        self.norm.write_text("{ damaged")
        with self.assertRaises(F.FilterError):
            self.run_it()
        self.norm.write_text(json.dumps({"jobs": self.jobs}))
        with self.assertRaises(F.FilterError):
            self.run_it(today="14/10/2026")
        self.assertFalse(self.matches.exists())

    def test_damaged_matches_file_is_regenerated(self):
        self.run_it()
        self.matches.write_text("{ damaged")
        self.assertTrue(self.run_it().wrote)
        json.loads(self.matches.read_text())


if __name__ == "__main__":
    unittest.main(verbosity=2)
