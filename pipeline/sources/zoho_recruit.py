"""Zoho Recruit careers sites (https://<name>.zohorecruit.ca/jobs/Careers, or .com): CAA Saskatchewan. Written from its
real pages of 2026-12-22.

How it works: the pages are filled in by script, but the data is in the page itself.
 * the careers page holds every open job in a hidden field (id "jobs", JSON): id, title, city, country, kind of job, and
   on some sites the whole posting;
 * the job page, <careers page>/<id>, holds the one job the same way, inside a script (jobs = JSON.parse('...')), with the
   posting, the day it was opened and the province. It is opened only when the list has no posting text.
Jobs outside Canada are left out. robots.txt allows /jobs/ and nothing else that is needed; the sign-in, application and
"candidate portal" pages are never opened. sources.json gives "url", the careers page the employer links to.
No HTTP happens in the parse functions."""
import json
import re
import time
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from . import listed_jobs
from .listed_jobs import ParseError
from .sf_rmk import CLOSING, parse_date

HOST = re.compile(r"^[a-z0-9-]+\.zohorecruit\.(?:ca|com|eu|in|com\.au)$")
IN_SCRIPT = re.compile(r"\bjobs\s*=\s*JSON\.parse\('((?:[^'\\]|\\.)*)'\)", re.S)
ESCAPE = re.compile(r"\\(x[0-9a-fA-F]{2}|u[0-9a-fA-F]{4}|.)", re.S)
PLAIN = {"n": "\n", "r": "\r", "t": "\t", "b": "\b", "f": "\f"}
MAX_JOBS = 500


def _unescape(s: str) -> str:
    """The text a script string stands for."""
    return ESCAPE.sub(lambda m: chr(int(m[1][1:], 16)) if len(m[1]) > 1 else PLAIN.get(m[1], m[1]), s)


def _jobs(text: str, where: str) -> list:
    try:
        jobs = json.loads(text)
    except ValueError as e:
        raise ParseError(f"the jobs in {where} are not readable data ({e}): the site may have changed") from e
    if not isinstance(jobs, list) or not all(isinstance(j, dict) for j in jobs):
        raise ParseError(f"{where} holds no list of jobs: the site may have changed")
    return jobs


def _clean(v):
    return " ".join(str(v).split()) if v not in (None, "") else None


def _fields(job: dict) -> dict:
    text = html_to_text(job.get("Job_Description") or "").strip()
    out = {"title": _clean(job.get("Posting_Title")) or _clean(job.get("Job_Opening_Name")),
           "location": ", ".join(filter(None, (_clean(job.get("City")), _clean(job.get("State"))))) or None,
           "department": _clean(job.get("Industry")), "employment_status": _clean(job.get("Job_Type")),
           "salary_text": _clean(job.get("Salary")), "text": text or None,
           "posted_date": (re.match(r"\d{4}-\d\d-\d\d", str(job.get("Date_Opened") or "")) or [None])[0]}
    m = CLOSING.search(text)
    if m:
        out["closing_date"], out["closing_date_text"] = parse_date(m.group(1)), m.group(0).strip()
    return {k: v for k, v in out.items() if v}


def parse_list(html: str, list_url: str) -> list:
    """The jobs in Canada on the careers page: rows for listed_jobs.save."""
    field = BeautifulSoup(html, "html.parser").find("input", id="jobs")
    if field is None:
        raise ParseError("the careers page has no field with its jobs: the site may have changed")
    rows, seen = [], set()
    for job in _jobs(field.get("value") or "[]", "the careers page"):
        number, fields = str(job.get("id") or ""), _fields(job)
        if not number.isdigit() or not fields.get("title"):
            raise ParseError("a job without a number or a title: the site may have changed")
        if number in seen or job.get("Publish") is False or (job.get("Country") or "Canada") != "Canada":
            continue
        seen.add(number)
        rows.append({"url": f"{list_url.split('?')[0].rstrip('/')}/{number}", "job_id": number, **fields})
    return rows


def parse_detail(html: str, number: str) -> dict:
    m = IN_SCRIPT.search(html)
    if not m:
        raise ParseError("the job page has no job data: the site may have changed")
    job = next((j for j in _jobs(_unescape(m[1]), "the job page") if str(j.get("id")) == number), None)
    if job is None:
        raise ParseError(f"the job page does not hold job {number}")
    return _fields(job)


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, limit=None,
                 delay=1.0):
    from ..run import RunResult      # imported here to avoid a circular import
    kept = "Saved postings were kept unchanged."
    if not HOST.match(urlsplit(source["url"]).hostname or ""):
        return RunResult("parse_failed", f'"url" must be a zohorecruit careers page, not {source["url"]}. {kept}')
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, float(source.get("crawl_delay", 1))))

    def page(url):
        return get(url, expect="html").body.decode("utf-8", errors="replace")
    try:
        rows = parse_list(page(source["url"]), source["url"])
    except FetchError as e:
        return RunResult("blocked_by_robots" if "robots.txt" in str(e) else "fetch_failed", f"{e}. {kept}")
    except ParseError as e:
        return RunResult("parse_failed", f"{e}. {kept}")
    if not rows:
        return RunResult("no_postings_found", f"The careers page shows no jobs in Canada. Not treating that as 'all closed'. {kept}")
    if len(rows) > MAX_JOBS:
        return RunResult("parse_failed", f"more than {MAX_JOBS} jobs listed (the safety limit). {kept}")

    def read(row):
        return parse_detail(page(row["url"]), row["job_id"])
    return listed_jobs.save(source, out_root, rows, read=read, limit=limit, parse_errors=(ParseError,))
