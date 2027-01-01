"""The board's data as the published site serves it (pipeline/site_data.py): what Job Lens filters by, the packed list, the
posting text files and the word lists behind the search, and how all of that adjusts to the size of the board. ui/board.js
(unpack, jobsWith) reads them the same way as here."""
import base64
import gzip
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pipeline import site_data


def job(key, **more):
    return {"key": key, "url": key, "title": "Clerk", "source": "calgary", "company": "City of Calgary", "location": "Calgary, AB",
            "regions": {"AB": ["Calgary"]}, "places": ["Calgary"], "employment": "", "salary": "", "department": "", "closing_date": None, "closing_text": "",
            "first_seen": "2026-12-01", "unsure": "", "description": "", **more}


def board(*jobs):
    return {"kind": "board", "made": "2026-12-23T00:00:00", "today": "2026-12-23", "count": len(jobs), "provinces": {"AB": "Alberta"},
            "with_text": sum(bool(j["description"]) for j in jobs), "locations": [], "hidden": [], "jobs": list(jobs),
            "sources": [{"id": "calgary", "name": "City of Calgary", "count": len(jobs)}, {"id": "bell", "name": "Bell", "count": 0}]}


def read(path):
    """One of the data files, packed or not, with the numbers that JSON turned into names made numbers again."""
    body = path.read_bytes()
    value = json.loads(gzip.decompress(body) if body[:2] == b"\x1f\x8b" else body)
    if "columns" in value:
        value["columns"] = {k: {int(n): v for n, v in c.items()} if isinstance(c, dict) else c for k, c in value["columns"].items()}
    return value


def unpack(columns, board):
    """What ui/board.js makes of the columns."""
    c = columns
    of = lambda column, n: column[0][column[1][n]]      # noqa: E731
    jobs = []
    for n, title in enumerate(c["title"]):
        key = of(c["key"][0], n) + c["key"][1][n]
        url = c["url"].get(n, key)
        j = {"key": key, "url": url, "title": title, "source": board["sources"][c["source"][n]]["id"],
             "types": [t for i, t in enumerate(board["types"]) if c["types"][n] >> i & 1], "edu": board["education"][c["edu"][n]],
             "unsure": c["unsure"].get(n, "")}
        for field in ("company", "location", "regions", "employment", "salary", "department", "closing_date", "closing_text", "first_seen"):
            j[field] = of(c[field], n)
        for field in ("email", "check", "lang", "browser_checked"):
            if n in c[field]:
                j[field] = c[field][n]
        if n in c["apply_url"]:
            link = c["apply_url"][n]
            j["apply_url"] = url[:link[0]] + link[1] if link else url
        if n in c["filled"]:
            j["filled"] = True
        jobs.append(j)
    return jobs


def the_list(out):
    """(board.json, every job in it and in board/)"""
    board = read(out / "board.json")
    parts = [read(out / "board" / f"{n:03x}.json") for n, _ in enumerate(board["parts"], 1)]
    assert all(p["stamp"] == board["stamp"] for p in parts)
    return board, [j for p in [board, *parts] for j in unpack(p["columns"], board)]


def text_of(out, key):
    count = len(read(out / "board.json")["text"])
    return read(out / "text" / f"{site_data.part_of(key, count):03x}.json").get(key, "")


