"""The board's data as the published site serves it (pipeline/site_data.py): what Job Lens filters by, the packed list, the
posting text files and the word lists behind the search. ui/board.js (unpack, jobsWith) reads them the same way as here."""
import base64
import json
import tempfile
import unittest
from pathlib import Path

from pipeline import site_data


def job(key, **more):
    return {"key": key, "url": key, "title": "Clerk", "source": "calgary", "company": "City of Calgary", "location": "Calgary, AB",
            "regions": {"AB": ["Calgary"]}, "places": ["Calgary"], "employment": "", "salary": "", "department": "", "closing_date": None, "closing_text": "",
            "first_seen": "2026-12-01", "unresolved": False, "description": "", **more}


def board(*jobs):
    return {"kind": "board", "made": "2026-12-23T00:00:00", "today": "2026-12-23", "count": len(jobs), "provinces": {"AB": "Alberta"},
            "with_text": sum(bool(j["description"]) for j in jobs), "locations": [], "hidden": [], "jobs": list(jobs),
            "sources": [{"id": "calgary", "name": "City of Calgary", "count": len(jobs)}, {"id": "bell", "name": "Bell", "count": 0}]}


def unpack(packed):
    """What ui/board.js makes of board.json."""
    c = packed["columns"]
    of = lambda column, n: column[0][column[1][n]]      # noqa: E731
    jobs = []
    for n, title in enumerate(c["title"]):
        key = of(c["key"][0], n) + c["key"][1][n]
        j = {"key": key, "url": c["url"].get(n, key), "title": title, "source": packed["sources"][c["source"][n]]["id"],
             "types": [t for i, t in enumerate(packed["types"]) if c["types"][n] >> i & 1], "edu": packed["education"][c["edu"][n]],
             "unresolved": n in c["unresolved"]}
        for field in ("company", "location", "regions", "employment", "salary", "department", "closing_date", "closing_text", "first_seen"):
            j[field] = of(c[field], n)
        for field in ("email", "apply_url", "check", "lang", "browser_checked"):
            if n in c[field]:
                j[field] = c[field][n]
        if n in c["filled"]:
            j["filled"] = True
        jobs.append(j)
    return jobs


class Facets(unittest.TestCase):
    def types(self, employment="", title="", text=""):
        return site_data.job_types(employment.lower(), title.lower(), text.lower())

    def test_job_types_come_from_the_title_the_type_and_the_lines_that_name_it(self):
        self.assertEqual(self.types("Regular Full Time"), ["Permanent", "Full-time"])
        self.assertEqual(self.types(title="Nurse (Casual)"), ["Casual"])
        self.assertEqual(self.types(text="About us\nEmployment type: Temporary, part-time\nApply soon"), ["Part-time", "Temporary"])
        self.assertEqual(self.types(text="Status - Fixed term"), ["Fixed-term contract"])
        self.assertEqual(self.types(title="Software Co-op"), ["Internship/co-op"])

    def test_a_passing_mention_is_not_a_job_type(self):
        self.assertEqual(self.types(text="We hire casual, permanent and contract workers all year."), [site_data.OTHER_TYPE])
        self.assertEqual(self.types(title="Drafter"), [site_data.OTHER_TYPE])           # "ft" inside a word

    def test_education_is_the_first_that_is_required(self):
        for text, want in (("Grade 12 required.", "High school"),
                           ("A college diploma in business.", "Certificate or diploma"),
                           ("Bachelor's degree in science.", "Bachelor’s degree"),
                           ("Master's degree in social work.", "Master’s degree"),
                           ("PhD in physics.", "Doctorate"),
                           ("No formal education needed.", "No formal education"),
                           ("You like people.", site_data.NO_EDUCATION)):
            self.assertEqual(site_data.education(text.lower()), want, text)

    def test_education_that_is_only_nice_to_have_does_not_count(self):
        self.assertEqual(site_data.education("a bachelor's degree is an asset. high school diploma needed."), "High school")
        self.assertEqual(site_data.education("phd preferred"), site_data.NO_EDUCATION)

    def test_every_pattern_can_begin_with_a_word_that_is_looked_for(self):
        """The quick look for plain words must not miss anything the patterns would find."""
        self.assertEqual(set(site_data._EDUCATION_STARTS), set(site_data.EDUCATION))
        for name, said in (("High school", "secondary school graduation"), ("High school", "grade xii"),
                           ("Certificate or diploma", "post-secondary diploma"), ("Certificate or diploma", "trade certificate"),
                           ("Certificate or diploma", "journeyperson certificate"), ("Bachelor’s degree", "university degree"),
                           ("Bachelor’s degree", "degree in arts"), ("Doctorate", "doctoral degree"), ("Doctorate", "ph.d in law"),
                           ("No formal education", "no degree, certificate or diploma")):
            self.assertEqual(site_data.education(said), name, said)

    def test_filled_postings_are_marked(self):
        self.assertTrue(site_data.facets(job("a", description="Sorry, This position has been filled."))["filled"])
        self.assertNotIn("filled", site_data.facets(job("a", description="Open")))


