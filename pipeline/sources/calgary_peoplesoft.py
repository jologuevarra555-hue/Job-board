"""City of Calgary (https://www.calgary.ca/careers.html). Job details live on an Oracle PeopleSoft site,
recruiting.calgary.ca.

How it works (checked against the real pages your probe saved on 2026-10-15, see tests/fixtures/calgary_*):
 * The careers page is plain HTML. Under "Job opportunities", one table per category lists every open job: a link
   (with JobOpeningId=...) whose mms1 attribute names the category, and a "Closing date" cell such as 2026/10/26.
   There is no total count, no paging and no JSON-LD.
 * Each link opens a PeopleSoft job page. Opened without cookies it answers "You must have cookies enabled";
   with the anonymous guest-session cookies a browser would keep, it is a normal page. So the job pages are read
   through fetch.cookie_session(): in-memory cookies for one run, no sign-in.
 * A job page has the title, job ID, a location ("Calgary, Alberta, Canada"), Full-Time/Part-Time, Regular/Temporary
   and the posting text in several sections. The last section, "Position and Pay Information", holds "Label: value"
   lines (Business Unit, Union, Position Type, Compensation, Hours of work, Location, Apply By, Job ID ...).
 * The careers page is the source of truth for "is it listed". A job missing from a careers page that was read and
   understood is marked no longer listed (kept, never deleted). If the page suddenly shows less than half of the jobs
   listed last time, it is not trusted for that: nothing is marked as no longer listed and the run says why.
 * Job pages are downloaded when new, when the saved copy is older than refresh_hours (default a week, DEFAULT_REFRESH_HOURS), when the careers
   page shows a different closing date (an amendment), or when the last attempt failed.
 * Only the careers page and recruiting.calgary.ca job pages (Page=HRS_APP_JBPST_FL) are requested: never the apply,
   sign-in or account pages."""
import hashlib
import re
import time
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from bs4 import BeautifulSoup

from ..fetch import DEFAULT_REFRESH_HOURS, FetchError, cookie_session, fetch as default_fetch, robots_allows as default_robots, utcnow
from ..htmltext import html_to_text
from ..storage import read_json, write_bytes_atomic, write_json_atomic
from ..urls import absolute, canonical
from .goa_successfactors import parse_long_date

JOB_HOST = "recruiting.calgary.ca"
JOB_PAGE = "HRS_APP_JBPST_FL"
MAX_CHARS = 60_000
MAX_JOBS = 500            # more rows than that means the page changed: stop rather than download hundreds of pages
LABELS = ("Business Unit", "Union", "Position Type", "Compensation", "Hours of work", "Days of work", "Location",
          "Audience", "Apply By", "Job ID")
LABEL_RE = re.compile(r"^(" + "|".join(re.escape(l) for l in LABELS) + r")\s*:\s*(.*)$", re.I)


class ParseError(Exception):
    pass


class ExtractError(Exception):
    pass


class SessionRefused(ParseError):
    """The site answered with its 'cookies' error page instead of the job."""


def _clean(s) -> str:
    return " ".join((s or "").split())


# ------------------------------------------------------------------ the careers page
def job_link(href: str, base_url: str, job_host: str = JOB_HOST):
    """(canonical url, job id) for a PeopleSoft job page link on `job_host` (normally recruiting.calgary.ca), else None."""
    url = canonical(absolute(base_url, href))
    s = urlsplit(url)
    q = parse_qs(s.query)
    if s.scheme != "https" or s.netloc != job_host or q.get("Page") != [JOB_PAGE]:
        return None
    jid = (q.get("JobOpeningId") or [""])[0]
    return (url, jid) if jid.isdigit() else None


def slash_date(s):
    """'2026/10/26' -> '2026-10-26'. Anything else -> None."""
    m = re.fullmatch(r"(\d{4})/(\d{1,2})/(\d{1,2})", _clean(s))
    if not m:
        return None
    try:
        return datetime(int(m.group(1)), int(m.group(2)), int(m.group(3))).date().isoformat()
    except ValueError:
        return None


def parse_listing(html: str, base_url: str) -> list:
    """[{'url','job_id','title','category','closing_date','closing_text'}] in page order, one per job.
    Raises ParseError if the 'Job opportunities' section is missing (the page changed); [] if it has no jobs."""
    soup = BeautifulSoup(html, "html.parser")
    head = next((h for h in soup.find_all(["h1", "h2", "h3"]) if _clean(h.get_text(" ")).lower() == "job opportunities"),
                None)
    if head is None:
        raise ParseError("the 'Job opportunities' heading was not found on the careers page: the layout may have changed")
    rows, seen = [], set()
    for a in head.find_all_next("a", href=True):
        got = job_link(a["href"], base_url)
        if not got or got[0] in seen:
            continue
        url, jid = got
        tr = a.find_parent("tr")
        cell = tr.find("td", class_="job-closing-date") if tr else None
        closing_text = _clean(cell.get_text(" ")).removeprefix("Closing date:").strip() if cell else None
        seen.add(url)
        rows.append({"url": url, "job_id": jid, "title": _clean(a.get_text(" ")), "category": _clean(a.get("mms1")) or None,
                     "closing_date": slash_date(closing_text), "closing_text": closing_text or None})
    return rows


