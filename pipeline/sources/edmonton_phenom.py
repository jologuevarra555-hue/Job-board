"""City of Edmonton (https://recruitment.edmonton.ca), a site run on the Phenom careers platform.

How it works (checked against real pages saved by your probe on 2026-10-14, see tests/fixtures/edmonton_*):
 * /sitemap.xml lists every job page with a last-changed time.
 * Each job page contains, inside a script, a data block starting "phApp.ddo = {...}". Its
   jobDetail.data.job object holds the title, ids, dates, location, the full description and more.
 * So no JavaScript is needed, and no search or apply pages are ever requested.
 * The text "This position is no longer available" appears in the page template of OPEN jobs too, so it is
   NOT used as a signal. A job is closed only when its own closing date has passed, or it leaves the sitemap.

Only the first page-per-job is downloaded when a job is new or its sitemap time changed.
No HTTP happens in the parsing functions, only in fetch_source."""
import hashlib
import json
import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from ..htmltext import html_to_text
from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots, utcnow
from ..storage import read_json, write_bytes_atomic, write_json_atomic
from ..urls import canonical, same_site

JOB_PATH = re.compile(r"^/job/(\d+)(?:/|$)")
MAX_JOBS = 300            # a sanity limit: more than this in the sitemap means something changed, so stop
MAX_CHARS = 60_000
SKIP_WORDS = ("/apply", "jobcart", "chatbot")   # robots.txt excludes these; never requested


class ParseError(Exception):
    pass


class ExtractError(Exception):
    pass


