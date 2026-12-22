"""Avanti's newer job board (plus.avanti.ca/job-board/<company id>): Archway Community Services and The Ottawa Mission.
Written from its real data of 2026-12-22 (tests/test_nonprofit_readers.py holds a shortened job).

The board is filled in from one public, read-only address that every visitor's browser uses, no sign-in:
https://plus.avanti.ca/api/public/companies/<company id>/job-posts -> {"items": [{"jobPostId", "jobTitles": {"en-CA"},
"postStatus", "descriptions": {"en-CA": <the text as nested blocks>}, "city", "subdivisionCode": "CA-BC", ...}]}. It holds
the whole posting, so no job page is opened. It also names jobs that are over ("CLOSED", "ARCHIVED"): only "POSTED" ones are
shown on the board and read here. robots.txt allows /job-board/ and /api/public/companies/ and forbids the rest.
A person opens a job at /job-board/<company id>/<jobPostId>/view. The pay is used only when the employer chose to show it
("includeCompensationOnJobPost"). sources.json gives "url" (the board). Older Avanti sites (<name>.myavanti.ca) forbid reading
in robots.txt and are not read. No HTTP happens in the parse functions."""
import json
import re
import time

from ..extract import extract_fields
from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from . import listed_jobs
from .listed_jobs import ParseError

BOARD = re.compile(r"^https://plus\.avanti\.ca/job-board/([0-9a-f-]{36})/?$")
BLOCKS = {"paragraph", "heading", "listItem", "blockquote", "horizontalRule", "tableRow"}
MAX_JOBS = 500


def company(source) -> str:
    m = BOARD.match(source["url"])
    if not m:
        raise ParseError('"url" must be https://plus.avanti.ca/job-board/<company id>')
    return m[1]


def text_of(blocks) -> str:
    """The plain text of the nested blocks: one line per paragraph or list item."""
    out = []

    def walk(node):
        if isinstance(node, list):
            for n in node:
                walk(n)
        elif isinstance(node, dict):
            if node.get("type") == "text":
                out.append(str(node.get("text") or ""))
            elif node.get("type") == "hardBreak":
                out.append("\n")
            walk(node.get("content"))
            if node.get("type") in BLOCKS:
                out.append("\n")
    walk(blocks)
    lines = (" ".join(x.split()) for x in "".join(out).split("\n"))
    return "\n".join(x for x in lines if x)


def _one(by_language) -> str:
    """The English version, else the first there is."""
    d = by_language if isinstance(by_language, dict) else {}
    return d.get("en-CA") or next((v for v in d.values() if v), "")


def _words(codes) -> "str | None":
    return ", ".join(str(c).replace("_", " ").capitalize() for c in codes or [] if c) or None


def _pay(item) -> "str | None":
    lo, hi = item.get("minCompensation"), item.get("maxCompensation")
    if not item.get("includeCompensationOnJobPost") or not (lo or hi):
        return None
    unit = {"HOURLY": " an hour", "SALARY": " a year"}.get(item.get("payType"), "")
    amounts = sorted({float(x) for x in (lo, hi) if x})
    return " to ".join(f"${a:,.2f}" for a in amounts) + unit


def parse_list(body: bytes, source) -> list:
    try:
        items = json.loads(body)["items"]
        assert isinstance(items, list)
    except (ValueError, KeyError, TypeError, AssertionError) as e:
        raise ParseError("the job list has no 'items': the site may have changed") from e
    rows = []
    for it in items:
        if it.get("postStatus") != "POSTED" or not it.get("jobPostId"):
            continue
        raw = _one(it.get("descriptions"))
        try:
            text = text_of(json.loads(raw)) if raw.lstrip().startswith(("[", "{")) else raw
        except ValueError:
            text = ""
        found, _ = extract_fields(text)
        kind = it.get("employmentClassification") or {}
        rows.append({
            "url": f"https://plus.avanti.ca/job-board/{company(source)}/{it['jobPostId']}/view", "job_id": str(it.get("jobId") or ""),
            "title": _one(it.get("jobTitles")).strip(), "text": text or None,
            "location": ", ".join(x for x in ((it.get("city") or "").strip(), (it.get("subdivisionCode") or "").removeprefix("CA-")) if x)
            or None,
            "employment_status": _words((kind.get("employmentTypes") or []) + (kind.get("positionTerms") or [])),
            "salary_text": _pay(it) or found["salary_text"], "posted_date": (it.get("postedDate") or "")[:10] or None,
            "closing_date": found["closing_date"], "closing_text": found["closing_date_text"]})
    return rows


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, limit=None,
                 delay=1.0):
    from ..run import RunResult      # imported here to avoid a circular import
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, float(source.get("crawl_delay", 1))))
    try:
        got = get(f"https://plus.avanti.ca/api/public/companies/{company(source)}/job-posts", expect=None)
        rows = parse_list(got.body, source)
    except FetchError as e:
        kind = "blocked_by_robots" if "robots.txt" in str(e) else "fetch_failed"
        return RunResult(kind, f"{e}. Saved postings were kept unchanged.")
    except ParseError as e:
        return RunResult("parse_failed", f"{e}. Saved postings were kept unchanged.")
    if not rows:
        return RunResult("no_postings_found", "The job list shows no jobs. Not treating that as 'all closed'. "
                                              "Saved postings were kept unchanged.")
    if len(rows) > MAX_JOBS:
        return RunResult("parse_failed", f"{len(rows)} jobs listed, more than the safety limit of {MAX_JOBS}. "
                                         "Saved postings were kept unchanged.")
    return listed_jobs.save(source, out_root, rows, listing_sha=got.sha256, limit=limit)
