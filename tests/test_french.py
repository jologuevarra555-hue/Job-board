"""French postings (pipeline/french.py): which ones are marked "French" on the board, and the pay they name."""
import gzip
import hashlib
import json
import re
import tempfile
import unittest
from datetime import date
from pathlib import Path

from pipeline.board import build_board
from pipeline.french import language, pay
from pipeline.web import ui_file
from scripts import build_site

ROOT = Path(__file__).resolve().parent.parent
FRENCH = ("La Ville est à la recherche d'une personne pour le poste de commis à la bibliothèque. Vous travaillerez avec une équipe "
          "dynamique et vous participerez à l'organisation des collections.\nNous offrons un horaire flexible, des vacances et un "
          "régime de retraite. Les personnes intéressées peuvent transmettre leur candidature avant la date limite.")
ENGLISH = ("The Town is looking for a library clerk to join our team. You will work with the public and help to organize the "
           "collections of the library.\nWe offer a flexible schedule, vacation and a pension plan. If you are interested in this "
           "position, please send your resume to the address below before the closing date.")


class Language(unittest.TestCase):
    def test_a_posting_in_french(self):
        self.assertEqual(language("Commis", FRENCH), "fr")

    def test_a_posting_in_english_is_not(self):
        self.assertEqual(language("Library Clerk", ENGLISH), "")
        self.assertEqual(language("Teacher, École Notre-Dame des Monts", ENGLISH), "")       # French names in it

    def test_a_posting_written_in_both_languages_is_not_marked_french(self):
        self.assertEqual(language("Library Clerk", ENGLISH + "\n" + FRENCH), "both")

    def test_a_french_job_under_an_english_introduction_is(self):
        self.assertEqual(language("Commis à la bibliothèque", ENGLISH + "\n" + FRENCH), "fr")

    def test_without_a_text_the_title_decides(self):
        for title in ("Associé des ventes", "Technicien(ne) en carrosserie automobile", "Agent des Ventes (Montréal Centre)"):
            self.assertEqual(language(title, ""), "fr", title)
        for title in ("Clerk", "Conseiller aux opérations / Operations Advisor", "Personal Banker - Dollard-des-Ormeaux - Full Time", ""):
            self.assertEqual(language(title, ""), "", title)


class Pay(unittest.TestCase):
    def test_ways_french_postings_write_pay(self):
        for text, shown in {
            "Salaire\n37,50 à 76,43 $/h": "$37.50 to $76.43 an hour",
            "Taux horaire : 27,75 $ à 34,70 $.": "$27.75 to $34.70 an hour",
            "un salaire variant entre 23 $ et 28 $ de l’heure": "$23.00 to $28.00 an hour",
            "entre 45,34 $ et 54,15 $ l¿heure": "$45.34 to $54.15 an hour",
            "16,60$ - 19,05$ (per hour / de l’heure)": "$16.60 to $19.05 an hour",
            "Échelle des salaires horaires: $16,60-$20,75 / Heure": "$16.60 to $20.75 an hour",
            "Salaire : 38.66$ / hrs à 42.79$ / hrs*": "$38.66 to $42.79 an hour",
            "Salaire à $22.61/heure + primes applicables": "$22.61 an hour",
            "Salaire / 72\u00a0642,70 $ à 121\u202f070,30 $": "$72,642.70 to $121,070.30 a year",
            "Salaire : De 45 500 $/an à 60 000 $/an (selon l’expérience)": "$45,500 to $60,000 a year",
            "SALAIRE: Classe 6 – 50036.57$ à 76979.33$ / année": "$50,036.57 to $76,979.33 a year",
            "L’échelle salariale pour ce poste est de 58,000 $ à 102,000 $.": "$58,000 to $102,000 a year",
            "La rémunération varie entre 54,800.00 $ CA et 68,500.00 $ CA.": "$54,800 to $68,500 a year",
            "Salaire : de $$70 100,00–$$87 600,00 .": "$70,100 to $87,600 a year",
            "Traitement : \nEntre 88 161$ et 110 201$ ": "$88,161 to $110,201 a year",
            "où le minimum annuel de cette classe est de 107 494.31$ et où le maximum est de 142 562.88$": "$107,494.31 to $142,562.88 a year",
        }.items():
            self.assertEqual(pay(text), shown, text)

    def test_the_range_with_its_unit_is_chosen_over_other_amounts(self):
        self.assertEqual(pay("Salaire débutant à 25,34 $/h\nPrime de soir de 3,00 $/h\nSalaire : 26,27 $ à 28,49 $/heure"),
                         "$26.27 to $28.49 an hour")

    def test_amounts_that_are_not_the_pay(self):
        for text in ("Primes de soir et de nuit de 1 à 3 $ selon l’horaire", "Prime de référencement de 25 $/heure",
                     "Programme REER pouvant aller jusqu’à 4 000$/an", "des revenus de 16,1 milliards $", "Bourse de 3000 $",
                     "un taux d'embauche de 0,40$ de plus que le salaire minimum", "crédit café de 100 $ par mois",
                     "Salaire : 21,00 $ par jour", "Salaire horaire de XX $/h", "les comptes de 50 000 $ et plus", ""):
            self.assertEqual(pay(text), "", text)