class PublishedFiles(unittest.TestCase):
    JOBS = [job("https://x.ca/jobs/1", description="Registered Nurse. Nursing in Montréal!"),
            job("https://x.ca/jobs/2", url="https://x.ca/en/2", title="Welder", source="bell", company="Bell", regions={"AB": ["Calgary"], "BC": []},
                salary="$30 per hour", email="a@x.ca", closing_date="2026-12-31", unresolved=True, employment="Casual"),
            job("https://y.ca/3", description="nurse, this position has been filled", apply_url="https://y.ca/apply", lang="fr")]

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = Path(cls.tmp.name)
        site_data.publish(board(*cls.JOBS), cls.out)
        cls.packed = json.loads((cls.out / "board.json").read_text(encoding="utf-8"))
        cls.packed["columns"] = {k: {int(n): v for n, v in c.items()} if isinstance(c, dict) else c for k, c in cls.packed["columns"].items()}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def words(self, word):
        """The numbers of the jobs whose posting text has this word, read as ui/board.js does."""
        part = json.loads((self.out / "search" / f"{site_data.part_of(word[:3], site_data.SEARCH_PARTS):03x}.json").read_text(encoding="utf-8"))
        if word not in part["words"]:
            return []
        found, at, step, shift = [], -1, 0, 0
        for byte in base64.b64decode(part["jobs"][part["words"].index(word)]):
            step |= (byte & 127) << shift
            shift += 7
            if byte < 128:
                at += step
                found.append(at)
                step = shift = 0
        return found

    def test_the_packed_list_gives_every_job_back(self):
        want = [{k: v for k, v in j.items() if k not in ("description", "places")} for j in site_data.with_facets(board(*self.JOBS))["jobs"]]
        self.assertEqual(unpack(self.packed), want)
        self.assertEqual(self.packed["columns"]["textless"], [1])
        self.assertNotIn("Montréal", (self.out / "board.json").read_text(encoding="utf-8"))

    def test_text_files_hold_the_text_and_keep_their_version(self):
        for j in self.JOBS:
            part = json.loads((self.out / "text" / f"{site_data.part_of(j['key'], site_data.TEXT_PARTS):03x}.json").read_text(encoding="utf-8"))
            self.assertEqual(part.get(j["key"], ""), j["description"])
        with tempfile.TemporaryDirectory() as again:           # another job elsewhere leaves the other files alone
            more = site_data.write_text(self.JOBS + [job("https://z.ca/9", description="New")], Path(again))
        changed = [n for n, (a, b) in enumerate(zip(self.packed["text"], more)) if a != b]
        self.assertEqual(changed, [site_data.part_of("https://z.ca/9", site_data.TEXT_PARTS)])

    def test_the_search_finds_words_in_posting_text(self):
        self.assertEqual(self.words("nurse"), [0, 2])
        self.assertEqual(self.words("montréal"), [0])
        self.assertEqual(self.words("welder"), [])             # only in a title, which the page has already
        self.assertEqual(self.packed["search"]["parts"], site_data.SEARCH_PARTS)
        self.assertRegex(self.packed["search"]["version"], r"^[0-9a-f]{12}$")

    def test_large_gaps_between_jobs_are_kept(self):
        jobs = [job(f"k{n}", description="rare" if n in (0, 1, 130, 20000) else "") for n in range(20001)]
        with tempfile.TemporaryDirectory() as tmp:
            site_data.write_search(jobs, Path(tmp))
            keep, self.out = self.out, Path(tmp)
            try:
                self.assertEqual(self.words("rare"), [0, 1, 130, 20000])
            finally:
                del self.out
        self.assertEqual(self.out, keep)

    def test_the_page_picks_files_with_the_same_checksum(self):
        """CRC-32 of the name in UTF-8, as ui/board.js partOf: a known value, so neither side can change alone."""
        self.assertEqual(site_data.part_of("123456789", 1 << 32), 0xCBF43926)
        self.assertIn("0xEDB88320", (Path(site_data.__file__).parent.parent / "ui" / "board.js").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
