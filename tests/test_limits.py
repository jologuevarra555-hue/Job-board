"""The owner's limits for what runs by itself (pipeline/limits.py)."""
import json
import tempfile
import unittest
from pathlib import Path

from pipeline import limits


class Limits(unittest.TestCase):
    def read(self, said):
        file = Path(tempfile.mkdtemp()) / "limits.json"
        file.write_text(said if isinstance(said, str) else json.dumps(said))
        return limits.limits(file)

    def test_the_real_file_is_whole_and_adds_no_workers_yet(self):
        got = limits.limits()
        self.assertEqual(got["workers"]["searcher"], {"least": 8, "most": 8})
        self.assertEqual((got["experiments"]["after_failures"], got["experiments"]["give_up_after"], got["scouting"]["most"]), (2, 5, 50))

    def test_a_file_that_cannot_be_read_turns_everything_extra_off(self):
        for said in ("", "[]", "{", {"experiments": 5}, {"experiments": {"on": "yes", "minutes": "9"}}):
            got = self.read(said)
            self.assertEqual((got["experiments"]["on"], got["experiments"]["minutes"], got["scouting"]["on"], got["scouting"]["most"]), (False, 0, False, 0))

    def test_no_number_goes_past_the_bounds(self):
        got = self.read({"workers": {"searcher": {"least": 90, "most": 90}}, "scouting": {"on": True, "minutes": 9999, "most": 9999}})
        self.assertEqual((got["workers"]["searcher"], got["scouting"]), ({"least": 16, "most": 16}, {"on": True, "minutes": 120, "most": 200}))
        self.assertEqual(self.read({"workers": {"searcher": {"least": 12, "most": 6}}})["workers"]["searcher"], {"least": 6, "most": 6})


if __name__ == "__main__":
    unittest.main()
