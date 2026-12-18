"""Optional public WD3 metadata. Reject uncertain rows and never override a normalized job."""
import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import unquote, urlsplit

from pipeline.trust import check_job, check_source
from pipeline.validate import validate_job

SCHEMA = "wd3-browser-v1"
_ID = re.compile(r"_(JR-?\d+|R[_-]?\d+|\d{4}-\d{4,5}|\d{4,10})(?:-\d+)?$", re.I)
_NONJOB = re.compile(
    r"\b(job fair|career fair|career event|hiring event|information session|recruitment event|"
    r"meet & greet|committee|talent pool|expression of interest|evergreen|talent community|talent network|"
    r"job alerts?|title pending|apply now|open in new window|no longer available|posting closed)\b", re.I)
_BAD = re.compile(r"[\x00-\x1f\x7f<>@\\\u202a-\u202e\u2066-\u2069]|://|www\.|(?:token|password|secret|session|javascript|mailto|data)\s*[:=]", re.I)
_CANADA = re.compile(
    r"\bCA-(?:AB|BC|SK|MB|ON|QC|NB|NS|PE|NL|YT|NT|NU)-|"
    r"(?:^|,\s*)(?:Canada|CAN|Alberta|British Columbia|Saskatchewan|Manitoba|Ontario|Qu[eé]bec|New Brunswick|"
    r"Nova Scotia|Prince Edward Island|Newfoundland and Labrador|Yukon|Northwest Territories|Nunavut|"
    r"AB|BC|SK|MB|ON|QC|NB|NS|PE|NL|YT|NT|NU)(?:$|[,; •])")


def _identity(url, src):
    """Only accept public job paths from this configured employer. Ignore a locale or terminal -1."""
    if not isinstance(url, str) or len(url) > 1800 or re.search(r"""[\s\\<>"'?#\x00-\x1f]""", url):
        return None
    try:
        u = urlsplit(url)
        path = unquote(u.path, errors="strict")
    except (ValueError, UnicodeError):
        return None
    if (u.scheme != "https" or u.netloc != src["host"] or path.count("/") != u.path.count("/")
            or re.search(r"""[%?#@=;:<>"'\\\x00-\x1f]""", path)):
        return None
    parts = path.rstrip("/").split("/")[1:]
    if parts and re.fullmatch("[a-zA-Z]{2}-[a-zA-Z]{2}", parts[0]):
        parts.pop(0)
    if (len(parts) not in (3, 4) or parts[0].lower() != src["site"].lower()
            or parts[1] != "job" or any(x in ("", ".", "..") for x in parts)):
        return None
    match = _ID.search(parts[-1])
    return match.group(1).upper() if match else None


def _enabled(src, sid):
    return (isinstance(src, dict) and src.get("id") == sid and src.get("enabled") is True
            and src.get("adapter") == "workday"
            and re.fullmatch(r"[a-z0-9-]+\.wd3\.myworkdayjobs\.com", src.get("host") or "")
            and re.fullmatch(r"[\w-]+", src.get("site") or "")
            and src.get("url") == f"https://{src['host']}/{src['site']}"
            and src.get("company") and not check_source(src))


def _fresh(value, now):
    if not isinstance(value, str) or len(value) > 40 or "T" not in value:
        return False
    seen = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return seen.tzinfo and timedelta(0) <= now - seen < timedelta(days=1)


def _normalized(r, src):
    url, closing = r["url"], r["details"]["ends"][0]
    return dict(job_key=url, source_id=r["source"], source_job_id=r["id"], title=r["title"],
                company=src["company"], location=r["location"], location_basis="structured",
                posting_url=url, source_url=src["url"], application_url=None, application_email=None,
                first_seen=r["observed"], last_seen=r["observed"], retrieved_at=r["details"]["at"],
                closing_date=closing, closing_date_text=closing, listed_now=True,
                description=None, text_hash=None, gaps=["employment_status", "salary_text", "application_email"],
                warnings=["no_document_text", "browser_observation"])


def _compact(r, srcs, today, now):
    sid, req, d = r["source"], r["id"], r["details"]
    src = srcs.get(sid)
    if (not _enabled(src, sid) or not isinstance(req, str) or not req or _identity(r["url"], src) != req
            or d["id"] != req or d["apply"] is not True
            or any(r.get(k) for k in ("event", "special", "changed", "flags", "flagged", "removed_by_site", "closed"))
            or r.get("listed_now", True) is not True or d.get("closed")
            or not _fresh(r["observed"], now) or not _fresh(d["at"], now)):
        return None
    ends = d["ends"]
    if (not isinstance(ends, list) or len(ends) != 1 or r.get("ends", ends) != ends
            or not re.fullmatch(r"\d{4}-\d\d-\d\d", ends[0]) or date.fromisoformat(ends[0]) <= today):
        return None
    title, location = r["title"].strip(), r["location"].strip()
    if (not title or not location or len(title) > 260 or len(location) > 300
            or _BAD.search(title + " " + location) or _NONJOB.search(title)
            or title[0] in "=+-" or location[0] in "=+-" or not _CANADA.search(location)
            or re.search(r"\b(?:US-|USA\b|United States\b)|^Ontario,\s*CA\b", location, re.I)
            or (d.get("location") and d["location"].strip() != location)):
        return None
    clean = dict(source=sid, id=req, url=r["url"], title=title, location=location, observed=r["observed"],
                 details=dict(id=req, apply=True, at=d["at"], ends=[ends[0]]))
    job = _normalized(clean, src)
    if validate_job(job) or check_job(job, src)[0] != "ok":
        return None
    return clean


def admitted(records, srcs, today, now=None):
    """Return a minimal, deterministic feed for the publisher. Conflicting versions stay out."""
    if not isinstance(records, list) or len(records) > 10000:
        return []
    now = now or datetime.now(timezone.utc)
    accepted, conflicts = {}, set()
    for item in records:
        try:
            r = _compact(item, srcs, today, now)
        except (TypeError, AttributeError, KeyError, ValueError, OverflowError):
            continue
        if r is None:
            continue
        key = r["source"], r["id"]
        previous = accepted.get(key)
        if previous:
            if (previous["details"]["ends"] != r["details"]["ends"] or previous["title"] != r["title"]
                    or previous["location"] != r["location"]):
                conflicts.add(key)
            if datetime.fromisoformat(previous["details"]["at"].replace("Z", "+00:00")) >= datetime.fromisoformat(
                    r["details"]["at"].replace("Z", "+00:00")):
                continue
        accepted[key] = r
    return [accepted[key] for key in sorted(accepted) if key not in conflicts]


def merge_browser_jobs(root, jobs, srcs, today, now=None):
    """Call before filtering closed jobs so a stale supplement can never revive them."""
    path = Path(root) / "pipeline" / "browser_jobs.json"
    try:
        if path.is_symlink() or path.stat().st_size > 4_000_000:
            return jobs
        feed = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError, RecursionError):
        return jobs
    if not isinstance(feed, dict) or feed.get("schema") != SCHEMA:
        return jobs
    extra = admitted(feed.get("records"), srcs, today, now)
    if not extra:
        return jobs
    relevant = {r["source"] for r in extra}
    known = set()
    for j in jobs:
        sid = j.get("source_id")
        if sid in relevant:
            known.add((sid, str(j.get("source_job_id") or "").upper()))
            for field in ("job_key", "posting_url"):
                url = str(j.get(field) or "").partition("?")[0].partition("#")[0]
                known.add((sid, _identity(url, srcs[sid])))
    return jobs + [_normalized(r, srcs[r["source"]]) for r in extra if (r["source"], r["id"]) not in known]
