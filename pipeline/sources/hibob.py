"""HiBob careers sites (<company>.careers.hibob.com/jobs): Xanadu, Helcim, Communauto and others. Written from Xanadu's real data of
2026-12-25 (a shortened copy is in tests/test_hibob.py).

The site is built inside the browser from one address, <site>/api/job-ad, which holds every open job with its full text
("description", "requirements", "responsibilities", "benefits"), its place and country, and the day it was published. So no job
page is opened. sources.json gives "url", the page where people look. Jobs whose country is given and is not Canada are left out.
No HTTP happens in the parse function."""
import json
import time
from urllib.parse import urlsplit

from ..extract import extract_fields
from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from . import listed_jobs
from .listed_jobs import ParseError

TEXT = (("description", None), ("responsibilities", "Responsibilities"), ("requirements", "Requirements"), ("benefits", "Benefits"))


def _pay(ad):
    amounts = [v for k in ("Min", "Max") if (v := ad.get(f"payTransparency{k}Salary"))]
    try:
        said = " - ".join(dict.fromkeys(f"${float(v):,.0f}" if float(v) >= 1000 else f"${float(v):,.2f}" for v in amounts))
    except (TypeError, ValueError):
        return None
    period = (ad.get("payTransparencySalaryPayPeriod") or "").strip().lower()
    return " ".join(filter(None, (said, ad.get("payTransparencySalaryCurrency"), period))) if said else None


def parse_ads(body: bytes, site: str) -> tuple:
    """The jobs that may be in Canada, and how many the list holds in all."""
    try:
        ads = json.loads(body)["jobAdDetails"]
        ads[:0]
    except (ValueError, KeyError, TypeError) as e:
        raise ParseError("the list of jobs could not be read: the site may have changed") from e
    rows = []
    for a in ads:
        title = " ".join((a.get("title") or "").split())
        if not title or not a.get("id") or a.get("country") not in (None, "", "Canada"):
            continue
        parts = [(head, html_to_text(a.get(key) or "").strip()) for key, head in TEXT]
        text = "\n\n".join(f"{head}\n{t}" if head else t for head, t in parts if t)
        found, _ = extract_fields(text)
        place = ", ".join(dict.fromkeys(filter(None, (a.get("city") or a.get("site"), a.get("region"), a.get("country")))))
        rows.append({"url": f"{site}/jobs/{a['id']}", "job_id": a["id"], "title": title, "text": text or None, "location": place or None,
                     "department": a.get("department"), "employment_status": a.get("employmentType") or found.get("employment_status"),
                     "salary_text": _pay(a) or found.get("salary_text"), "posted_date": (a.get("publishedAt") or "")[:10] or None,
                     "closing_date": found.get("closing_date"), "closing_text": found.get("closing_date_text")})
    return rows, len(ads)


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, limit=None, delay=1.0):
    from ..run import RunResult      # imported here to avoid a circular import
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, float(source.get("crawl_delay", 1))))
    u = urlsplit(source["url"])
    site = f"{u.scheme}://{u.netloc}"
    try:
        got = get(f"{site}/api/job-ad", expect=None)
        rows, total = parse_ads(got.body, site)
    except (FetchError, ParseError) as e:
        kind = "parse_failed" if isinstance(e, ParseError) else "blocked_by_robots" if "robots.txt" in str(e) else "fetch_failed"
        return RunResult(kind, f"{e}. Saved postings were kept unchanged.")
    if not rows:
        return RunResult("no_postings_found", f"None of the {total} jobs on its list is in Canada. Not treating that as 'all closed'. "
                                              "Saved postings were kept unchanged.")
    return listed_jobs.save(source, out_root, rows, listing_sha=got.sha256, limit=limit)