# ------------------------------------------------------------------ one job page
def read_labels(text: str) -> dict:
    found = {}
    for line in text.splitlines():
        m = LABEL_RE.match(line.strip())
        if m:
            key = next(l for l in LABELS if l.lower() == m.group(1).lower())
            if m.group(2).strip() and key not in found:
                found[key] = m.group(2).strip()
    return found


def parse_job_page(html: str, needs_id: bool = True) -> dict:
    """Raises SessionRefused for the site's cookie error page and ParseError for anything that is not a job page.
    Both are reported as retrieval problems, never as 'the job closed'. needs_id=False: a site that does not show the job ID
    on its job pages (Peel police); the caller then checks in another way that it is the right job."""
    soup = BeautifulSoup(html, "html.parser")
    title_tag = soup.find("title")
    page_text = _clean(soup.get_text(" "))[:3000].lower()
    if (title_tag and "error has occurred" in title_tag.get_text().lower()) or "must have cookies enabled" in page_text:
        raise SessionRefused("the site answered with its 'cookies' error page instead of the job")

    def field(i):
        el = soup.find(id=i)
        return _clean(el.get_text(" ")) if el else None
    title, jid = field("HRS_SCH_WRK2_POSTING_TITLE"), field("HRS_SCH_WRK2_HRS_JOB_OPENING_ID")
    sections = sorted(soup.find_all(id=re.compile(r"^HRS_SCH_PSTDSC_DESCRLONG\$\d+$")),
                      key=lambda e: int(e["id"].rsplit("$", 1)[1]))
    if not any(_clean(s.get_text(" ")) for s in sections):       # Durham and Toronto police: the text stands in the employer's own fields
        sections = sorted(soup.find_all(id=re.compile(r"^win0divHRS_SCH_PSTDSC_row\$\d+$")), key=lambda e: int(e["id"].rsplit("$", 1)[1]))
    if not title or not sections or (needs_id and not jid):
        raise ParseError("job details not found in the page: the site layout may have changed")
    text = "\n".join(t for t in (html_to_text(str(s)) for s in sections) if t)
    labels = read_labels(text)
    status = ", ".join(x for x in (field("HRS_SCH_WRK_HRS_REG_TEMP"), field("HRS_SCH_WRK_HRS_FULL_PART_TIME")) if x) or None
    apply_by = labels.get("Apply By")
    return {
        "source_job_id": jid,
        "title": title,
        "category": None,                       # comes from the careers page
        "employment_status": status,
        "position_type": labels.get("Position Type"),
        "department": labels.get("Business Unit"),
        "classification": None,
        "union": labels.get("Union"),
        "location": field("HRS_SCH_WRK_HRS_DESCRLONG"),
        "work_address": labels.get("Location"),
        "salary_text": labels.get("Compensation"),
        "hours_of_work": labels.get("Hours of work"),
        "days_of_work": labels.get("Days of work"),
        "audience": labels.get("Audience"),
        "posted_date": None,
        "closing_date": parse_long_date(apply_by),
        "closing_date_text": apply_by,
        "text": text[:MAX_CHARS] or None,
    }


