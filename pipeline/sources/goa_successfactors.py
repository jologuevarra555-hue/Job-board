"""Government of Alberta (https://jobpostings.alberta.ca), a SAP SuccessFactors careers site.

How it works (checked against the real pages your probe saved on 2026-10-14, see tests/fixtures/alberta_*):
 * The search page is plain HTML: 25 jobs per page, "Results 1 - 25 of 137", and more pages by adding
   &startrow=25, &startrow=50 ... to the address. Each row gives title, location and posting date.
 * Each job page holds a "Job Information" block of "Label: value" lines (Job Requisition ID, Ministry,
   Closing Date, Classification, Salary ...). There is no JSON-LD, and the sitemap's changed-dates are all
   identical, so neither is used.
 * The listing is the source of truth for "is it listed". It is trusted only when every page was read and the
   number of jobs found equals the total the site announced. Otherwise nothing is marked as no longer listed.
 * Job pages are downloaded when new, or when the saved copy is older than refresh_hours (default a week, DEFAULT_REFRESH_HOURS).
 * Closing text that is not a date ("Open until suitable candidate found") is kept as text; the closing date
   stays empty, which the filters treat as unknown, never as open.
 * Only /search/ and /job/ pages are requested: never /applybutton/, /talentcommunity/ or /services/."""
import hashlib
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from bs4 import BeautifulSoup

from ..fetch import DEFAULT_REFRESH_HOURS, FetchError, fetch as default_fetch, robots_allows as default_robots, utcnow
from ..htmltext import html_to_text
from ..storage import read_json, write_bytes_atomic, write_json_atomic
from ..urls import absolute, canonical, same_site

SITE = "https://jobpostings.alberta.ca/"
MAX_PAGES = 20            # 500 jobs: more than that means something changed, so stop
MAX_CHARS = 60_000
JOB_PATH = re.compile(r"^/job/[^/]+/(\d+)/?$")
LABELS = ("Job Title", "Job Requisition ID", "Ministry", "Location", "Full or Part-Time", "Hours of Work",
          "Permanent/Temporary/Wage", "Permanent/Temporary", "Scope", "Closing Date", "Classification", "Salary")
LABEL_RE = re.compile(r"(?<![A-Za-z/])(" + "|".join(re.escape(l) for l in sorted(LABELS, key=len, reverse=True))
                      + r")\s*:\s*")
MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


class ParseError(Exception):
    pass


class ExtractError(Exception):
    pass


# ------------------------------------------------------------------ the search pages
def parse_search_page(html: str, base_url: str) -> dict:
    """{'rows': [{'url','job_id','title','location','posted'}], 'total': int or None, 'first': int or None,
    'page2': the site's own address for results page 2, or None}."""
    soup = BeautifulSoup(html, "html.parser")
    rows = []
    for tr in soup.select("tr.data-row"):
        a = tr.select_one("a.jobTitle-link")
        if not a or not a.get("href"):
            continue
        url = canonical(absolute(base_url, a["href"]))
        m = JOB_PATH.match(urlsplit(url).path)
        if not m or not same_site(url, base_url):
            continue
        loc = tr.select_one("td.colLocation .jobLocation")
        date_ = tr.select_one("td.colDate .jobDate")
        rows.append({"url": url, "job_id": m.group(1), "title": " ".join(a.get_text(" ").split()),
                     "location": " ".join(loc.get_text(" ").split()) if loc else None,
                     "posted": parse_long_date(date_.get_text(" ")) if date_ else None})
    total = first = None
    label = soup.select_one(".paginationLabel")
    if label:
        m = re.search(r"(\d+)\D+(\d+)\D+of\D+(\d+)", label.get_text(" "))
        if m:
            first, total = int(m.group(1)), int(m.group(3))
    link = soup.select_one('a[title="Page 2"][href]')
    return {"rows": rows, "total": total, "first": first,
            "page2": absolute(base_url, link["href"]) if link else None}


def page_url(first_url: str, startrow: int) -> str:
    s = urlsplit(first_url)
    q = [(k, v) for k, v in parse_qsl(s.query, keep_blank_values=True) if k != "startrow"]
    if startrow:
        q.append(("startrow", str(startrow)))
    return urlunsplit((s.scheme, s.netloc, s.path, urlencode(q), ""))


# ------------------------------------------------------------------ dates and labels
def parse_long_date(s):
    """'October 14, 2026', 'Oct 2, 2026' or '14 October 2026' -> '2026-10-14'. Anything else -> None."""
    if not isinstance(s, str):
        return None
    for pat, order in ((r"\b([A-Za-z]{3,9})\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})\b", "mdy"),
                       (r"\b(\d{1,2})\s+([A-Za-z]{3,9})\.?,?\s+(\d{4})\b", "dmy")):
        m = re.search(pat, s)
        if not m:
            continue
        mon, day, year = (m.group(1), m.group(2), m.group(3)) if order == "mdy" else (m.group(2), m.group(1), m.group(3))
        n = MONTHS.get(mon[:3].lower())
        if not n or not (mon.lower() == mon[:3].lower() or mon.lower() in (
                "january", "february", "march", "april", "june", "july", "august", "september", "sept", "october",
                "november", "december")):
            continue
        try:
            return datetime(int(year), n, int(day)).date().isoformat()
        except ValueError:
            continue
    return None


