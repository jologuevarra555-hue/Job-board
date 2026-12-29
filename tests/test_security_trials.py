"""The trials on the owner's Security page (scripts/security_trials.py): each pretend attack must still end where the page says."""
import json
import unittest

from scripts import security_trials


class Trials(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.saved = json.loads(security_trials.TRIALS.read_text(encoding="utf-8"))
        cls.data = security_trials.data()

    def test_every_trial_ends_where_it_should(self):
        for told, got in zip(self.saved["trials"], self.data["trials"], strict=True):
            with self.subTest(told["title"]):
                self.assertIn(told["ends"], ("any", got["ended"]), got["steps"])
                if got["ended"] not in ("shown",):
                    self.assertTrue(got["steps"][-1]["found"])

    def test_the_right_things_are_found(self):
        found = {t["id"]: t["steps"][-1]["found"] for t in self.data["trials"]}
        self.assertIn("reported for viruses", found["wanted"][0])
        self.assertIn("win-prizes.example", found["detour"][0])
        self.assertIn("asks an AI for its instructions or secrets", found["keys"])
        self.assertIn("Reaches for passwords or keys", found["thief"])
        self.assertEqual(len(found["sleep"]), 2)

    def test_the_real_checks_are_left_as_they_were(self):
        self.assertFalse(security_trials.site_check._state["on"])

    def test_notes_and_rules(self):
        self.assertTrue(all(self.data["notes"].values()))
        self.assertEqual(security_trials.for_browser(r"[\w.]\w\\b"), r"[\p{L}\p{N}_.][\p{L}\p{N}_]\\b")
        json.dumps(self.data)


if __name__ == "__main__":
    unittest.main()
