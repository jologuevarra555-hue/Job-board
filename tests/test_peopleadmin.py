"""PeopleAdmin job sites (pipeline/sources/peopleadmin.py), laid out like the real pages of 2026-12-30."""
import tempfile
import unittest
from types import SimpleNamespace

from pipeline.sources import peopleadmin

HOME = "https://uleth.peopleadmin.ca/postings/search"
SOURCE = {"id": "x", "company": "X", "adapter": "peopleadmin", "url": HOME, "default_location": "Lethbridge, AB"}


def listing(numbers, more=()):
    items = "".join(f'<div class="job-item job-item-posting" data-posting-title="Clerk {n}"><h3><a href="/postings/{n}">Clerk {n}</a></h3>'
                    f'<span class="job-actions"><a href="/postings/{n}">View Details</a></span></div>' for n in numbers)
    pages = "".join(f'<a href="/postings/search?page={p}">{p}</a>' for p in more)
    return f'<body id="postings_search"><div id="search_results">{items}</div>{pages}</body>'


def job(**changed):
    facts = {"Job Title": "Clerk", "Position Details": "<p>" + "Helps students. " * 20 + "</p>", "Campus": "Calgary", "Employment Group": "AUPE",
             "Starting Salary Range (at 1.0 FTE)": "$50,000 - $60,000", "Open Date": "12/18/2026", "Close Date": "01/15/2027", **changed}
    return "<h2>Posting Details</h2><table>" + "".join(f"<tr><th>{k}</th><td>{v}</td></tr>" for k, v in facts.items()) + "</table>"


class PeopleAdmin(unittest.TestCase):
    def test_the_list_and_its_next_page(self):
        rows, following = peopleadmin.parse_list(listing([1, 2], more=[2, 3]), HOME + "?page=1")
        self.assertEqual(rows[0], {"url": "https://uleth.peopleadmin.ca/postings/1", "job_id": "1", "title": "Clerk 1"})
        self.assertEqual((len(rows), following), (2, 2))
        self.assertIsNone(peopleadmin.parse_list(listing([3], more=[1, 2]), HOME + "?page=3")[1])

    def test_one_job(self):
        got = peopleadmin.parse_job(job(), "AB")
        self.assertEqual((got["location"], got["salary_text"], got["closing_date"], got["posted_date"]),
                         ("Calgary, AB", "$50,000 - $60,000", "2027-01-15", "2026-12-18"))
        self.assertIn("\n\nPosition Details\nHelps students.", got["text"])
        self.assertNotIn("Job Title", got["text"])
        self.assertIsNone(peopleadmin.parse_job(job(Campus="Main campus"), "AB")["location"])
        self.assertIsNone(peopleadmin.parse_job(job(**{"Close Date": ""}), "AB").get("closing_date"))

    def test_a_changed_page_is_an_error(self):
        for html in ("<p>Nothing</p>", '<div class="job-item">Clerk</div>'):
            with self.assertRaises(peopleadmin.ParseError):
                peopleadmin.parse_list(html, HOME)
        with self.assertRaises(peopleadmin.ParseError):
            peopleadmin.parse_job("<p>This posting is closed</p>")

    def test_every_page_of_the_list_is_read(self):
        pages = {HOME + "?page=1": listing([1, 2], more=[2]), HOME + "?page=2": listing([3], more=[1])}
        asked = []

        def fetch(url, **kw):
            asked.append(url)
            return SimpleNamespace(body=pages.get(url, job()).encode(), sha256="s", final_url=url, url=url)
        with tempfile.TemporaryDirectory() as tmp:
            r = peopleadmin.fetch_source(SOURCE, tmp, fetch_fn=fetch, robots_fn=lambda u: True, sleep=lambda s: None)
        self.assertEqual((r.status, len(r.postings), len(asked)), ("ok", 3, 5))
        self.assertTrue(all(p["listed_now"] and p["document_text"] for p in r.postings))


if __name__ == "__main__":
    unittest.main()