def read_labels(text: str) -> dict:
    """First value of each known 'Label: value' in the first 60 lines. Labels that share a line are split apart."""
    found = {}
    for line in text.splitlines()[:60]:
        marks = list(LABEL_RE.finditer(line))
        for i, m in enumerate(marks):
            end = marks[i + 1].start() if i + 1 < len(marks) else len(line)
            key = "Permanent/Temporary" if m.group(1).startswith("Permanent/Temporary") else m.group(1)
            value = line[m.end():end].strip(" ;,")
            if value and key not in found:
                found[key] = value
    return found


# ------------------------------------------------------------------ one job page
def parse_job_page(html: str, site: str = SITE) -> dict:
    """Raises ParseError if the page does not look like a job page, which is reported as a retrieval problem and
    never treated as 'the job closed'. `site` is the address relative apply links are read against."""
    soup = BeautifulSoup(html, "html.parser")
    desc = soup.select_one(".jobdescription")
    h1 = soup.select_one("#job-title") or soup.select_one("h1")
    if desc is None or h1 is None or not h1.get_text(strip=True):
        raise ParseError("job details not found in the page: the site layout may have changed")
    text = html_to_text(str(desc))
    labels = read_labels(text)
    if "Job Requisition ID" not in labels and "Closing Date" not in labels:
        raise ParseError("the 'Job Information' lines were not found in the page: the layout may have changed")
    posted = soup.select_one("#job-date")
    geo = soup.select_one(".jobGeoLocation")
    meta = {m.get("itemprop"): m.get("content") for m in soup.select("meta[itemprop]") if m.get("content")}
    closing_text = labels.get("Closing Date")
    perm, hours = labels.get("Permanent/Temporary"), labels.get("Full or Part-Time")
    status = ", ".join(x for x in (perm, hours) if x) or None
    header_loc = " ".join(geo.get_text(" ").split()) if geo else None
    ap = soup.select_one("a.apply")
    return {
        "source_job_id": labels.get("Job Requisition ID"),
        "title": " ".join(h1.get_text(" ").split()),
        "category": None,
        "employment_status": status,
        "department": labels.get("Ministry"),
        "classification": labels.get("Classification"),
        "location": labels.get("Location") or header_loc,
        "header_location": header_loc,
        "salary_text": labels.get("Salary"),
        "scope": labels.get("Scope"),
        "hours_of_work": labels.get("Hours of Work"),
        "posted_date": parse_long_date(posted.get_text(" ")) if posted else None,
        "closing_date": parse_long_date(closing_text),
        "closing_date_text": closing_text,
        "valid_through_text": meta.get("validThrough"),
        "application_url": absolute(site, ap["href"]) if ap and ap.get("href") else None,
        "text": text[:MAX_CHARS] or None,
    }


