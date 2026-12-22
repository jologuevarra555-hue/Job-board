"""Closing dates and time zones: one rule, the same everywhere.

LOGIC   no network. The clock is passed in as a fixed moment, so every case is a real boundary:
        * Edmonton's midnight is 11 PM the evening before in Vancouver, the zone filters.toml uses to decide that a closing
          date has passed. A job closing on that evening's date is still open there.
        * The zones stay one hour apart around the usual clock-change dates.
        * A job with only a closing DATE is never expired early; one with no date stays "unknown", never "open".
        * The job board drops a job at the same moment the filters call it closed, and shows Edmonton time."""
import unittest
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from pipeline import board
from pipeline import filtering as F

EDM, VAN = ZoneInfo("America/Edmonton"), ZoneInfo("America/Vancouver")


def edm(y, mo, d, h, mi=0):
    return datetime(y, mo, d, h, mi, tzinfo=EDM)


def job(closing, text=None):
    return {"job_key": "k", "title": "Analyst", "closing_date": closing, "closing_date_text": text}


class WhenTheDateChanges(unittest.TestCase):
    def test_edmonton_midnight_is_still_the_evening_before_in_vancouver(self):
        for now_edm, edm_date, van_date in (
                (edm(2026, 11, 4, 0, 0), date(2026, 11, 4), date(2026, 11, 3)),    # Edmonton just turned the day
                (edm(2026, 11, 4, 0, 30), date(2026, 11, 4), date(2026, 11, 3)),
                (edm(2026, 11, 4, 0, 59), date(2026, 11, 4), date(2026, 11, 3)),
                (edm(2026, 11, 4, 1, 0), date(2026, 11, 4), date(2026, 11, 4))):   # Vancouver's midnight: both on the 4th
            self.assertEqual(F.today_in("America/Edmonton", now_edm), edm_date, now_edm)
            self.assertEqual(F.today_in("America/Vancouver", now_edm), van_date, now_edm)

    def test_the_two_zones_stay_one_hour_apart_around_the_usual_clock_change_dates(self):
        # Vancouver's midnight is 1:00 AM in Edmonton. The dates are the usual clock-change weekends (whether or not the
        # zones still observe them): the offsets are never written into the test, only read from the time-zone data.
        for y, mo, d in ((2026, 10, 31), (2026, 11, 1), (2026, 11, 2), (2027, 3, 13), (2027, 3, 14), (2027, 3, 15)):
            van_midnight = datetime(y, mo, d, 0, 0, tzinfo=VAN)
            self.assertEqual(van_midnight.astimezone(EDM).hour, 1, van_midnight)
            self.assertEqual(F.today_in("America/Vancouver", van_midnight), date(y, mo, d))
            minute_before = datetime.fromtimestamp(van_midnight.timestamp() - 60, tz=timezone.utc)
            self.assertEqual(F.today_in("America/Vancouver", minute_before), date(y, mo, d) - timedelta(days=1))

    def test_a_utc_runner_clock_gives_the_same_dates(self):
        # GitHub Actions and Codespaces run in UTC: the same moment must give the same dates whatever zone it is written in
        for moment, edm_date, van_date in ((edm(2026, 11, 3, 23, 30), date(2026, 11, 3), date(2026, 11, 3)),
                                           (edm(2026, 11, 4, 0, 30), date(2026, 11, 4), date(2026, 11, 3))):
            utc = moment.astimezone(timezone.utc)
            self.assertEqual(utc.tzinfo, timezone.utc)
            self.assertEqual(F.today_in("America/Edmonton", utc), edm_date, utc)
            self.assertEqual(F.today_in("America/Vancouver", utc), van_date, utc)


