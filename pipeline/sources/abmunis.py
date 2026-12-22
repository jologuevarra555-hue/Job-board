"""Alberta Municipalities' job board (abmunis.ca/jobs), for towns and cities whose own careers site has a robot check.
The municipalities post these jobs there themselves: mostly office, technical and management jobs, not every job they
have. Its robots.txt allows /jobs (checked 2026-12-22).

 * the list: /jobs?page=<n> from 0, ten jobs a page, with "<n> jobs available"; each row has the job's title, type,
   organization, post date and closing date;
 * one job: /jobs/<name> with the closing date and the full posting text.

sources.json: "organization" is a pattern the organization's name must match in full. All these sources share the lane
"abmunis", and one run reads the list once for all of them. No HTTP happens in the parse functions."""
import hashlib
import re
import time

from bs4 import BeautifulSoup

from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from ..urls import absolute, canonical, same_site
from . import listed_jobs
from .listed_jobs import ParseError

LIST_AGE = 3600                    # seconds the list is reused by the other municipalities of the same run
MAX_PAGES = 40
_lists = {}


def _t(el):
    return " ".join(el.get_text(" ").split()) if el else ""


def _day(el):
    """The date of a <time datetime="2027-01-10T12:00:00Z"> (always written as noon, or with the local time)."""
    t = el.select_one("time[datetime]") if el else None
    return t["datetime"][:10] if t else None


def parse_listing(html: str, page_url: str):
    """(rows, number of jobs on the whole board) of one list page, every organization's jobs."""
    page = BeautifulSoup(html, "html.parser")
    m = re.search(r"([\d,]+) jobs? available", _t(page.select_one(".views-exposed-form__result")))
    if not m:
        raise ParseError("the number of jobs was not found on abmunis.ca: the page layout may have changed")

    def cell(row, name):
        c = row.select_one(f".views-field-{name}")
        if c:
            for label in c.select(".label"):
                label.extract()
        return c
    rows = []
    for r in page.select(".views-table__row"):
        a = r.find_parent("a", href=True)
        title, who = _t(cell(r, "title")), _t(cell(r, "field-organization"))
        if not a or not title or not who:
            continue
        url = canonical(absolute(page_url, a["href"]))
        if url.startswith("https://") and same_site(url, page_url):
            closing = cell(r, "field-date")
            rows.append({"url": url, "title": title, "organization": who, "category": _t(cell(r, "field-job-type")) or None,
                         "posted_date": _day(cell(r, "created")), "closing_date": _day(closing),
                         "closing_text": _t(closing) or None})
    return rows, int(m.group(1).replace(",", ""))


def parse_job_page(html: str, url: str) -> dict:
    page = BeautifulSoup(html, "html.parser")
    body = page.select_one('[class*="job-postingbody"]')
    text = html_to_text(str(body.select_one(".items") or body)).strip() if body else ""
    if len(text) < 100:
        raise ParseError("the job's text was not found on abmunis.ca: the page layout may have changed")
    how = page.select_one('[class*="job-postingfield-application-return"]')
    if how:                                              # "Application Return": where and how to apply
        text += "\n\nHow to apply\n" + re.sub(r"^\s*Application Return\s*", "", html_to_text(str(how))).strip()
    when = page.select_one('[class*="job-postingfield-date"]')
    return {"text": text, "closing_date": _day(when), "closing_text": re.sub(r"^Closing date\s*", "", _t(when)) or None}


def read_board(get, url):
    """(every job on the board, sha256 of the pages, complete)"""
    rows, sha, total = {}, hashlib.sha256(), 0
    for n in range(MAX_PAGES):
        at = f"{url}?page={n}" if n else url
        page = get(at, expect="html")
        found, total = parse_listing(page.body.decode("utf-8", errors="replace"), page.final_url or at)
        sha.update(page.body)
        new = [r for r in found if r["url"] not in rows]
        rows.update((r["url"], r) for r in new)
        if not new or len(rows) >= total:
            break
    if total and not rows:
        raise ParseError(f"abmunis.ca says {total} jobs but none could be read: the page layout may have changed")
    return list(rows.values()), sha.hexdigest(), len(rows) >= total


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep,
                 limit=None, delay=1.0, clock=time.monotonic):
    from ..run import RunResult
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, float(source.get("crawl_delay", 0))))
    try:
        saved = _lists.get(source["url"])
        if fetch_fn is default_fetch and saved and clock() - saved[0] < LIST_AGE:
            everything, sha, complete = saved[1]
        else:
            everything, sha, complete = read_board(get, source["url"])
            _lists[source["url"]] = (clock(), (everything, sha, complete))
    except (FetchError, ParseError) as e:
        kind = "fetch_failed" if isinstance(e, FetchError) else "parse_failed"
        return RunResult(kind, f"{e}. Saved postings were kept unchanged.")
    rows = [dict(r) for r in everything if re.fullmatch(source["organization"], r["organization"], re.I)]

    def read(row):
        got = get(row["url"], expect="html")
        return parse_job_page(got.body.decode("utf-8", errors="replace"), row["url"])

    return listed_jobs.save(source, out_root, rows, read=read, listing_sha=sha, complete=complete, limit=limit,
                            note="" if rows else f"{source['company']} has no jobs on abmunis.ca right now.")
