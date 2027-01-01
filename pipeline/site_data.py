"""The board's data as the published site serves it (scripts/build_site.py), shaped so the page stays quick however many
jobs there are. Everything that needs a job's full posting text, or all of the jobs at once, is worked out here, once,
instead of in every visitor's browser:

    facets(job)             what Job Lens filters by: the job types and the education a posting asks for, and whether it says
                            it has been filled
    publish(board, out)     writes all of the files below for a board into the site's folder and says how they were set up
    pack(board, jobs)       jobs as columns, each repeated value (an employer, a town, a date) written once. ui/board.js
                            (unpack) turns them back into jobs. No posting text.
    write_list(...)         board.json: everything about the board plus the first jobs, so the page can show them at once, and
                            board/001.json ...: the rest, a few thousand jobs at a time. newest.json: the order of "New posts".
    write_text(jobs, out)   text/000.json ...: the posting text, {job key: text}, in many small files. The page fetches the
                            one that holds the posting being opened.
    write_search(jobs, out) search/000.json ...: which jobs' posting text has which word, in many small files. The page
                            fetches the one for the word being typed.

A job's text file and a word's search file are picked by a checksum (part_of), which ui/board.js works out the same way.

Nothing here is set to a fixed number of files. Every time the site is published, the settings are chosen again from how much
there is that day, to keep each thing a visitor waits for about as large as it is now (the limits below): more jobs make more
files, not larger ones; a group of words that has become large is split up; and when the site nears the size GitHub Pages
allows, the files are packed (gzip) and take a third of the room. board.json tells the page what was chosen.
"""
import base64
import gzip
import hashlib
import json
import re
import zlib
from collections import defaultdict
from os.path import commonprefix
from pathlib import Path

from .gazetteer import CITY_OF
from .workers import spread

FIRST_JOBS = 2000                  # in board.json itself: the first screens, on a phone's connection in a moment
LIST_JOBS = 10000                  # in each file of board/: a slow phone takes one in without a hitch
TEXT_FILE = 300_000                # about how large a file of text/ may be on average, in bytes...
SEARCH_FILE = 48_000               # ...and one of search/
SEARCH_GROUP = 200_000             # words that begin alike ("pro...") and take more than this are split up by one more letter
SITE_LIMIT = 1_000_000_000         # GitHub Pages' limit for a whole site
PACK_FROM = 0.7                    # the files are packed once the site would fill this much of it (a browser from before 2023
                                   # cannot read them then: it still shows the first jobs, with their links)
OTHER_FILES = 40_000_000           # the page, its pictures and the translator (about 28 MB) and the health report, with some room