class NeverExpiredEarly(unittest.TestCase):
    """A closing date (no time posted) is open through the whole of that day in the filters' zone."""

    def status(self, closing, now):
        today = F.today_in("America/Vancouver", now)
        return F.closing_info(job(closing), today)

    def test_a_date_only_deadline_is_open_in_the_hour_after_edmonton_midnight(self):
        for hh, mm in ((0, 0), (0, 30), (0, 59)):
            info = self.status("2026-11-03", edm(2026, 11, 4, hh, mm))
            self.assertEqual(info["closing_status"], "open_until_date", (hh, mm))
            self.assertEqual(info["days_left"], 0)

    def test_it_closes_once_the_day_has_ended_in_vancouver(self):
        info = self.status("2026-11-03", edm(2026, 11, 4, 1, 0))
        self.assertEqual(info["closing_status"], "expired")
        self.assertEqual(info["days_left"], -1)

    def test_the_last_edmonton_minute_of_the_day_is_open_and_the_day_before_is_not_confused(self):
        self.assertEqual(self.status("2026-11-03", edm(2026, 11, 3, 23, 59))["closing_status"], "open_until_date")
        self.assertEqual(self.status("2026-11-04", edm(2026, 11, 4, 0, 30))["days_left"], 1)    # tomorrow, not today

    def test_clock_change_days(self):
        # the usual fall-back weekend: a deadline on the 1st is open at 00:30 Edmonton on the 2nd, closed at 01:30
        self.assertEqual(self.status("2026-11-01", edm(2026, 11, 2, 0, 30))["closing_status"], "open_until_date")
        self.assertEqual(self.status("2026-11-01", edm(2026, 11, 2, 1, 30))["closing_status"], "expired")
        # the usual spring-forward weekend
        self.assertEqual(self.status("2027-03-14", edm(2027, 3, 15, 0, 30))["closing_status"], "open_until_date")
        self.assertEqual(self.status("2027-03-14", edm(2027, 3, 15, 1, 30))["closing_status"], "expired")

    def test_no_date_is_unknown_never_open(self):
        for text in (None, "Ongoing", "Open until suitable candidate found"):
            info = F.closing_info(job(None, text), date(2026, 11, 4))
            self.assertEqual(info["closing_status"], "unknown")
            self.assertIsNone(info["days_left"])

    def test_a_posted_time_does_not_change_the_stored_rule(self):
        # City of Edmonton postings carry "11:59:00 PM (ABT)"; the rule still keeps the whole posted day (never closes early)
        info = F.closing_info(job("2026-11-03", "Nov 03, 2026 11:59:00 PM (ABT)"), F.today_in("America/Vancouver", edm(2026, 11, 4, 0, 30)))
        self.assertEqual(info["closing_status"], "open_until_date")

    def test_the_board_uses_the_same_rule_as_the_filters(self):
        import json
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            norm = Path(tmp) / "jobs.json"
            norm.write_text(json.dumps({"jobs": [dict(job("2026-11-03"), job_key="a", listed_now=True),
                                                  dict(job("2026-11-02"), job_key="b", listed_now=True),
                                                  dict(job(None), job_key="c", listed_now=True)]}))
            for now, kept in ((edm(2026, 11, 4, 0, 30), {"a", "c"}), (edm(2026, 11, 4, 1, 30), {"c"})):
                today = F.today_in("America/Vancouver", now)
                jobs = board.load_jobs(Path(tmp), today, jobs_file=str(norm))
                self.assertEqual({j["job_key"] for j in jobs}, kept, now)


class WhatTheBoardIsTold(unittest.TestCase):
    def test_the_board_names_the_day_and_edmonton_time(self):
        import json
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:           # one job is enough: this is about the stamp, not the jobs
            jobs = Path(tmp) / "jobs.json"
            jobs.write_text(json.dumps({"jobs": [dict(job("2026-11-03"), job_key="a", listed_now=True)]}))
            data = board.build_board(Path(__file__).resolve().parent.parent, date(2026, 11, 3), str(jobs))
        self.assertEqual(data["count"], 1)
        self.assertEqual(data["today"], "2026-11-03")
        self.assertEqual(board.DISPLAY_ZONE, "America/Edmonton")
        datetime.strptime(data["made"], "%Y-%m-%d %H:%M")    # the stamp is in Edmonton time, not the server's own zone

    def test_a_missing_or_broken_filters_file_falls_back_to_the_pacific_default(self):
        from pathlib import Path
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(board.closing_zone(Path(tmp)), "America/Vancouver")
            (Path(tmp) / "filters.toml").write_text('[closing]\ntimezone = "Mars/Olympus"\n')
            self.assertEqual(board.closing_zone(Path(tmp)), "America/Vancouver")


if __name__ == "__main__":
    unittest.main()