def found(out, typed):
    """The numbers of the jobs that the page finds for a typed word in the posting texts, as ui/board.js jobsWith does."""
    search = read(out / "board.json")["search"]
    letters = 3
    while letters < len(typed) and typed[:letters] in search["deep"]:
        letters += 1
    part = read(out / "search" / f"{site_data.part_of(typed[:letters], search['parts']):03x}.json")
    jobs = set()
    for word, steps in zip(part["words"], part["jobs"]):
        if word == typed or len(typed) > 2 and word.startswith(typed):
            jobs |= set(site_data._numbers(base64.b64decode(steps)))
    return sorted(jobs)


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
                salary="$30 per hour", email="a@x.ca", closing_date="2026-12-31", unsure="more:BC", employment="Casual"),
            job("https://y.ca/3", description="nurse, this position has been filled", apply_url="https://y.ca/apply", lang="fr")]

    def published(self, *jobs, **how):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        out = Path(tmp.name)
        site_data.publish(board(*jobs), out, **how)
        return out

    def test_the_packed_list_gives_every_job_back(self):
        want = [{k: v for k, v in j.items() if k not in ("description", "places")} for j in site_data.with_facets(board(*self.JOBS))["jobs"]]
        same = job("https://y.ca/4", apply_url="https://y.ca/4")
        for packed in (False, True):
            out = self.published(*self.JOBS, same, packed=packed)
            packed_board, jobs = the_list(out)
            self.assertEqual(jobs[:3], want)
            self.assertEqual(jobs[3]["apply_url"], jobs[3]["url"])
            self.assertEqual(packed_board["columns"]["textless"], [1, 3])
            self.assertEqual(packed_board["packed"], packed)
            self.assertNotIn("Montréal", (out / "board.json").read_text(encoding="utf-8"))
            for n, j in enumerate(self.JOBS):
                self.assertEqual(text_of(out, j["key"]), j["description"])
            self.assertEqual(found(out, "nurse"), [0, 2])

    def test_employers_without_open_jobs_are_not_published(self):
        """They take room in the file every visitor downloads first, and no page shows them."""
        whole = board(job("https://x.ca/1"))
        whole["sources"].reverse()                                   # the employer without jobs stands first: the jobs keep their own employer
        with patch.dict(globals(), board=lambda *_: whole):
            out = self.published(job("https://x.ca/1"))
        packed, got = the_list(out)
        self.assertEqual([s["id"] for s in packed["sources"]], ["calgary"])
        self.assertEqual(got[0]["source"], "calgary")
        self.assertEqual(len(whole["sources"]), 2)                   # the board itself stays whole

    def test_a_long_list_comes_in_parts_in_the_same_order(self):
        jobs = [job(f"https://x.ca/{n}", title=f"Job {n % 7}", first_seen=f"2026-12-{1 + n % 5:02}") for n in range(23)]
        with patch.object(site_data, "FIRST_JOBS", 4), patch.object(site_data, "LIST_JOBS", 5):
            out = self.published(*jobs)
            again = self.published(*jobs[::-1])
        packed, got = the_list(out)
        self.assertEqual(len(packed["parts"]), 4)
        self.assertEqual([j["key"] for j in got], [j["key"] for j in jobs])
        self.assertEqual(packed["towns"], ["AB|Calgary"])
        self.assertNotEqual(packed["stamp"], read(again / "board.json")["stamp"])        # another order: another list
        newest = read(out / "newest.json")
        self.assertEqual(newest["stamp"], packed["stamp"])
        steps = base64.b64decode(newest["order"])
        order = [int.from_bytes(steps[n:n + 3], "big") for n in range(0, len(steps), 3)]
        self.assertEqual(order, sorted(range(23), key=lambda n: (-(n % 5), n % 7, n)))         # latest day first, then by title

    def test_text_files_keep_their_version(self):
        with tempfile.TemporaryDirectory() as one, tempfile.TemporaryDirectory() as two:      # another job elsewhere leaves the others alone
            before = site_data.write_text(self.JOBS, Path(one))
            more = site_data.write_text(self.JOBS + [job("https://z.ca/9", description="New")], Path(two))
        changed = [n for n, (a, b) in enumerate(zip(before, more)) if a != b]
        self.assertEqual(changed, [site_data.part_of("https://z.ca/9", len(before))])

    def test_the_search_finds_words_in_posting_text(self):
        out = self.published(*self.JOBS)
        self.assertEqual(found(out, "nurse"), [0, 2])
        self.assertEqual(found(out, "nurs"), [0, 2])
        self.assertEqual(found(out, "montréal"), [0])
        self.assertEqual(found(out, "welder"), [])             # only in a title, which the page has already
        self.assertRegex(read(out / "board.json")["search"]["version"], r"^[0-9a-f]{12}$")

    def test_a_large_group_of_words_is_split_up_and_still_finds_the_same(self):
        said = ["program", "programs", "programmer analyst", "project", "professional", "pro", "progress", "nurse", "prog pro", "a hr clerk"]
        jobs = [job(f"k{n}", description=said[n * 7 % 10] + (" manager" if n % 3 else "")) for n in range(60)]
        typed = ("p", "pr", "pro", "prog", "progr", "program", "programs", "programmer", "proj", "prof", "progress", "nurse", "man", "hr", "zzz", "prox")
        whole = self.published(*jobs)
        with patch.object(site_data, "SEARCH_GROUP", 30):
            split = self.published(*jobs)
        self.assertEqual(read(whole / "board.json")["search"]["deep"], [])
        self.assertTrue({"pro", "prog", "progr"} <= set(read(split / "board.json")["search"]["deep"]))
        for word in typed:
            want = [n for n, j in enumerate(jobs) if any(w == word or len(word) > 2 and w.startswith(word) for w in j["description"].split())]
            self.assertEqual(found(whole, word), want, word)
            self.assertEqual(found(split, word), want, word)

    def test_large_gaps_between_jobs_are_kept(self):
        jobs = [job(f"k{n}", description="rare" if n in (0, 1, 130, 20000) else "") for n in range(20001)]
        self.assertEqual(found(self.published(*jobs), "rare"), [0, 1, 130, 20000])         # (this many jobs are shared between processors)

    def test_more_jobs_make_more_files_not_larger_ones(self):
        self.assertEqual([site_data._parts(total, 300_000) for total in (0, 4_800_000, 4_800_001, 287_000_000, 1_150_000_000)], [16, 16, 32, 1024, 4096])

    def test_the_files_are_packed_by_themselves_when_the_site_nears_its_limit(self):
        jobs = [job(f"k{n}", description=f"Posting number {n}. " + "The same long story again. " * 40) for n in range(50)]
        roomy = self.published(*jobs)
        with patch.object(site_data, "SITE_LIMIT", 60_000), patch.object(site_data, "OTHER_FILES", 1000):
            tight = self.published(*jobs)
        self.assertEqual([read(out / "board.json")["packed"] for out in (roomy, tight)], [False, True])
        size = lambda out: sum(p.stat().st_size for p in (out / "text").iterdir())       # noqa: E731
        self.assertLess(size(tight), size(roomy) / 3)
        self.assertEqual(text_of(tight, "k7"), jobs[7]["description"])

    def test_the_owner_hears_of_it_only_when_nothing_more_can_be_done_automatically(self):
        fit = {"jobs": 60_000, "size": 386_000_000, "limit": 10**9, "roomFor": 400_000.0}
        self.assertEqual(site_data.advice(fit), [])
        told = site_data.advice({**fit, "jobs": 300_000, "size": 800_000_000})
        self.assertEqual(len(told), 1)
        self.assertIn("300,000 jobs in 800 MB", told[0]["why"])

    def test_the_page_picks_files_with_the_same_checksum(self):
        """CRC-32 of the name in UTF-8, as ui/board.js partOf: a known value, so neither side can change alone."""
        self.assertEqual(site_data.part_of("123456789", 1 << 32), 0xCBF43926)
        self.assertIn("0xEDB88320", (Path(site_data.__file__).parent.parent / "ui" / "board.js").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