FILLED = "this position has been filled"      # the page skips these for the desktop preview
OTHER_TYPE = "Others"
NO_EDUCATION = "Not specified"
# In the order Job Lens lists them. A posting can have several types, and gets the first education that fits.
# All of these read text in small letters.
TYPES = {
    "Permanent": r"permanent|regular|continuing",
    "Full-time": r"full[\s-]?time|ft",
    "Part-time": r"part[\s-]?time|pt",
    "Temporary": r"temp(?:orary)?",
    "Casual": r"casual",
    "Contract": r"contract",
    "Seasonal": r"seasonal",
    "Fixed-term contract": r"fixed[\s-]?term",
    "Apprenticeship": r"apprentice(?:ship)?",
    "Freelance": r"freelanc(?:e|er)",
    "Internship/co-op": r"intern(?:ship)?|co-?op",
}
EDUCATION = {
    "No formal education": r"no (?:formal education|degree, certificate or diploma|education required)",
    "High school": r"high school (?:diploma|graduation|completion|certificate)|grade (?:12|xii)\b|"
                   r"secondary school (?:diploma|graduation)",
    "Certificate or diploma": r"\b(?:college diploma|diploma in|post.secondary (?:certificate|diploma)|trade certificate|"
                              r"journeyperson certificate)",
    # "master's degree in ..." does not also ask for a bachelor's "degree in"
    "Bachelor’s degree": r"\b(?:bachelor|undergraduate degree|university degree|"
                         r"(?<!master )(?<!masters )(?<!master's )(?<!master’s )(?<!doctoral )degree in)",
    "Master’s degree": r"\bmaster['’]?s? degree",
    "Doctorate": r"\b(?:ph\.?d\b|doctorate|doctoral degree)",
}
_TYPES = [(name, re.compile(rf"\b(?:{p})\b", re.A)) for name, p in TYPES.items()]
_EDUCATION = [(name, re.compile(p, re.A)) for name, p in EDUCATION.items()]
# How each of those patterns can begin, and how the lines of a posting that say what kind of job it is begin. These plain words
# are looked for first: that is much quicker than a pattern over hundreds of megabytes of text.
_EDUCATION_STARTS = {
    "No formal education": ("no formal", "no degree", "no education"),
    "High school": ("high school", "grade 12", "grade xii", "secondary school"),
    "Certificate or diploma": ("college diploma", "diploma in", "post", "trade certificate", "journeyperson"),
    "Bachelor’s degree": ("bachelor", "undergraduate degree", "university degree", "degree in"),
    "Master’s degree": ("master",),
    "Doctorate": ("ph", "doctorate", "doctoral degree"),
}
_STATUS_STARTS = ("job type", "employment type", "employment status", "position type", "employee class", "status",
                  "hours of work", "up to ")
_STATUS = re.compile(r"(?:job type|employment (?:type|status)|position type|employee class|status|hours of work|up to [0-9]+ )"
                     r"[\s:–-]*[^\n]{0,90}")
_SENTENCE_ENDS = ("\n", ". ", "! ", "? ")
_WISHES = ("preferred", "an asset", "desirable")          # nice to have, not required
_WORD = re.compile(r"[0-9a-zà-öø-ÿœ]+")
_LONGEST_WORD = 40                 # longer ones (web addresses run together) are not worth a place in search/


def _places(text: str, word: str):
    at = text.find(word)
    while at >= 0:
        yield at
        at = text.find(word, at + 1)


def job_types(employment: str, title: str, text: str) -> list:
    """text is in small letters, as it is for education()."""
    said, lines = [employment.lower(), title.lower()], "\n" + text
    for start in _STATUS_STARTS:
        said += [line[0] for at in _places(lines, "\n" + start) if (line := _STATUS.match(lines, at + 1))]
    said = " ".join(said)
    return [name for name, p in _TYPES if p.search(said)] or [OTHER_TYPE]


def education(text: str) -> str:
    """The first education a sentence of the posting asks for, leaving out sentences about what is only nice to have."""
    for name, pattern in _EDUCATION:
        for start in _EDUCATION_STARTS[name]:
            for at in _places(text, start):
                if not pattern.match(text, at):
                    continue
                begin = max(text.rfind(end, 0, at) for end in _SENTENCE_ENDS) + 1
                stop = min((e for end in _SENTENCE_ENDS if (e := text.find(end, at)) >= 0), default=len(text))
                sentence = text[begin:stop]
                if not any(wish in sentence for wish in _WISHES):
                    return name
    return NO_EDUCATION


def facets(job: dict) -> dict:
    text = (job.get("description") or "").lower()
    found = {"types": job_types(job["employment"], job["title"], text), "edu": education(text)}
    if FILLED in text:
        found["filled"] = True
    return found


def _facets(job: dict, _) -> dict:
    return facets(job)


def with_facets(board: dict) -> dict:
    """The board, each job with its facets, and the names Job Lens offers."""
    return {**board, "types": [*TYPES, OTHER_TYPE], "education": [*EDUCATION, NO_EDUCATION],
            "jobs": [{**job, **found} for job, found in zip(board["jobs"], spread(_facets, board["jobs"]))]}


def part_of(name: str, parts: int) -> int:
    return zlib.crc32(name.encode("utf-8")) % parts