class OnTheBoard(unittest.TestCase):
    def build(self, **fields):
        job = {"job_key": "https://a/1", "source_id": "edmonton", "title": "Commis", "company": "Ville", "location": "Lévis, QC",
               "listed_now": True, "posting_url": "https://jobs.alberta.ca/1", "first_seen": "2026-12-10T00:00:00+00:00", **fields}
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "jobs.json"
            file.write_text(json.dumps({"jobs": [job]}))
            return build_board(ROOT, date(2026, 12, 14), file)["jobs"][0]

    def test_a_french_posting_is_marked_and_shows_its_pay(self):
        j = self.build(description=FRENCH + "\nSalaire : 25,50 $ à 31,20 $ de l’heure")
        self.assertEqual((j["lang"], j["salary"]), ("fr", "$25.50 to $31.20 an hour"))

    def test_pay_the_employers_site_gave_stays(self):
        j = self.build(description=FRENCH + "\nSalaire : 25,50 $ de l’heure", salary_text="Up to $26.35 an hour")
        self.assertEqual(j["salary"], "Up to $26.35 an hour")
        self.assertEqual(self.build(description=FRENCH, salary_text="39.03 to 48.78 per hour")["salary"], "$39.03 to $48.78 per hour")

    def test_an_english_posting_is_not_marked(self):
        j = self.build(title="Library Clerk", description=ENGLISH + "\nSalary: $25.50 per hour")
        self.assertNotIn("lang", j)
        self.assertEqual(j["salary"], "$25.50 an hour")          # read by pipeline/pay.py


class Translator(unittest.TestCase):
    """The "Translate to English" button (ui/translate.js). e2e/board_check.py presses it in a real browser."""

    def test_its_files_are_the_ones_it_expects(self):
        script = (ROOT / "ui" / "translate.js").read_text(encoding="utf-8")
        notice = (ROOT / "ui" / "translate.txt").read_text(encoding="utf-8")
        files = re.findall(r'^  (\w+): \[(\d+), "([0-9a-f]{64})"\]', script, re.M)
        self.assertEqual([name for name, _, _ in files], ["engine", "model", "words", "vocab"])
        for name, size, digest in files:
            packed = (ROOT / "ui" / f"translate-{name}.gz").read_bytes()
            self.assertEqual((len(packed), hashlib.sha256(gzip.decompress(packed)).hexdigest()), (int(size), digest), name)
            self.assertIn(digest, notice)

    def test_every_part_is_published_and_served_locally(self):
        for name in ("translate.js", "translate-engine.js", "translate-engine.gz", "translate-model.gz", "translate-words.gz",
                     "translate-vocab.gz", "translate.txt"):
            self.assertIn(name, build_site.UI_FILES)
            if not name.endswith(".txt"):
                self.assertIsNotNone(ui_file(name), name)

    def test_the_page_itself_gains_no_new_rights(self):
        self.assertNotIn("wasm", build_site.CSP)
        self.assertNotIn("http", (ROOT / "ui" / "translate.js").read_text(encoding="utf-8"))      # it fetches its own files only


if __name__ == "__main__":
    unittest.main()