# ------------------------------------------------------------------ sitemap
def parse_sitemap(xml_text: str) -> list:
    """[(canonical job url, job id, lastmod or None)] for job pages only."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as e:
        raise ParseError(f"sitemap is not valid XML: {e}") from e
    out, seen = [], set()
    for el in root:
        loc = lastmod = None
        for c in el:
            name = c.tag.split("}")[-1]
            if name == "loc":
                loc = (c.text or "").strip()
            elif name == "lastmod":
                lastmod = (c.text or "").strip() or None
        if not loc:
            continue
        m = JOB_PATH.match(urlsplit(loc).path)
        url = canonical(loc)
        if m and url not in seen:
            seen.add(url)
            out.append((url, m.group(1), lastmod))
    return out


# ------------------------------------------------------------------ job page
def _json_after(html: str, marker: str):
    """Parses the JSON object right after `marker`, matching braces and ignoring braces inside strings."""
    i = html.find(marker)
    if i < 0:
        return None
    start = html.find("{", i)
    if start < 0 or start - i > 40:
        return None
    depth, in_str, esc = 0, False, False
    for j in range(start, min(len(html), start + 3_000_000)):
        c = html[j]
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
        elif c == '"':
            in_str = True
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                try:
                    return json.loads(html[start:j + 1])
                except ValueError:
                    return None
    return None


def parse_expiry(s):
    """'Oct 20, 2026 11:59:00 PM (MDT)' -> '2026-10-20'. Anything else -> None (the raw text is kept elsewhere)."""
    if not isinstance(s, str):
        return None
    m = re.match(r"\s*([A-Z][a-z]{2,8})\.?\s+(\d{1,2}),\s*(\d{4})", s)
    if not m:
        return None
    try:
        return datetime.strptime(f"{m.group(1)[:3]} {m.group(2)} {m.group(3)}", "%b %d %Y").date().isoformat()
    except ValueError:
        return None


def _date(s):
    m = re.match(r"(\d{4}-\d{2}-\d{2})", s or "")
    return m.group(1) if m else None


SALARY_LINE = re.compile(r"^(?:Salary(?:\s+Range)?|Pay(?:\s+Range)?)\s*:\s*(.+)$", re.I)


def salary_from_text(text: str):
    """Lines like 'Salary Range: $25.174 - $31.256 (Hourly); $52,563.310 - $65,262.530 (Annually)'.
    A posting with several ranges (summer and winter hours) keeps all of them, up to 3. Nothing is calculated."""
    found = []
    for line in text.splitlines():
        m = SALARY_LINE.match(line.strip())
        if m and "$" in m.group(1) and m.group(1).strip() not in found:
            found.append(m.group(1).strip())
    return "; ".join(found[:3]) or None


def parse_job_page(html: str) -> dict:
    """Returns the job's fields. Raises ParseError if the page does not contain the expected data,
    which is reported as a retrieval problem and never treated as 'the job closed'."""
    ddo = _json_after(html, "phApp.ddo")
    job = (((ddo or {}).get("jobDetail") or {}).get("data") or {}).get("job") if isinstance(ddo, dict) else None
    if not isinstance(job, dict) or not job.get("jobId") or not str(job.get("title") or "").strip():
        raise ParseError("job data not found in the page: the site layout may have changed")
    text = html_to_text(job.get("description") or "")
    qual = html_to_text(job.get("qualification") or "")
    if qual and "qualifications" not in text.lower():
        text = text + "\n" + qual
    text = text[:MAX_CHARS] or None
    openings = str(job.get("noOfOpenings") or "").strip()
    m = re.match(r"^\d+\s*-\s*(.+)$", openings)
    status = (m.group(1).strip() if m else None) or (str(job.get("type") or "").strip() or None)
    location = (str(job.get("location") or "").strip() or str(job.get("cityState") or "").strip() or None)
    expiry_text = (str(job.get("expiryDate") or "").strip() or None)
    return {
        "source_job_id": str(job["jobId"]),
        "title": " ".join(str(job["title"]).split()),
        "category": (str(job.get("category") or "").strip() or None),
        "employment_status": status,
        "department": (str(job.get("department") or "").strip() or None),
        "classification": (str(job.get("classificationTitle") or "").strip() or None),
        "location": location,
        "salary_text": salary_from_text(text or ""),
        "posted_date": _date(job.get("postedDate")),
        "closing_date": parse_expiry(expiry_text),
        "closing_date_text": expiry_text,
        "application_url": (str(job.get("applyUrl") or "").strip() or None),
        "text": text,
    }


# ------------------------------------------------------------------ the fetch step
def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots,
                 sleep=time.sleep, limit=None, delay=1.0):
    from ..run import RunResult      # imported here to avoid a circular import
    out_dir = Path(out_root) / "raw" / source["id"]
    out_file = out_dir / "postings.json"
    existing = read_json(out_file, default=None) or {}
    old = {p["canonical_url"]: p for p in existing.get("postings", [])}
    gone_old = existing.get("gone") or {}     # jobs the site itself says were removed (HTTP 410) that we never read
    gone = {}
    sitemap_url = source["sitemap_url"]
    kept_msg = f"Kept {len(old)} existing postings unchanged."

    try:
        if not robots_fn(sitemap_url):
            return RunResult("blocked_by_robots", f"robots.txt does not allow fetching {sitemap_url}")
        sm = fetch_fn(sitemap_url)
    except FetchError as e:
        return RunResult("fetch_failed", f"{e}. {kept_msg}")
    write_bytes_atomic(out_dir / "sitemap.latest.xml", sm.body)
    try:
        entries = parse_sitemap(sm.body.decode("utf-8", errors="replace"))
    except ParseError as e:
        return RunResult("parse_failed", f"{e}. {kept_msg}")
    entries = [e for e in entries if same_site(e[0], sitemap_url)
               and not any(w in urlsplit(e[0]).path.lower() for w in SKIP_WORDS)]
    if not entries:
        return RunResult("no_postings_found", "The sitemap loaded but lists no job pages. Not treating that as "
                                              f"'all closed'. {kept_msg}")
    if len(entries) > MAX_JOBS:
        return RunResult("parse_failed", f"The sitemap lists {len(entries)} jobs, more than the safety limit of "
                                         f"{MAX_JOBS}. Nothing was changed. {kept_msg}")

    now = utcnow()
    listed = {e[0] for e in entries}
    page_dir = out_dir / "failed"
    todo = entries[:limit] if limit else entries
    records, fetched_n = {}, 0
    for url, job_id, lastmod in todo:
        prior = old.get(url, {})
        if not prior.get("structured") and url in gone_old and gone_old[url].get("sitemap_lastmod") == lastmod:
            gone[url] = gone_old[url]         # already known to be removed and unchanged: no need to ask again
            continue
        rec = {
            "canonical_url": url, "source_job_id": job_id, "title": prior.get("title") or f"Job {job_id}",
            "section": prior.get("section"), "company": source["company"], "posting_url": url,
            "listing_url": source["url"], "application_url": prior.get("application_url"),
            "first_seen": prior.get("first_seen", now), "last_seen": now, "listed_now": True,
            "document_text": prior.get("document_text"), "document_sha256": prior.get("document_sha256"),
            "document_pages": None, "document_fetched_at": prior.get("document_fetched_at"),
            "retrieval_error": None, "sitemap_lastmod": prior.get("sitemap_lastmod"),
            "structured": prior.get("structured"), "removed_by_site": prior.get("removed_by_site"),
        }
        rec["listed_now"] = rec["removed_by_site"] is None
        unchanged = (prior.get("structured") and prior.get("sitemap_lastmod") == lastmod
                     and not prior.get("retrieval_error"))
        page = None
        if not unchanged:
            try:
                if not robots_fn(url):
                    raise FetchError("blocked by robots.txt")
                if fetched_n:
                    sleep(delay)
                fetched_n += 1
                page = fetch_fn(url, expect="html")
                job = parse_job_page(page.body.decode("utf-8", errors="replace"))
                if job["source_job_id"] != job_id:
                    raise ParseError(f"page is for job {job['source_job_id']}, not {job_id}")
                text = job.pop("text")
                rec.update(title=job["title"], section=job["category"], application_url=job["application_url"],
                           document_text=text, document_pages=None, document_fetched_at=page.fetched_at,
                           document_sha256=hashlib.sha256(text.encode("utf-8")).hexdigest() if text else None,
                           sitemap_lastmod=lastmod, structured=job, removed_by_site=None, listed_now=True)
            except FetchError as e:
                if e.status == 410:
                    # "Gone": the site states this page was removed on purpose. That is different from a
                    # timeout or a server error (which prove nothing), so it is the one error treated as closed.
                    if prior.get("structured"):
                        rec.update(removed_by_site={"status": 410, "checked_at": now}, listed_now=False,
                                   sitemap_lastmod=lastmod)    # keeps everything we read earlier
                    else:
                        gone[url] = {"status": 410, "checked_at": now, "sitemap_lastmod": lastmod}
                        continue                           # never read: nothing worth a record
                else:
                    rec["retrieval_error"] = str(e)       # the previous data, if any, is kept above
            except ParseError as e:
                rec["retrieval_error"] = str(e)
                if page is not None:
                    write_bytes_atomic(page_dir / f"{job_id}.html", page.body)   # evidence to inspect
        records[url] = rec

    kept = []
    for url, prior in old.items():
        if url in records:
            continue
        if url in gone and not prior.get("structured"):
            continue                          # an unreadable placeholder for a job the site says is gone
        prior = dict(prior)
        if url not in listed:
            prior["listed_now"] = False       # left the sitemap: kept, not deleted
        kept.append(prior)

    postings = list(records.values()) + kept
    write_json_atomic(out_file, {
        "source_id": source["id"], "company": source["company"], "listing_url": source["url"],
        "retrieved_at": now, "listing_sha256": sm.sha256, "postings": postings, "gone": gone,
    })
    errors = sum(1 for p in records.values() if p["retrieval_error"])
    return RunResult("ok", f"{len(records)} postings processed ({fetched_n} pages downloaded), {errors} with "
                           f"retrieval problems, {sum(1 for p in postings if not p['listed_now'])} no longer listed, "
                           f"{len(gone)} removed by the site before they could be read (HTTP 410).",
                     postings)