def _dump(value) -> bytes:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def _parts(total: int, each: int) -> int:
    """How many files to share this many bytes over: a power of two, so that it changes seldom (a new number moves every
    job to another file, and nothing a visitor's browser kept can be used again)."""
    parts = 16
    while parts * each < total:
        parts *= 2
    return parts


def _body(value, packed: bool) -> bytes:
    body = _dump(value)
    return gzip.compress(body, 6, mtime=0) if packed else body


def _write(path: Path, body: bytes) -> str:
    """Writes a file and returns a short hash of what is in it. It is part of the address the page asks for, so a file that
    has not changed is not downloaded again."""
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(body)
    return hashlib.sha256(body).hexdigest()[:8]


# ---------- board.json, board/ and newest.json ----------

def _coded(values) -> list:
    """[the different values, which one each job has]"""
    seen, which = {}, []
    for v in values:
        name = json.dumps(v, sort_keys=True) if isinstance(v, dict) else v
        if name not in seen:
            seen[name] = (len(seen), v)
        which.append(seen[name][0])
    return [[v for _, v in seen.values()], which]


def _ending(url: str, link: str):
    """An application link next to the job's own: 0 when it is the same, or [how much of the start they share, the rest]."""
    shared = len(commonprefix([url, link]))
    return 0 if link == url else [shared, link[shared:]]


def pack(board: dict, jobs: list) -> dict:
    """These jobs of the board as columns. Takes the board from with_facets."""
    source = {s["id"]: n for n, s in enumerate(board["sources"])}
    kind = {name: 1 << n for n, name in enumerate(board["types"])}
    edu = {name: n for n, name in enumerate(board["education"])}
    cut = [job["key"].rfind("/") + 1 for job in jobs]
    some = lambda field: {n: job[field] for n, job in enumerate(jobs) if job.get(field)}        # noqa: E731
    columns = {
        "key": [_coded(job["key"][:c] for job, c in zip(jobs, cut)), [job["key"][c:] for job, c in zip(jobs, cut)]],
        "title": [job["title"] for job in jobs],
        "source": [source[job["source"]] for job in jobs],
        "types": [sum(kind[t] for t in job["types"]) for job in jobs],
        "edu": [edu[job["edu"]] for job in jobs],
        "url": {n: job["url"] for n, job in enumerate(jobs) if job["url"] != job["key"]},       # most are the same
        "apply_url": {n: _ending(job["url"], job["apply_url"]) for n, job in enumerate(jobs) if job.get("apply_url")},
        "email": some("email"), "check": some("check"), "lang": some("lang"), "unsure": some("unsure"),
        "browser_checked": some("browser_checked"),
        "filled": [n for n, job in enumerate(jobs) if job.get("filled")],
        "textless": [n for n, job in enumerate(jobs) if not job.get("description")],
    }
    for field in ("company", "location", "regions", "employment", "salary", "department", "closing_date", "closing_text",
                  "first_seen"):
        columns[field] = _coded(job[field] for job in jobs)
    return columns


def stamp(jobs: list) -> str:
    """The same for the same jobs in the same order. The files that count on that order (board/, search/, newest.json) carry
    it, so a page opened before the site was published again notices, and gets the new list (ui/board.js)."""
    return hashlib.sha256("\n".join(job["key"] for job in jobs).encode()).hexdigest()[:12]


