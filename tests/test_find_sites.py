"""scripts/find_sites.py: only links from the employer's official site count, and hiring systems are recognised."""
import importlib.util
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location("find_sites", Path(__file__).resolve().parent.parent / "scripts" / "find_sites.py")
fs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fs)


class FindSites(unittest.TestCase):
    def test_official_domain(self):
        self.assertTrue(fs.official("www.toronto.ca", "toronto.ca"))
        self.assertTrue(fs.official("jobs.toronto.ca", "toronto.ca"))
        self.assertFalse(fs.official("toronto.ca.evil.com", "toronto.ca"))
        self.assertFalse(fs.official("faketoronto.ca", "toronto.ca"))

    def test_career_links_keep_official_and_known_systems_only(self):
        html = ('<a href="/careers">Careers</a><a href="https://scam-jobs.example/apply">Jobs here</a>'
                '<a href="https://td.wd3.myworkdayjobs.com/TD_Bank_Careers">Search jobs</a><a href="/news">News</a>')
        got = fs.career_links(html, "https://www.td.com/", "td.com")
        self.assertEqual(got[0], "https://td.wd3.myworkdayjobs.com/TD_Bank_Careers")
        self.assertIn("https://www.td.com/careers", got)
        self.assertFalse(any("scam-jobs" in u for u in got))
        self.assertFalse(any("news" in u for u in got))

    def test_detect(self):
        names = lambda html, url="https://x.ca/": [p["platform"] for p in fs.detect(html, url)]
        self.assertEqual(names("", "https://ucalgary.wd3.myworkdayjobs.com/careers"), ["workday"])
        self.assertIn("taleo", names('<a href="https://tbs.taleo.net/careersection/2/jobsearch.ftl">x</a>'))
        self.assertIn("schema_jobposting", names('{"@type": "JobPosting"}'))
        self.assertEqual(names("<p>hello</p>"), [])


if __name__ == "__main__":
    unittest.main()
