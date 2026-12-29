"""The fetch step shared by careers sites that are plain HTML: one listing page that names every open job, and (usually) one
public page per job with its posting text. Used by the Bissell Centre, Strathcona County, City of Beaumont and City of
Grande Prairie collectors; each of those modules only turns HTML into data (no HTTP happens there).

The rules are the City of Calgary collector's, unchanged:
 * The listing page is the source of truth for "is it listed". A job missing from a listing that was read and understood is
   marked no longer listed (kept, never deleted). If the listing suddenly shows less than half of the jobs listed last time
   (and there were at least 10), it is not trusted for that: nothing is marked no longer listed and the run says why.
   "list_changed" in sources.json says that the list was made shorter on purpose (see listed_jobs.py): the first count after it is trusted.
 * A job page is downloaded when the job is new, when the saved copy is older than refresh_hours (default a week, DEFAULT_REFRESH_HOURS), when the
   listing shows a different closing date (an amendment), or when the last attempt failed.
 * Every request checks robots.txt first and waits between requests (the source's crawl_delay if it is longer).
 * A failed job page keeps the previously saved text; the failure is recorded, never treated as "the job closed".

A site module provides:
  parse_listing(html, base_url) -> [{"url", "job_id", "title", "category", "closing_date", "closing_text", ...}]
  parse_job_page(html, url)     -> {"title", "source_job_id", "employment_status", "department", "classification",
                                    "location", "salary_text", "closing_date", "closing_date_text", "text", ...}
  ParseError
and sets JOB_PAGES = False when the site has no readable job pages (the listing row is then all there is), and
DROP_MISSING = True to leave out a new job whose page does not exist (HTTP 404 or 410). parse_job_page may raise LeftOut for a
posting that is not for the public."""
import hashlib
import time
from datetime import datetime, timedelta
from pathlib import Path

from ..fetch import DEFAULT_REFRESH_HOURS, FetchError, fetch as default_fetch, robots_allows as default_robots, utcnow
from ..left_out import left_out
from ..storage import read_json, write_bytes_atomic, write_json_atomic


class LeftOut(Exception):
    """The posting says it is not for the public (own_pages' "skip_text"): it is not saved, and a saved copy is taken out."""


MAX_JOBS = 500          # more rows than that means the page changed: stop rather than download hundreds of pages
MAX_CHARS = 60_000


def _age_hours(iso, now_iso):
    try:
        return (datetime.fromisoformat(now_iso) - datetime.fromisoformat(iso)) / timedelta(hours=1)
    except (TypeError, ValueError):
        return None


def listing_fields(row: dict) -> dict:
    """What a listing row itself says, in the structured form normalize reads (used alone when there is no job page)."""
    return {"source_job_id": row.get("job_id"), "title": row.get("title"), "category": row.get("category"),
            "employment_status": row.get("employment_status"), "department": row.get("department"),
            "classification": None, "location": row.get("location"), "salary_text": None,
            "closing_date": row.get("closing_date"), "closing_date_text": row.get("closing_text")}