def write_list(board: dict, out: Path, more: dict, packed=False) -> int:
    """Writes the list; `more` goes into board.json with it. Returns how many files it took."""
    # Employers without an open job are left out of the published list: no page shows them, and every visitor downloads it first.
    owners = {job["source"] for job in board["jobs"]}
    board = {**board, "sources": [s for s in board["sources"] if s["id"] in owners]}
    jobs, rest = board["jobs"][:FIRST_JOBS], board["jobs"][FIRST_JOBS:]
    mark = stamp(board["jobs"])
    parts = [_write(out / "board" / f"{n:03x}.json", _body({"stamp": mark, "columns": pack(board, rest[at:at + LIST_JOBS])}, packed))
             for n, at in enumerate(range(0, len(rest), LIST_JOBS), 1)]
    # "New posts": the latest day first, by title within a day. Three bytes for each job's number in the list.
    newest = sorted(range(len(board["jobs"])), key=lambda n: board["jobs"][n]["title"].lower())
    newest.sort(key=lambda n: board["jobs"][n]["first_seen"] or "", reverse=True)
    order = base64.b64encode(b"".join(n.to_bytes(3, "big") for n in newest)).decode("ascii")
    kept = {k: v for k, v in board.items() if k not in ("jobs", "locations")}
    towns = sorted({f"{code}|{town}" for job in board["jobs"] for code, names in job["regions"].items() for town in names})
    (out / "board.json").write_bytes(_dump({
        **kept, "stamp": mark, "towns": towns, "within": {t: CITY_OF[t] for t in towns if t in CITY_OF}, "newest": _write(out / "newest.json", _body({"stamp": mark, "order": order}, packed)),
        "parts": parts, **more, "columns": pack(board, jobs)}))
    return len(parts) + 1


# ---------- text/ ----------

def write_text(jobs: list, out: Path, packed=False) -> list:
    """Returns each file's version (_write), as many as there are files."""
    count = _parts(sum(len(job["description"].encode()) for job in jobs if job.get("description")), TEXT_FILE)
    parts = [{} for _ in range(count)]
    for job in jobs:
        if job.get("description"):
            parts[part_of(job["key"], count)][job["key"]] = job["description"]
    bodies = spread(_body, parts, packed, few=500 if packed else 10**9)          # packing is slow, the rest is not
    return [_write(out / "text" / f"{n:03x}.json", body) for n, body in enumerate(bodies)]


# ---------- search/ ----------
# For each word, the numbers (places in the list) of the jobs whose text has it, as the steps from one number to the next,
# 7 bits to a byte: about a byte per job.

def _step(step: int) -> bytes:
    done = bytearray()
    while step > 127:
        done.append(step & 127 | 128)
        step >>= 7
    done.append(step)
    return bytes(done)


def _steps(numbers) -> bytes:
    done, last = bytearray(), -1
    for n in numbers:
        done += _step(n - last)
        last = n
    return bytes(done)


def _numbers(steps: bytes) -> list:
    numbers, at, step, shift = [], -1, 0, 0
    for byte in steps:
        step |= (byte & 127) << shift
        shift += 7
        if byte < 128:
            at += step
            numbers.append(at)
            step = shift = 0
    return numbers


def _words_in(span: tuple, jobs: list) -> dict:
    """{word: [first job, last job, the steps between them]} for the jobs numbered span[0] up to span[1]."""
    found = {}
    for n in range(*span):
        text = jobs[n].get("description")
        if not text:
            continue
        for word in set(_WORD.findall(text.lower())):
            entry = found.get(word)
            if entry is None:
                if len(word) <= _LONGEST_WORD:
                    found[word] = [n, n, bytearray()]
                continue
            step, entry[1] = n - entry[1], n
            if step < 128:
                entry[2].append(step)
            else:
                entry[2] += _step(step)
    return found


def _all_words(jobs: list) -> dict:
    """{word: its steps} for every word in the posting texts."""
    spans = [(at, min(at + 2000, len(jobs))) for at in range(0, len(jobs), 2000)]
    words, last = {}, {}
    for found in spread(_words_in, spans, jobs, few=4):
        for word, (first, end, steps) in found.items():
            entry = words.setdefault(word, bytearray())
            entry += _step(first - last.get(word, -1)) + steps
            last[word] = end
    return words


