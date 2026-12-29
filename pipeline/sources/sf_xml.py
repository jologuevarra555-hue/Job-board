"""Employers on the older SAP SuccessFactors job site (career<n>.successfactors.eu/career?company=<code>): Kingston Health Sciences Centre, written
from its real list of 2026-12-29. Its servers' robots.txt says no to every automatic reader, so they are read only with "read_anyway"
(the owner's rule, pipeline/anyway.py).

The site gives all its open jobs, with their full text, at one public address: /career?company=<code>&career_ns=job_listing_summary&resultType=XML

    <Job-Listing><Job><JobTitle>..</JobTitle><Job-Description>..</Job-Description><ReqId>105384</ReqId>
                 <filter1><label>Job Category</label><value>Nursing</value></filter1></Job> ...

So one download is enough and no job page is opened. The text holds the pictures too (letterheads), which are dropped. Facts such as the pay stand
in the text only. Some employers' texts have blanks that only the job's own page fills in ("Requisition ID: [[id]]", Toronto Transit Commission): such
a line is left out. A visitor gets the site's own page of the job: /sfcareer/jobreqcareer?jobId=<number>&company=<code>.
sources.json gives "url" (https://career012.successfactors.eu/career?company=KGH). No HTTP happens in the parse functions."""
import re
import time
from urllib.parse import parse_qs, urlsplit
from xml.etree import ElementTree

from ..extract import extract_fields
from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from . import listed_jobs
from .listed_jobs import ParseError

PICTURE = re.compile(r"<img\b[^>]*>", re.I)
PAY = ("Pay Band", "Rate of Pay", "Hourly Rate", "Hourly Wage", "Wage Range", "Salary Range", "Salary", "Pay Range", "Pay Rate", "Pay/Union", "Pay", "Union")
HOURS = ("Position Type", "Employment Type", "Hours of Work")
BLANK = re.compile(r"\[\[\w*\]\]")
MOST = 60_000_000           # bytes: every job carries its pictures


def _site(source) -> tuple:
    """(https://host, company code)"""
    s = urlsplit(source["url"])
    code = parse_qs(s.query).get("company", [""])[0]
    if not re.fullmatch(r"\w+", code):
        raise ParseError("sources.json: the address has no company=<code>")
    return f"https://{s.netloc}", code


def list_url(source) -> str:
    host, code = _site(source)
    return f"{host}/career?company={code}&career_ns=job_listing_summary&resultType=XML"


def _one_line(text) -> str:
    return " ".join((text or "").split())


def _without_blanks(text) -> str:
    """A short line with a blank says nothing; a long one keeps its words."""
    return "\n".join(BLANK.sub("", line) for line in text.split("\n") if len(line) > 200 or not BLANK.search(line))


def _said(text, labels, must="") -> "str | None":
    """What stands after the first of these labels: "Hours of Work: Full-Time Position; Days". must: a sign it has to hold ("$")."""
    for label in labels:
        for m in re.finditer(rf"(?:^|[\n|]|\s{{2}})\W*{label}\s*:[\s*]{{0,3}}([^\n]{{3,160}})", text):
            said = re.split(r"\s*(?:\||\bUnion:|\bLocation:|\bDepartment:|\bHours of Work:|\bPosition Number:)", m[1])[0].strip(" ,;")
            if said and must in said:
                return said
    return None


def parse_list(xml: bytes, source) -> list:
    if b"<!DOCTYPE" in xml[:2000] or b"<!ENTITY" in xml:
        raise ParseError("the job list is not a plain list")
    xml = re.sub(rb"<>[^<]*</>", b"", xml)          # a box without a name breaks the list (Peterborough)
    try:
        root = ElementTree.fromstring(xml.strip())
    except ElementTree.ParseError as e:
        raise ParseError(f"the job list is not valid XML: {e}") from e
    if root.tag != "Job-Listing":
        raise ParseError("the address of the job list gives something else")
    (host, code), rows = _site(source), {}
    for job in root.iter("Job"):
        number, title = _one_line(job.findtext("ReqId")), html_to_text(job.findtext("JobTitle") or "").strip()
        if not number.isdigit() or not title:
            raise ParseError("a job in the list has no number or title: the site may have changed")
        text = _without_blanks(html_to_text(PICTURE.sub("", job.findtext("Job-Description") or ""))).strip()[:listed_jobs.MAX_CHARS]
        facts, _ = extract_fields(text)
        named = {_one_line(f.findtext("label")).lower(): _one_line(f.findtext("value")) for f in job if f.tag.startswith("filter")}
        page = f"{host}/sfcareer/jobreqcareer?jobId={number}&company={code}"
        rows[number] = {"url": page, "posting_url": page, "job_id": number, "title": _one_line(title), "category": named.get("job category") or None,
                        "location": named.get("location") or _said(text, ["Location"]), "text": text if len(text) > 100 else None,
                        "salary_text": _said(text, PAY, "$") or (facts["salary_text"] or "").split("; ")[0] or None, "employment_status": _said(text, HOURS),
                        "closing_date": facts["closing_date"], "closing_text": facts["closing_date_text"]}
    return list(rows.values())


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, limit=None, delay=1.0):
    from ..run import RunResult      # imported here to avoid a circular import
    kept = "Saved postings were kept unchanged."
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, delay)
    try:
        got = get(list_url(source), max_bytes=MOST)
        rows = parse_list(got.body, source)
    except (FetchError, ParseError) as e:
        kind = "parse_failed" if isinstance(e, ParseError) else "blocked_by_robots" if "robots.txt" in str(e) else "fetch_failed"
        return RunResult(kind, f"{e}. {kept}")
    if not rows:
        return RunResult("no_postings_found", f"The list shows no jobs. Not treating that as 'all closed'. {kept}")
    return listed_jobs.save(source, out_root, rows, listing_sha=got.sha256, limit=limit)
