"""Stage 1 orchestration: fetch the listing, find the postings, fetch each posting document,
and write raw records. Fetching and extraction are injected/imported, never mixed in here.

Safety rules:
 * A failed or suspicious run never overwrites postings.json.
 * A posting missing from a *successful* listing is marked listed_now=false, never deleted.
 * If one document fails to download, its previously retrieved text is kept.
 * A document already read is not downloaded again until it is older than refresh_hours (default a week): the listing,
   read every run, is what finds new postings and closed ones."""
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from .fetch import DEFAULT_REFRESH_HOURS, FetchError, fetch as default_fetch, robots_allows as default_robots, utcnow
from . import learned, own_scraper, site_check
from .sources import ADAPTERS
from .storage import read_json, write_bytes_atomic, write_json_atomic


@dataclass
class RunResult:
    status: str  # ok | blocked_by_robots | fetch_failed | parse_failed | no_postings_found
    message: str = ""
    postings: list = field(default_factory=list)

    @property
    def ok(self):
        return self.status == "ok"


def _age_hours(iso, now_iso):
    try:
        return (datetime.fromisoformat(now_iso) - datetime.fromisoformat(iso)) / timedelta(hours=1)
    except (TypeError, ValueError):
        return None


def run_source(source, out_root, **kw) -> RunResult:
    begun, result = time.monotonic(), None
    try:
        with site_check.reading(source), own_scraper.reading(source):      # so that a page is only taken from this employer's own addresses, the way it needs
            result = _run_source(source, out_root, **kw)
        return result
    finally:
        learned.note_run(source, result, time.monotonic() - begun)       # only on the owner's computer, and only the collector's


def _run_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots,
                sleep=time.sleep, limit=None, delay=1.0) -> RunResult:
    adapter = ADAPTERS[source["adapter"]]
    if source.get("browser_identity") and fetch_fn is default_fetch:
        from .fetch import browser_fetch, browser_robots_allows
        fetch_fn, robots_fn = browser_fetch, browser_robots_allows
    if source.get("read_anyway") and fetch_fn is default_fetch:
        from . import anyway                 # its site refuses automatic readers; the owner allowed this employer to be read
        fetch_fn, robots_fn = anyway.reader(source)
    if hasattr(adapter, "fetch_source"):     # sources that are not "a page of PDF links" bring their own fetch step
        return adapter.fetch_source(source, out_root, fetch_fn=fetch_fn, robots_fn=robots_fn,
                                    sleep=sleep, limit=limit, delay=delay)
    out_dir = Path(out_root) / "raw" / source["id"]
    out_file = out_dir / "postings.json"
    existing = read_json(out_file, default=None) or {}
    old = {p["canonical_url"]: p for p in existing.get("postings", [])}
    listing_url = source["url"]

    try:
        if not robots_fn(listing_url):
            return RunResult("blocked_by_robots", f"robots.txt does not allow fetching {listing_url}")
        listing = fetch_fn(listing_url, expect="html")
    except FetchError as e:
        return RunResult("fetch_failed", f"{e}. Kept {len(old)} existing postings unchanged.")

    write_bytes_atomic(out_dir / "listing.latest.html", listing.body)  # raw evidence, for debugging and fixtures
    try:
        refs = adapter.parse_listing(listing.body.decode("utf-8", errors="replace"), listing.final_url)
    except adapter.ParseError as e:
        return RunResult("parse_failed", f"{e}. Kept {len(old)} existing postings unchanged.")
    if not refs:
        return RunResult("no_postings_found",
                         f"The page loaded but no postings were found. Not treating that as 'all closed'. "
                         f"Kept {len(old)} existing postings unchanged.")

    now = utcnow()
    listed = {r.url for r in refs}
    records = {}
    refresh = float(source.get("refresh_hours", DEFAULT_REFRESH_HOURS))
    downloads = 0
    for ref in refs[:limit] if limit else refs:
        prior = old.get(ref.url, {})
        rec = {
            "canonical_url": ref.url, "source_job_id": None, "title": ref.title, "section": ref.section,
            "company": source["company"], "posting_url": ref.url, "listing_url": listing_url,
            "application_url": None,
            "first_seen": prior.get("first_seen", now), "last_seen": now, "listed_now": True,
            "document_text": prior.get("document_text"), "document_sha256": prior.get("document_sha256"),
            "document_pages": prior.get("document_pages"), "document_fetched_at": prior.get("document_fetched_at"),
            "retrieval_error": None,
        }
        age = _age_hours(prior.get("document_fetched_at"), now)
        if prior.get("document_text") and not prior.get("retrieval_error") and age is not None and age < refresh:
            records[ref.url] = rec       # already read and still fresh: kept as it is, not downloaded again
            continue
        try:
            if not robots_fn(ref.url):
                raise FetchError("blocked by robots.txt")
            if downloads:
                sleep(delay)
            downloads += 1
            doc = fetch_fn(ref.url, expect="pdf")
            text, pages = adapter.pdf_to_text(doc.body)
            rec.update(document_text=text, document_sha256=doc.sha256, document_pages=pages,
                       document_fetched_at=doc.fetched_at)
            if text is None:
                rec["retrieval_error"] = "PDF has no extractable text"
        except (FetchError, adapter.ExtractError) as e:
            rec["retrieval_error"] = str(e)  # previous text, if any, is kept above
        records[ref.url] = rec

    kept = []
    for url, prior in old.items():
        if url in records:
            continue
        prior = dict(prior)
        if url not in listed:
            prior["listed_now"] = False   # no longer on the page; kept, not deleted
        kept.append(prior)

    postings = list(records.values()) + kept
    write_json_atomic(out_file, {
        "source_id": source["id"], "company": source["company"], "listing_url": listing_url,
        "retrieved_at": now, "listing_sha256": listing.sha256, "postings": postings,
    })
    errors = sum(1 for p in records.values() if p["retrieval_error"])
    return RunResult("ok", f"{len(records)} postings processed, {errors} with retrieval problems, "
                           f"{sum(1 for p in postings if not p['listed_now'])} no longer listed.", postings)