def _groups(words: dict) -> tuple:
    """Words that begin with the same three letters go into one file, because someone who has typed those letters needs them
    all. A group that takes too much room is split up by one more letter. What is left for its own letters is one entry: the
    jobs that have any word beginning with them, for the moment before the next letter is typed.
    Returns ({beginning: {word: steps}}, the beginnings that were split up)."""
    groups, deep = defaultdict(dict), []
    for word in sorted(words):
        groups[word[:3]][word] = words[word]
    todo = sorted(groups)
    while todo:
        start = todo.pop()
        group = groups[start]
        if len(group) < 2 or sum(map(len, group.values())) * 4 // 3 <= SEARCH_GROUP:
            continue
        for word, steps in group.items():
            if word != start:
                groups[word[:len(start) + 1]][word] = steps
        todo += {word[:len(start) + 1] for word in group if word != start}
        groups[start] = {start: _steps(sorted(set().union(*map(_numbers, group.values()))))}
        deep.append(start)
    return groups, sorted(deep)


def write_search(jobs: list, out: Path, packed=False) -> dict:
    """{"words": [...], "jobs": [...]} in each file, the steps in base64. Returns what the page needs to find a word's file."""
    groups, deep = _groups(_all_words(jobs))
    count = _parts(sum(len(word) + len(steps) * 4 // 3 + 6 for group in groups.values() for word, steps in group.items()), SEARCH_FILE)
    mark = stamp(jobs)
    parts = [{"stamp": mark, "words": [], "jobs": []} for _ in range(count)]
    for start in sorted(groups):
        part = parts[part_of(start, count)]
        for word, steps in groups[start].items():
            part["words"].append(word)
            part["jobs"].append(base64.b64encode(steps).decode("ascii"))
    versions = [_write(out / "search" / f"{n:03x}.json", _body(part, packed)) for n, part in enumerate(parts)]
    # The numbers move with every new job, so the files change together: one version for all of them.
    return {"parts": count, "version": hashlib.sha256("".join(versions).encode()).hexdigest()[:12], "deep": deep}


# ---------- all of it ----------

def _size(folder: Path) -> int:
    return sum(p.stat().st_size for p in folder.rglob("*") if p.is_file())


def publish(board: dict, out: Path, packed=None) -> dict:
    """Writes the files for this board (pipeline/board.py build_board) into the site's folder, packed or not (None: as its size
    asks for). Returns how it was set up and how much room is left, for the run's summary and the owner's dashboard (advice)."""
    board = with_facets(board)
    jobs = board["jobs"]
    text = sum(len(job["description"].encode()) for job in jobs if job.get("description"))
    full = OTHER_FILES + round(text * 1.12) + 200 * len(jobs)          # the search takes about a tenth of what the text does
    if packed is None:
        packed = full > PACK_FROM * SITE_LIMIT
    versions = write_text(jobs, out, packed)
    search = write_search(jobs, out, packed)
    files = write_list(board, out, {"text": versions, "packed": packed, "search": search}, packed)
    size = sum(_size(out / name) for name in ("text", "search", "board")) + (out / "board.json").stat().st_size + OTHER_FILES
    # The room left is counted with everything packed (to about 0.36 of its size), which happens by itself when it is needed.
    least = size if packed else OTHER_FILES + round((size - OTHER_FILES) * 0.36)
    return {"jobs": len(jobs), "size": size, "limit": SITE_LIMIT, "listFiles": files, "textFiles": len(versions), "packed": packed,
            "searchFiles": search["parts"], "splitWords": len(search["deep"]),
            "roomFor": round(len(jobs) * (SITE_LIMIT - OTHER_FILES) / max(1, least - OTHER_FILES), -3) if jobs else 0}


def advice(fit: dict) -> list:
    """What only a person can do about the site's size, for the dashboard's Collection health tab: [] as long as everything
    adjusts by itself."""
    if not fit["jobs"] or fit["roomFor"] >= 1.5 * fit["jobs"]:
        return []
    return [{"title": "The site is running out of room",
             "why": f"It holds {fit['jobs']:,} jobs in {fit['size'] // 10**6:,} MB, and GitHub Pages allows {fit['limit'] // 10**6:,} MB: "
                    f"room for about {int(fit['roomFor']):,} jobs. Everything that can shrink by itself already has. Ask a chat to plan a "
                    "move of the posting text to larger hosting."}]
