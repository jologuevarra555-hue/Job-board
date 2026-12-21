"""Employers that list their jobs on their own careers page, each job linking to an older SAP SuccessFactors job page
(career17.sapsf.com/sfcareer/jobreqcareer?jobId=<n>&company=<code>): City of Cambridge and City of Peterborough, checked
on 2026-12-21.

Those SuccessFactors servers forbid every robot in their robots.txt ("Disallow: /"), so their job pages are never opened.
What the board shows comes only from the employer's own page (sources.json "url"): the job title and, when the page
has a table with "Date Posted" / "Date Closing" columns (Cambridge), those dates. The job's link still goes to the
SuccessFactors page, where a visitor reads the posting and applies. Only links for this employer's SuccessFactors
company code (sources.json "sf_company") are taken. No HTTP happens in the parse function."""
import re
import time
from urllib.parse import parse_qs, urlsplit

from bs4 import BeautifulSoup

from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from . import listed_jobs
from .peoplesoft_cg import us_date

LINK = re.compile(r"^https://(career\d*\.sapsf\.(?:com|eu)|career\d*\.successfactors\.(?:com|eu))/sfcareer/jobreqcareer\?")
MAX_JOBS = 500


def _clean(s) -> str:
    return " ".join((s or "").split())


def job_link(href: str, company: str):
    """(clean job URL, job id) for this employer's SuccessFactors job link, else None. Repairs links whose query was
    pasted twice ('...&company=x?jobId=242&company=x')."""
    m = LINK.match(href or "")
    if not m:
        return None
    query = parse_qs(urlsplit(href).query.split("?")[0])
    jid, comp = (query.get("jobId") or [""])[0], (query.get("company") or [""])[0]
    if not jid.isdigit() or comp.lower() != company.lower():
        return None
    return f"https://{m.group(1)}/sfcareer/jobreqcareer?jobId={jid}&company={comp}", jid


def _columns(row):
    """{'posted': i, 'closing': j} from the header row of the table holding `row`, when it has those columns."""
    table = row.find_parent("table")
    first = table.find("tr") if table else None
    if first is None or first is row:
        return {}
    cols = {}
    for i, cell in enumerate(first.find_all(["td", "th"])):
        t = _clean(cell.get_text(" ")).lower()
        if "posted" in t:
            cols["posted"] = i
        elif "clos" in t or "deadline" in t:
            cols["closing"] = i
    return cols


def parse_page(html: str, company: str) -> list:
    """[{url, job_id, title, posted_date, closing_date, closing_text}] from the employer's careers page."""
    soup = BeautifulSoup(html, "html.parser")
    rows, seen = [], set()
    for a in soup.find_all("a", href=True):
        got = job_link(a["href"].strip(), company)
        title = _clean(a.get_text(" "))
        if not got or not title or got[1] in seen:
            continue
        url, jid = got
        seen.add(jid)
        row = {"url": url, "job_id": jid, "title": title}
        tr = a.find_parent("tr")
        if tr is not None:
            cells = [_clean(td.get_text(" ")) for td in tr.find_all(["td", "th"])]
            cols = _columns(tr)
            if "posted" in cols and cols["posted"] < len(cells):
                row["posted_date"] = us_date(cells[cols["posted"]])
            if "closing" in cols and cols["closing"] < len(cells):
                row["closing_text"] = cells[cols["closing"]] or None
                row["closing_date"] = us_date(cells[cols["closing"]])
        rows.append(row)
    return rows


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, limit=None,
                 delay=1.0):
    from ..run import RunResult      # imported here to avoid a circular import
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, delay)
    try:
        got = get(source["url"], expect="html")
    except FetchError as e:
        kind = "blocked_by_robots" if "robots.txt" in str(e) else "fetch_failed"
        return RunResult(kind, f"{e}. Saved postings were kept unchanged.")
    rows = parse_page(got.body.decode("utf-8", errors="replace"), source["sf_company"])
    if not rows:
        return RunResult("no_postings_found", "The careers page links to no jobs. Not treating that as 'all closed'. "
                                              "Saved postings were kept unchanged.")
    if len(rows) > MAX_JOBS:
        return RunResult("parse_failed", f"{len(rows)} jobs linked, more than the safety limit of {MAX_JOBS}. "
                                         "Saved postings were kept unchanged.")
    note = ("Job pages are on a SuccessFactors server whose robots.txt forbids reading, so only the careers page's "
            "list is shown.")
    return listed_jobs.save(source, out_root, rows, read=None, listing_sha=got.sha256, complete=True, limit=limit,
                            note=note)
