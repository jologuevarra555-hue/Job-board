"""Sharing long work between processors (pipeline/workers.py) must give exactly what doing it in one go gives."""
import unittest
from pathlib import Path
from unittest.mock import patch

from pipeline import board, workers

ROOT = Path(__file__).resolve().parent.parent


def _double(n, shared):
    if n == shared:
        raise ValueError("a bad one")
    return n * 2


class Spread(unittest.TestCase):
    def test_the_answers_come_back_in_order(self):
        items = list(range(1003))
        for count in (1, 2, 4):
            self.assertEqual(workers.spread(_double, items, workers=count, few=10), [n * 2 for n in items])
        self.assertEqual(workers.spread(_double, []), [])

    def test_a_mistake_in_a_helper_is_not_lost(self):
        with self.assertRaises(ValueError):
            workers.spread(_double, list(range(100)), 50, workers=2, few=10)

    def test_without_helpers_the_work_is_done_here(self):
        with patch("multiprocessing.get_all_start_methods", return_value=["spawn"]):
            self.assertEqual(workers.spread(_double, [1, 2, 3], workers=4, few=1), [2, 4, 6])

    def test_the_board_is_the_same_however_many_work_on_it(self):
        from pipeline.storage import read_jobs
        jobs = {"jobs": read_jobs(ROOT / "data" / "normalized" / "jobs.json")["jobs"][::60]}
        with patch.object(board, "read_jobs", return_value=jobs), \
                patch.object(board, "spread", lambda work, items, shared, count: workers.spread(work, items, shared, count, few=10)):
            alone, together = (board.build_board(ROOT, workers=count) for count in (1, 4))
        self.assertGreater(alone["count"], 200)
        for part in ("jobs", "hidden", "sources", "locations", "count"):
            self.assertEqual(alone[part], together[part], part)


if __name__ == "__main__":
    unittest.main()