# ------------------------------------------------------------------ the fetch step
def _age_hours(iso, now_iso):
    try:
        return (datetime.fromisoformat(now_iso) - datetime.fromisoformat(iso)) / timedelta(hours=1)
    except (TypeError, ValueError):
        return None


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots,
                 sleep=time.sleep, limit=None, delay=1.0):
    from ..run import RunResult      # imported here to avoid a circular import
    if fetch_fn is default_fetch:
        fetch_fn = cookie_session()  # tests pass their own downloader; real runs keep guest cookies for this run only
    out_dir = Path(out_root) / "raw" / source["id"]
    out_file = out_dir / "postings.json"
    existing = read_json(out_file, default=None) or {}
    old = {p["canonical_url"]: p for p in existing.get("postings", [])}
    listing_url = source["url"]
    refresh = float(source.get("refresh_hours", DEFAULT_REFRESH_HOURS))
    kept_msg = f"Kept {len(old)} existing postings unchanged."
    requests = [0]

    def get(url, **kw):
        if not robots_fn(url):
            raise FetchError("blocked by robots.txt")
        if requests[0]:
            sleep(delay)
        requests[0] += 1
        return fetch_fn(url, **kw)

    # 1. the careers page
    try:
        page = get(listing_url, expect="html")
    except FetchError as e:
        if "blocked by robots" in str(e):
            return RunResult("blocked_by_robots", f"robots.txt does not allow fetching {listing_url}")
        return RunResult("fetch_failed", f"{e}. {kept_msg}")
    write_bytes_atomic(out_dir / "listing.latest.html", page.body)
    try:
        rows = parse_listing(page.body.decode("utf-8", errors="replace"), page.final_url or listing_url)
    except ParseError as e:
        return RunResult("parse_failed", f"{e}. {kept_msg}")
    if not rows:
        return RunResult("no_postings_found", f"The careers page loaded but no job links were found in it. Not treating "
                                              f"that as 'all closed'. {kept_msg}")
    if len(rows) > MAX_JOBS:
        return RunResult("parse_failed", f"The careers page lists {len(rows)} job links, more than {MAX_JOBS}: the layout "
                                         f"may have changed. {kept_msg}")
    before = existing.get("listing_count") or 0
    trusted = not (before >= 10 and len(rows) < before / 2)
    now = utcnow()
    listed = {r["url"] for r in rows}
    todo = rows[:limit] if limit else rows

    # 2. job pages
    records, fetched_n = {}, 0
    for r in todo:
        url = r["url"]
        prior = old.get(url, {})
        rec = {
            "canonical_url": url, "source_job_id": prior.get("source_job_id") or r["job_id"],
            "title": prior.get("title") or r["title"], "section": r["category"],
            "company": source["company"], "posting_url": url, "listing_url": listing_url,
            "application_url": None,
            "first_seen": prior.get("first_seen", now), "last_seen": now, "listed_now": True,
            "document_text": prior.get("document_text"), "document_sha256": prior.get("document_sha256"),
            "document_pages": None, "document_fetched_at": prior.get("document_fetched_at"),
            "retrieval_error": None, "structured": prior.get("structured"),
            "listing_row": {"category": r["category"], "closing_date": r["closing_date"], "closing_text": r["closing_text"]},
        }
        age = _age_hours(prior.get("document_fetched_at"), now)
        fresh = (prior.get("structured") and not prior.get("retrieval_error") and age is not None and age < refresh
                 and (prior.get("listing_row") or {}).get("closing_text") == r["closing_text"])
        if not fresh:
            job_page = None
            try:
                fetched_n += 1
                job_page = get(url, expect="html")
                job = parse_job_page(job_page.body.decode("utf-8", errors="replace"))
                text = job.pop("text")
                rec.update(title=job["title"], source_job_id=job["source_job_id"], document_text=text,
                           document_fetched_at=job_page.fetched_at,
                           document_sha256=hashlib.sha256(text.encode("utf-8")).hexdigest() if text else None,
                           structured=job)
            except FetchError as e:
                rec["retrieval_error"] = str(e)     # previous text, if any, is kept above
            except ParseError as e:
                rec["retrieval_error"] = str(e)
                if job_page is not None and not isinstance(e, SessionRefused):
                    write_bytes_atomic(out_dir / "failed" / f"{r['job_id']}.html", job_page.body)
        if rec["structured"]:
            st = dict(rec["structured"])
            st["category"] = r["category"]
            # the careers page is read every run, so its closing date is the most recent one
            st["closing_date"] = r["closing_date"] or st.get("closing_date")
            st["closing_date_text"] = st.get("closing_date_text") or r["closing_text"]
            rec["structured"] = st
        records[url] = rec

    # 3. jobs we knew that are not on this run's careers page
    kept = []
    for url, prior in old.items():
        if url in records:
            continue
        prior = dict(prior)
        if trusted and not limit and url not in listed:
            prior["listed_now"] = False          # left the careers page: kept, not deleted
        kept.append(prior)

    postings = list(records.values()) + kept
    write_json_atomic(out_file, {
        "source_id": source["id"], "company": source["company"], "listing_url": listing_url,
        "retrieved_at": now, "listing_sha256": page.sha256, "listing_count": len(rows) if trusted else before,
        "postings": postings,
    })
    errors = sum(1 for p in records.values() if p["retrieval_error"])
    note = "" if trusted else (f" WARNING: the careers page shows {len(rows)} jobs, less than half of the {before} listed "
                               "last time, so nothing was marked as no longer listed this time.")
    return RunResult("ok", f"{len(records)} postings processed ({fetched_n} job pages downloaded), {errors} with "
                           f"retrieval problems, {sum(1 for p in postings if not p['listed_now'])} no longer listed.{note}",
                     postings)
