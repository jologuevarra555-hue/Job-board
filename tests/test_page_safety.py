"""The published pages: not usable inside another site, and a damaged link does not stop them."""
import unittest
from pathlib import Path

UI = Path(__file__).resolve().parent.parent / "ui"


class Pages(unittest.TestCase):
    def test_the_board_hides_itself_inside_another_site(self):
        js = (UI / "look.js").read_text(encoding="utf-8")
        self.assertIn("window.top !== window.self", js)
        self.assertLess(js.index("window.top !== window.self"), js.index("fetch(board"))

    def test_the_privacy_page_may_run_nothing(self):
        html = (UI / "privacy.html").read_text(encoding="utf-8")
        self.assertIn("default-src 'none'", html)
        self.assertNotIn("script-src", html)

    def test_job_links_are_decoded_carefully(self):
        js = (UI / "board.js").read_text(encoding="utf-8")
        self.assertIn("decoded(m[1])", js)


if __name__ == "__main__":
    unittest.main()