# ------------------------------------------------------------------ the fetch step
def _age_hours(iso, now_iso):
    try:
        a = datetime.fromisoformat(iso)
        b = datetime.fromisoformat(now_iso)
        return (b - a) / timedelta(hours=1)
    except (TypeError, ValueError):
        return None


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots,
                 sleep=time.sleep, limit=None, delay=1.0):
    from ..run import RunResult      # imported here to avoid a circular import
    out_dir = Path(out_root) / "raw" / source["id"]
    out_file = out_dir / "postings.json"
    existing = read_json(out_file, default=None) or {}
    old = {p["canonical_url"]: p for p in existing.get("postings", [])}
    gone_old, gone = existing.get("gone") or {}, {}
    first_url = source["url"]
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

    # 1. read every page of the search results
    seen, total, startrow, per_page, template = {}, None, 0, None, None
    try:
        for n in range(MAX_PAGES):
            url = first_url if n == 0 else page_url(template, startrow)
            page = get(url, expect="html")
            if n == 0:
                write_bytes_atomic(out_dir / "listing.latest.html", page.body)
            try:
                got = parse_search_page(page.body.decode("utf-8", errors="replace"), first_url)
            except Exception as e:      # BeautifulSoup is forgiving, but never trust a page blindly
                raise ParseError(str(e)) from e
            if n == 0:
                if got["total"] is None:
                    return RunResult("parse_failed", "The search page has no 'Results x of N' line: the layout may "
                                                     f"have changed. {kept_msg}")
                total, per_page, template = got["total"], len(got["rows"]), got["page2"]
                if total > per_page and not template:
                    return RunResult("parse_failed", "The search page has no link to page 2: the layout may have "
                                                     f"changed. {kept_msg}")
            if not got["rows"]:
                break
            for r in got["rows"]:
                seen.setdefault(r["url"], r)
            startrow += per_page
            if startrow >= total:
                break
    except FetchError as e:
        if "blocked by robots" in str(e) and not seen:
            return RunResult("blocked_by_robots", f"robots.txt does not allow fetching {first_url}")
        return RunResult("fetch_failed", f"{e}. {kept_msg}")
    except ParseError as e:
        return RunResult("parse_failed", f"{e}. {kept_msg}")
    if not seen:
        if total == 0:
            return RunResult("no_postings_found", f"The site says it lists 0 jobs. Not treating that as 'all closed'. {kept_msg}")
        return RunResult("no_postings_found", f"The search pages loaded but no jobs were found in them. {kept_msg}")
    complete = len(seen) == total
    now = utcnow()
    todo = list(seen.values())[:limit] if limit else list(seen.values())

    # 2. job pages
    records, fetched_n = {}, 0
    for r in todo:
        url, job_id = r["url"], r["job_id"]
        prior = old.get(url, {})
        if not prior.get("structured") and url in gone_old and gone_old[url].get("listing_date") == r["posted"]:
            gone[url] = gone_old[url]
            continue
        rec = {
            "canonical_url": url, "source_job_id": prior.get("source_job_id"),
            "title": prior.get("title") or r["title"], "section": prior.get("section"),
            "company": source["company"], "posting_url": url, "listing_url": first_url,
            "application_url": prior.get("application_url"),
            "first_seen": prior.get("first_seen", now), "last_seen": now, "listed_now": True,
            "document_text": prior.get("document_text"), "document_sha256": prior.get("document_sha256"),
            "document_pages": None, "document_fetched_at": prior.get("document_fetched_at"),
            "retrieval_error": None, "sitemap_lastmod": None, "structured": prior.get("structured"),
            "removed_by_site": prior.get("removed_by_site"),
            "listing_row": {"location": r["location"], "posted": r["posted"]},
        }
        rec["listed_now"] = rec["removed_by_site"] is None
        age = _age_hours(prior.get("document_fetched_at"), now)
        fresh = (prior.get("structured") and not prior.get("retrieval_error")
                 and age is not None and age < refresh and prior.get("listing_row", {}).get("posted") == r["posted"])
        page = None
        if not fresh:
            try:
                fetched_n += 1
                page = get(url, expect="html")
                job = parse_job_page(page.body.decode("utf-8", errors="replace"))
                text = job.pop("text")
                rec.update(title=job["title"], source_job_id=job["source_job_id"] or job_id,
                           application_url=job["application_url"], document_text=text,
                           document_fetched_at=page.fetched_at,
                           document_sha256=hashlib.sha256(text.encode("utf-8")).hexdigest() if text else None,
                           structured=job, removed_by_site=None, listed_now=True)
            except FetchError as e:
                if e.status == 410:
                    # "Gone": the site states the page was removed on purpose; the only error treated as closed.
                    if prior.get("structured"):
                        rec.update(removed_by_site={"status": 410, "checked_at": now}, listed_now=False)
                    else:
                        gone[url] = {"status": 410, "checked_at": now, "listing_date": r["posted"]}
                        continue
                else:
                    rec["retrieval_error"] = str(e)
            except ParseError as e:
                rec["retrieval_error"] = str(e)
                if page is not None:
                    write_bytes_atomic(out_dir / "failed" / f"{job_id}.html", page.body)
        records[url] = rec

    # 3. jobs we knew that are not in this run's results
    kept = []
    for url, prior in old.items():
        if url in records:
            continue
        if url in gone and not prior.get("structured"):
            continue
        prior = dict(prior)
        if complete and not limit and url not in seen:
            prior["listed_now"] = False          # left the full listing: kept, not deleted
        kept.append(prior)

    postings = list(records.values()) + kept
    write_json_atomic(out_file, {
        "source_id": source["id"], "company": source["company"], "listing_url": first_url,
        "retrieved_at": now, "listing_sha256": None, "listing_total": total, "listing_complete": complete,
        "postings": postings, "gone": gone,
    })
    errors = sum(1 for p in records.values() if p["retrieval_error"])
    note = "" if complete or limit else (f" WARNING: the site announced {total} jobs but {len(seen)} were found, so "
                                          "nothing was marked as no longer listed this time.")
    return RunResult("ok", f"{len(records)} postings processed ({fetched_n} job pages downloaded), {errors} with "
                           f"retrieval problems, {sum(1 for p in postings if not p['listed_now'])} no longer listed, "
                           f"{len(gone)} removed by the site before they could be read (HTTP 410).{note}", postings)
