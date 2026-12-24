"""The job list (data/normalized/jobs.json) leaves out the posting texts, which data/raw/ already holds, and gets them back
when it is read. With them the list reached 89 MB on 2026-12-22; GitHub refuses a file over 100 MB."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pipeline.normalize import normalize_all
from pipeline import storage
from pipeline.storage import read_jobs, read_json, read_list, write_jobs, write_json_atomic, write_list

SRC = {"id": "acme", "company": "Acme", "url": "https://acme.ca/jobs", "default_location": "Calgary, AB"}


def posting(n, text):
    url = f"https://acme.ca/jobs/{n}"
    return {"canonical_url": url, "posting_url": url, "listing_url": "https://acme.ca/jobs", "title": f"Job {n}",
            "first_seen": "2026-12-20T00:00:00Z", "last_seen": "2026-12-22T00:00:00Z", "listed_now": True, "document_text": text}


class PostingTextsStoredOnce(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name) / "data"
        self.list = self.data / "normalized" / "jobs.json"
        self.raw = self.data / "raw" / "acme" / "postings.json"

    def save(self, *posts):
        write_json_atomic(self.raw, {"source_id": "acme", "retrieved_at": "2026-12-22T00:00:00Z", "postings": list(posts)})

    def test_texts_are_left_out_of_the_file_and_put_back_when_read(self):
        self.save(posting(1, "Drive the truck."), posting(2, None))
        self.assertTrue(normalize_all(self.data, [SRC]).wrote)
        self.assertNotIn("Drive the truck", self.list.read_text(encoding="utf-8"))
        self.assertEqual([j["description"] for j in read_jobs(self.list)["jobs"]], ["Drive the truck.", None])
        self.assertFalse(normalize_all(self.data, [SRC]).wrote)                 # nothing changed: not written again

    def test_a_changed_text_is_a_change(self):
        self.save(posting(1, "Old text."))
        normalize_all(self.data, [SRC])
        self.save(posting(1, "New text."))
        self.assertTrue(normalize_all(self.data, [SRC]).wrote)
        self.assertEqual(read_jobs(self.list)["jobs"][0]["description"], "New text.")

    def test_a_list_written_with_texts_becomes_small_by_itself(self):
        self.save(posting(1, "Drive the truck."))
        normalize_all(self.data, [SRC])
        before = read_jobs(self.list)
        write_json_atomic(self.list, before)                                      # as every list was until 2026-12-22
        self.assertIn("Drive the truck", self.list.read_text(encoding="utf-8"))
        self.assertEqual(read_jobs(self.list), before)
        self.assertTrue(normalize_all(self.data, [SRC]).wrote)
        self.assertNotIn("Drive the truck", self.list.read_text(encoding="utf-8"))
        self.assertEqual(read_jobs(self.list)["jobs"], before["jobs"])

    def test_the_list_has_one_job_to_a_line_and_takes_no_room_for_looks(self):
        self.save(posting(1, "Drive the truck."), posting(2, "Conduire à Québec."))
        normalize_all(self.data, [SRC])
        text, doc = self.list.read_text(encoding="utf-8"), read_json(self.list)
        lines = text.splitlines()
        self.assertEqual([json.loads(line.rstrip(","))["job_key"] for line in lines[1:-1]], [j["job_key"] for j in doc["jobs"]])
        self.assertEqual(sorted(doc), ["extractor_version", "generated_at", "jobs"])
        write_json_atomic(self.list, doc)                                         # as it was written until 2026-12-23
        self.assertLess(len(text), len(self.list.read_text(encoding="utf-8")) * .85)
        for jobs in ([], doc["jobs"]):
            write_jobs(self.list, {**doc, "jobs": jobs})
            self.assertEqual(read_json(self.list), {**doc, "jobs": jobs})

    def test_a_text_the_employers_file_does_not_have_stays_in_the_list(self):
        self.save(posting(1, "Drive the truck."))
        normalize_all(self.data, [SRC])
        write_json_atomic(self.list, read_jobs(self.list))
        self.raw.unlink()
        normalize_all(self.data, [SRC])
        self.assertEqual(read_jobs(self.list)["jobs"][0]["description"], "Drive the truck.")

    def test_an_unreadable_employer_file_keeps_the_job(self):
        self.save(posting(1, "Drive the truck."))
        normalize_all(self.data, [SRC])
        good = self.raw.read_text(encoding="utf-8")
        self.raw.write_text("{ broken", encoding="utf-8")
        self.assertEqual(len(normalize_all(self.data, [SRC]).problems), 1)
        self.assertEqual([j["title"] for j in read_jobs(self.list)["jobs"]], ["Job 1"])
        self.raw.write_text(good, encoding="utf-8")                               # repaired: the text is back
        self.assertEqual(read_jobs(self.list)["jobs"][0]["description"], "Drive the truck.")

    def test_a_list_that_is_too_large_for_one_file_goes_on_in_the_next(self):
        self.save(*(posting(n, f"Text {n}, à Québec.") for n in range(40)))
        normalize_all(self.data, [SRC])
        whole, folder = read_jobs(self.list), self.list.parent
        self.assertEqual([p.name for p in folder.iterdir()], ["jobs.json"])        # one file for as long as it fits
        self.list.unlink()
        with patch.object(storage, "PART", 6000):
            self.assertTrue(normalize_all(self.data, [SRC]).wrote)
            names = sorted(p.name for p in folder.iterdir())
            self.assertGreater(len(names), 3)
            self.assertEqual(names, sorted(["jobs.json"] + [f"jobs-{n}.json" for n in range(2, len(names) + 1)]))
            for name in names:
                self.assertLess((folder / name).stat().st_size, 6200)
            self.assertFalse(normalize_all(self.data, [SRC]).wrote)              # and nothing changed: not written again
            self.assertEqual({**read_jobs(self.list), "generated_at": ""}, {**whole, "generated_at": ""})
            self.save(*(posting(n, None) for n in range(3)))                       # much shorter now: the other files are emptied
            normalize_all(self.data, [SRC])
        self.assertEqual(len(read_jobs(self.list)["jobs"]), 3)
        self.assertEqual({(folder / name).read_text(encoding="utf-8") for name in names if name != "jobs.json"}, {'{"jobs": [\n\n]}\n'})

    def test_a_missing_part_is_noticed_and_made_again(self):
        self.save(*(posting(n, None) for n in range(40)))
        with patch.object(storage, "PART", 6000):
            normalize_all(self.data, [SRC])
            (self.list.parent / "jobs-2.json").unlink()
            with self.assertRaisesRegex(ValueError, "jobs-2.json is missing"):     # never a board with some of its jobs gone
                read_jobs(self.list)
            self.assertTrue(normalize_all(self.data, [SRC]).wrote)
        self.assertEqual(len(read_jobs(self.list)["jobs"]), 40)

    def test_a_document_with_two_lists_is_split_too(self):                         # data/matches.json
        file = self.data / "matches.json"
        doc = {"counts": {"matches": 30}, "matches": [{"title": f"M{n} é"} for n in range(30)], "excluded": [{"title": f"X{n}"} for n in range(50)]}
        for part in (100, 250, 333, 10**6):
            with patch.object(storage, "PART", part):
                write_list(file, doc, "matches", "excluded")
            self.assertEqual(read_list(file, "matches", "excluded"), doc)
        self.assertEqual(read_json(file), doc)
        self.assertIsNone(read_list(self.data / "none.json", "matches"))

    def test_the_parts_stay_well_under_what_github_takes(self):
        self.assertLess(storage.PART * 1.1, 100 * 2**20)

    def test_no_list_yet(self):
        self.assertIsNone(read_jobs(self.list))
        self.assertIsNone(read_json(self.list))


if __name__ == "__main__":
    unittest.main()
