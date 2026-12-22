"""Maple Leaf Foods (mapleleaffoods.com), checked against the real pages on 2026-12-22. The company's own website carries every
job as data inside its pages; its robots.txt allows them. (The hiring system behind it, SmartRecruiters, does not let robots
read its data address, so that is never asked.) Two kinds of page are read, no HTTP happens in the parse functions:
 * the job list, /careers/job-search/: <div class="wp-block-mlfcorp-jobs-listing" data-jobs="[...]">, every job at once:
   {"id", "title", "slug", "location": {"city", "state", "region"}, "country_code": "ca", "date_posted", "language"};
 * one job, /careers/job-search/job-details/<id>-<slug>/: <div class="wp-block-mlfcorp-jobs-single" data-job="{...}">: the
   same, plus "address", "date_created", "description" (HTML, the whole posting) and "apply_url".
Only jobs with country_code "ca" are kept (it hires in the United States too). On 2026-12-22 the list page once came without
its list (run 51072481739) and was whole again minutes later: it is then asked for one more time after a pause."""
import json
import re
import time

from bs4 import BeautifulSoup

from ..extract import extract_fields
from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from . import listed_jobs
from .listed_jobs import ParseError

LIST, JOB = "wp-block-mlfcorp-jobs-listing", "wp-block-mlfcorp-jobs-single"
MAX_JOBS = 2000
PAUSE = 30           # seconds before the list page is asked for a second time


def _s(v):
    return " ".join(str(v).split()) or None if v not in (None, "") else None


def _data(html: str, block: str, attribute: str, kind: type):
    soup = BeautifulSoup(html, "html.parser")
    box = soup.find("div", class_=block, attrs={attribute: True})
    if box is None:
        empty = soup.find("div", class_=block)
        raise ParseError(f"the page '{_s(soup.title.get_text()) if soup.title else None}' ({len(html)} characters) has "
                         + (f"a {block} block with only {', '.join(sorted(empty.attrs))}" if empty else f"no {block} block")
                         + f", not {attribute}: the site layout may have changed")
    try:
        got = json.loads(box[attribute])
    except ValueError as e:
        raise ParseError(f"{attribute} is not readable: {e}") from e
    if not isinstance(got, kind):
        raise ParseError(f"{attribute} holds something else than expected: the site layout may have changed")
    return got


def place(job: dict):
    where = job.get("location") or {}
    town = re.sub(r"^WFH\b.*", "Remote", _s(where.get("city")) or "")          # "WFH - BC": work from home
    return ", ".join(x for x in (town, _s(where.get("state"))) if x) or None


def day(iso):
    m = re.match(r"\d{4}-\d\d-\d\d(?=T|$)", iso or "")
    return m.group(0) if m else None


def parse_listing(html: str, base_url: str) -> list:
    rows = []
    for j in _data(html, LIST, "data-jobs", list):
        if not (j.get("id") and _s(j.get("title"))):
            raise ParseError("a job in the list has no id or title: the site layout may have changed")
        if (j.get("country_code") or "").lower() != "ca":
            continue
        rows.append({"url": f"{base_url.rstrip('/')}/job-details/{j['id']}-{j.get('slug') or ''}/", "job_id": str(j["id"]),
                     "title": _s(j["title"]), "location": place(j), "posted_date": day(j.get("date_posted"))})
    return rows


def parse_job_page(html: str) -> dict:
    j = _data(html, JOB, "data-job", dict)
    text = html_to_text(j.get("description") or "").strip()
    if not (_s(j.get("title")) and text):
        raise ParseError("the job's title or text was not found: it may have closed, or the site layout has changed")
    found, _ = extract_fields(text)
    return {"title": _s(j["title"]), "location": place(j), "posted_date": day(j.get("date_created")),
            "salary_text": found.get("salary_text"), "application_url": j.get("apply_url") or None, "text": text}


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, limit=None, delay=1.0):
    from ..run import RunResult      # imported here to avoid a circular import
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, float(source.get("crawl_delay", 0))))
    try:
        page = get(source["url"], expect="html")
        try:
            rows = parse_listing(page.body.decode("utf-8", errors="replace"), source["url"])
        except ParseError:
            sleep(PAUSE)
            page = get(source["url"], expect="html")
            rows = parse_listing(page.body.decode("utf-8", errors="replace"), source["url"])
    except (FetchError, ParseError) as e:
        kind = "parse_failed" if isinstance(e, ParseError) else "blocked_by_robots" if "robots.txt" in str(e) else "fetch_failed"
        return RunResult(kind, f"{e}. Saved postings were kept unchanged.")
    if len(rows) > MAX_JOBS:
        return RunResult("parse_failed", f"{len(rows)} jobs listed, more than the safety limit. Nothing was changed.")

    def read(row):
        return parse_job_page(get(row["url"], expect="html").body.decode("utf-8", errors="replace"))
    return listed_jobs.save(source, out_root, rows, read=read, listing_sha=page.sha256, limit=limit)
