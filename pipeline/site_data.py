"""The board's data as the published site serves it (scripts/build_site.py), shaped so the page stays quick with tens of
thousands of jobs. Everything that needs a job's full posting text is worked out here, once, instead of in every visitor's
browser:

    facets(job)             what Job Lens filters by: the job types and the education a posting asks for, and whether it says
                            it has been filled
    publish(board, out)     writes all of the files below for a board into the site's folder
    pack(board)             board.json: the jobs as columns, each repeated value (an employer, a town, a date) written once.
                            ui/board.js (unpack) turns them back into jobs. No posting text.
    write_text(jobs, out)   text/000.json ...: the posting text, {job key: text}, in TEXT_PARTS small files. The page fetches
                            the one that holds the posting being opened.
    write_search(jobs, out) search/000.json ...: which jobs' posting text has which word, in SEARCH_PARTS small files. The
                            page fetches the one for the word being typed.

A job's text file and a word's search file are picked by a checksum (part_of), which ui/board.js works out the same way.
"""
import base64
import hashlib
import json
import re
import zlib
from pathlib import Path

TEXT_PARTS = 1024
SEARCH_PARTS = 1024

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


def with_facets(board: dict) -> dict:
    """The board, each job with its facets, and the names Job Lens offers."""
    return {**board, "types": [*TYPES, OTHER_TYPE], "education": [*EDUCATION, NO_EDUCATION],
            "jobs": [{**job, **facets(job)} for job in board["jobs"]]}


def part_of(name: str, parts: int) -> int:
    return zlib.crc32(name.encode("utf-8")) % parts


def _dump(value) -> bytes:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


# ---------- board.json ----------

def _coded(values) -> list:
    """[the different values, which one each job has]"""
    seen, which = {}, []
    for v in values:
        name = json.dumps(v, sort_keys=True) if isinstance(v, dict) else v
        if name not in seen:
            seen[name] = (len(seen), v)
        which.append(seen[name][0])
    return [[v for _, v in seen.values()], which]


def pack(board: dict) -> dict:
    """The board as board.json holds it. Takes the board from with_facets."""
    jobs = board["jobs"]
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
        "email": some("email"), "apply_url": some("apply_url"), "check": some("check"), "lang": some("lang"),
        "browser_checked": some("browser_checked"),
        "unresolved": [n for n, job in enumerate(jobs) if job["unresolved"]],
        "filled": [n for n, job in enumerate(jobs) if job.get("filled")],
        "textless": [n for n, job in enumerate(jobs) if not job.get("description")],
    }
    for field in ("company", "location", "regions", "employment", "salary", "department", "closing_date", "closing_text",
                  "first_seen"):
        columns[field] = _coded(job[field] for job in jobs)
    kept = {k: v for k, v in board.items() if k not in ("jobs", "locations")}
    return {**kept, "columns": columns}


# ---------- text/ and search/ ----------

def _write_parts(folder: Path, parts: list) -> list:
    """Writes the files; returns a short hash of each one's contents. It is part of the address the page asks for, so a file
    that has not changed is not downloaded again."""
    folder.mkdir(exist_ok=True)
    hashes = []
    for n, part in enumerate(parts):
        body = _dump(part)
        (folder / f"{n:03x}.json").write_bytes(body)
        hashes.append(hashlib.sha256(body).hexdigest()[:8])
    return hashes


def write_text(jobs: list, out: Path) -> list:
    parts = [{} for _ in range(TEXT_PARTS)]
    for job in jobs:
        if job.get("description"):
            parts[part_of(job["key"], TEXT_PARTS)][job["key"]] = job["description"]
    return _write_parts(out / "text", parts)


def write_search(jobs: list, out: Path) -> str:
    """{"words": [...], "jobs": [...]}: for each word, the numbers (places in the list) of the jobs whose text has it. The
    numbers are written as the steps from one to the next, 7 bits to a byte, in base64: about a byte per job."""
    found = {}                         # word -> [the last job's number, the steps so far]
    for n, job in enumerate(jobs):
        if not job.get("description"):
            continue
        for word in set(_WORD.findall(job["description"].lower())):
            entry = found.get(word)
            if entry is None:
                entry = found[word] = [-1, bytearray()]
            step, entry[0] = n - entry[0], n
            while step > 127:
                entry[1].append(step & 127 | 128)
                step >>= 7
            entry[1].append(step)
    parts = [{"words": [], "jobs": []} for _ in range(SEARCH_PARTS)]
    for word in sorted(w for w in found if len(w) <= _LONGEST_WORD):
        part = parts[part_of(word[:3], SEARCH_PARTS)]
        part["words"].append(word)
        part["jobs"].append(base64.b64encode(found[word][1]).decode("ascii"))
    # The numbers move with every new job, so the files change together: one hash for all of them.
    return hashlib.sha256("".join(_write_parts(out / "search", parts)).encode()).hexdigest()[:12]


def publish(board: dict, out: Path) -> None:
    """Writes board.json, text/ and search/ for this board (pipeline/board.py build_board) into the site's folder."""
    board = with_facets(board)
    packed = pack(board)
    packed["text"] = write_text(board["jobs"], out)
    packed["search"] = {"parts": SEARCH_PARTS, "version": write_search(board["jobs"], out)}
    (out / "board.json").write_bytes(_dump(packed))