def fetch_source(site, source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots,
                 sleep=time.sleep, limit=None, delay=1.0):
    from ..run import RunResult      # imported here to avoid a circular import
    out_dir = Path(out_root) / "raw" / source["id"]
    out_file = out_dir / "postings.json"
    existing = read_json(out_file, default=None) or {}
    old = {p["canonical_url"]: p for p in existing.get("postings", [])}
    listing_url = source["url"]
    refresh = float(source.get("refresh_hours", DEFAULT_REFRESH_HOURS))
    delay = max(float(delay), float(source.get("crawl_delay", 0)))
    kept_msg = f"Kept {len(old)} existing postings unchanged."
    requests = [0]
    job_pages = getattr(site, "JOB_PAGES", True)

    def get(url, **kw):
        if not robots_fn(url):
            raise FetchError("blocked by robots.txt")
        if requests[0]:
            sleep(delay)
        requests[0] += 1
        return fetch_fn(url, **kw)

    # 1. the listing page
    try:
        page = get(listing_url, expect="html")
    except FetchError as e:
        if "blocked by robots" in str(e):
            return RunResult("blocked_by_robots", f"robots.txt does not allow fetching {listing_url}")
        return RunResult("fetch_failed", f"{e}. {kept_msg}")
    write_bytes_atomic(out_dir / "listing.latest.html", page.body)
    try:
        rows = site.parse_listing(page.body.decode("utf-8", errors="replace"), page.final_url or listing_url)
    except site.ParseError as e:
        return RunResult("parse_failed", f"{e}. {kept_msg}")
    if not rows:
        return RunResult("no_postings_found", f"The careers page loaded but no job links were found in it. Not treating "
                                              f"that as 'all closed'. {kept_msg}")
    if len(rows) > MAX_JOBS:
        return RunResult("parse_failed", f"The careers page lists {len(rows)} jobs, more than {MAX_JOBS}: the layout "
                                         f"may have changed. {kept_msg}")
    rows = [r for r in rows if not left_out(source, r.get("title"))]          # "skip_titles" in sources.json
    changed = str(source.get("list_changed") or "")                           # as in listed_jobs.py
    recounted = str(existing.get("recounted_at") or "") >= changed
    before = (existing.get("listing_count") or 0) if recounted else 0
    trusted = not (before >= 10 and len(rows) < before / 2)
    now = utcnow()
    listed = {r["url"] for r in rows}
    todo = rows[:limit] if limit else rows

    # 2. job pages
    records, fetched_n, not_public = {}, 0, set()
    for r in todo:
        url = r["url"]
        prior = old.get(url, {})
        rec = {
            "canonical_url": url, "source_job_id": prior.get("source_job_id") or r.get("job_id"),
            "title": prior.get("title") or r["title"], "section": r.get("category"),
            "company": source["company"], "posting_url": url, "listing_url": listing_url,
            "application_url": None,
            "first_seen": prior.get("first_seen", now), "last_seen": now, "listed_now": True,
            "document_text": prior.get("document_text"), "document_sha256": prior.get("document_sha256"),
            "document_pages": None, "document_fetched_at": prior.get("document_fetched_at"),
            "retrieval_error": None, "structured": prior.get("structured"),
            "listing_row": {k: r.get(k) for k in ("category", "closing_date", "closing_text", "employment_status")},
        }
        if job_pages:
            age = _age_hours(prior.get("document_fetched_at"), now)
            fresh = (prior.get("structured") and not prior.get("retrieval_error") and age is not None and age < refresh
                     and (prior.get("listing_row") or {}).get("closing_text") == r.get("closing_text"))
            if not fresh:
                job_page = None
                try:
                    fetched_n += 1
                    job_page = get(url, expect="html")
                    job = site.parse_job_page(job_page.body.decode("utf-8", errors="replace"), url)
                    text = (job.pop("text") or "")[:MAX_CHARS] or None
                    rec.update(title=job.get("title") or rec["title"], source_job_id=job.get("source_job_id") or rec["source_job_id"],
                               document_text=text, document_fetched_at=job_page.fetched_at,
                               document_sha256=hashlib.sha256(text.encode("utf-8")).hexdigest() if text else None,
                               structured=job)
                except FetchError as e:
                    if getattr(site, "DROP_MISSING", False) and e.status in (404, 410) and not prior:
                        continue                        # a dead link on the careers page
                    rec["retrieval_error"] = str(e)     # previous text, if any, is kept above
                except LeftOut:
                    not_public.add(url)
                    continue
                except site.ParseError as e:
                    rec["retrieval_error"] = str(e)
                    if job_page is not None:
                        write_bytes_atomic(out_dir / "failed" / f"{hashlib.sha256(url.encode()).hexdigest()[:16]}.html", job_page.body)
        else:
            rec["structured"] = listing_fields(r)
            rec["title"] = r["title"]
        if rec["structured"]:
            st = dict(rec["structured"])
            # the listing is read every run, so what it says (category, closing date) is the most recent
            st["category"] = r.get("category") or st.get("category")
            st["closing_date"] = r.get("closing_date") or st.get("closing_date")
            st["closing_date_text"] = r.get("closing_text") or st.get("closing_date_text")
            st["employment_status"] = st.get("employment_status") or r.get("employment_status")
            st["department"] = st.get("department") or r.get("department")
            st["location"] = st.get("location") or r.get("location")
            rec["structured"] = st
        records[url] = rec

    # 3. jobs we knew that are not on this run's listing
    kept = []
    for url, prior in old.items():
        if url in records or url in not_public or left_out(source, prior.get("title")):
            continue
        prior = dict(prior)
        if trusted and not limit and url not in listed:
            prior["listed_now"] = False          # left the careers page: kept, not deleted
        kept.append(prior)

    postings = list(records.values()) + kept
    write_json_atomic(out_file, {
        "source_id": source["id"], "company": source["company"], "listing_url": listing_url,
        "retrieved_at": now, "listing_sha256": page.sha256, "listing_count": len(rows) if trusted else before,
        **({"recounted_at": existing.get("recounted_at") if recounted or limit else now} if changed else {}),
        "postings": postings,
    })
    errors = sum(1 for p in records.values() if p["retrieval_error"])
    note = "" if trusted else (f" WARNING: the careers page shows {len(rows)} jobs, less than half of the {before} listed "
                               "last time, so nothing was marked as no longer listed this time.")
    pages = f" ({fetched_n} job pages downloaded)" if job_pages else " (listing only: this site has no readable job pages)"
    return RunResult("ok", f"{len(records)} postings processed{pages}, {errors} with retrieval problems, "
                           f"{sum(1 for p in postings if not p['listed_now'])} no longer listed."
                           + (f" {len(not_public)} not for the public were left out." if not_public else "") + note, postings)
