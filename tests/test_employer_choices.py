"""The owner's choice of employers to show (pipeline/employer_choices.py)."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pipeline.employer_choices import fingerprint, only_shown, parse, shown_ids
from scripts import build_site
from tests.test_site_data import board, job

SOURCES = [{"id": "acme", "company": "Acme", "official_domain": "www.acme.ca"},
           {"id": "mcmaster", "company": "McMaster University", "official_domain": "mcmaster.ca"},
           {"id": "mcmaster-staff", "company": "McMaster University", "official_domain": "hr.mcmaster.ca"},
           {"id": "quebec", "company": "Ville de Québec", "official_domain": "ville.quebec.qc.ca"}]
ALL = {s["id"] for s in SOURCES}


def ids(rest, *others):
    return shown_ids(SOURCES, parse(json.dumps({"rest": rest, "except": others})))


class EmployerChoices(unittest.TestCase):
    def test_nothing_chosen_shows_everybody(self):
        self.assertEqual(shown_ids(SOURCES, parse("")), ALL)

    def test_an_employer_by_id_domain_or_name(self):
        self.assertEqual(ids("show", "acme"), ALL - {"acme"})
        self.assertEqual(ids("show", "@acme.ca"), ALL - {"acme"})
        self.assertEqual(ids("show", "=villedequebec"), ALL - {"quebec"})
        self.assertEqual(ids("hide"), set())
        self.assertEqual(ids("hide", "acme", "nobody"), {"acme"})

    def test_a_choice_counts_for_every_job_site_of_the_employer(self):
        self.assertEqual(ids("show", "mcmaster"), ALL - {"mcmaster", "mcmaster-staff"})
        self.assertEqual(ids("hide", "@hr.mcmaster.ca"), {"mcmaster", "mcmaster-staff"})

    def test_what_cannot_be_read_is_refused(self):
        for text in ("{", "[]", "{}", '{"rest":"all","except":[]}', '{"rest":"show","except":"acme"}', '{"rest":"show","except":["A b"]}'):
            with self.subTest(text), self.assertRaises(ValueError):
                parse(text)

    def test_the_board_keeps_only_what_is_shown(self):
        jobs = [{"source": "acme", "places": ["Calgary"], "description": "x"}, {"source": "quebec", "places": ["Québec"], "description": ""}]
        board = {"sources": [{"id": s["id"], "name": s["company"], "count": 1} for s in SOURCES], "unsorted": ["acme"], "jobs": jobs,
                 "count": 2, "with_text": 1, "locations": ["Calgary", "Québec"]}
        got = only_shown(board, SOURCES, parse('{"rest":"show","except":["acme"]}'))
        self.assertEqual((got["count"], got["with_text"], got["jobs"], got["locations"], got["unsorted"]), (1, 0, jobs[1:], ["Québec"], []))
        self.assertNotIn("paused", got)
        self.assertEqual(board["count"], 2)
        self.assertTrue(only_shown(board, SOURCES, parse('{"rest":"hide","except":[]}'))["paused"])

    def published(self, out, choices):
        """What visitors can download when the site is built with these choices: every job file, and the board by itself."""
        jobs = [{**job("one", description="Repair buses"), "source": "acme"}, {**job("two", description="Teach pottery"), "source": "quebec"}]
        made = {**board(*jobs), "unsorted": [],
                "sources": [{"id": i, "name": n, "count": 1, "category": "private"} for i, n in (("acme", "Acme"), ("quebec", "Ville"))]}
        with patch.object(build_site, "build_board", return_value=made), patch.object(build_site, "EMPLOYER_CHOICES", choices), \
                patch.object(build_site.health, "report", side_effect=lambda root, data: {"recommendations": [], "open": data["count"]}):
            build_site.build(out)
        files = [p for p in out.rglob("*.json") if not {"ui", "employers"} & set(p.relative_to(out).parts) and p.name not in ("labour.json", "health.json")]
        return "".join(p.read_text(encoding="utf-8") for p in files), json.loads((out / "board.json").read_text(encoding="utf-8"))

    def test_a_hidden_employer_is_in_none_of_the_published_job_files(self):
        with tempfile.TemporaryDirectory() as temp:
            everything, _ = self.published(Path(temp) / "all", "")
            for words in ("Repair buses", "Acme", "Teach pottery"):
                self.assertIn(words, everything)
            choices = '{"rest":"show","except":["acme"]}'
            files, page = self.published(Path(temp) / "some", choices)
            self.assertIn("Teach pottery", files)
            for words in ("Repair buses", "Acme", "acme"):
                self.assertNotIn(words, files)
            self.assertEqual((page["count"], [s["id"] for s in page["sources"]]), (1, ["quebec"]))
            self.assertEqual((Path(temp) / "some/employer-choices.txt").read_text().strip(), fingerprint(choices))
            self.assertEqual(json.loads((Path(temp) / "some/health.json").read_text())["open"], 2)      # the owner still follows its collection

    def test_unreadable_choices_publish_nothing(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(build_site, "EMPLOYER_CHOICES", "{"):
            with self.assertRaises(SystemExit):
                build_site.build(Path(temp) / "site")
            self.assertFalse((Path(temp) / "site").exists())


if __name__ == "__main__":
    unittest.main()
