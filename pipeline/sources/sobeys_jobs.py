"""Sobeys (Sobeys, Safeway, FreshCo, IGA, Farm Boy, Lawtons, ...): https://jobs.sobeyscareers.com. Checked against the real
page of 2026-12-22.

The site's own search asks for its jobs as a form sent to /wp-admin/admin-ajax.php, the one address of /wp-admin/ that its
robots.txt allows by name (with a pause of 10 seconds between requests, which is kept): action=Sobeys_Search_Filter, with the
"nonce" every visitor's page carries, 100 jobs at a time. Each job comes with its whole text, so no job page is read.
A job open in several towns stands in the list once for each, under the same number: it is shown once, with all its towns.
Visitors open a job at https://jobs.sobeyscareers.com/?jobid=<number>. No HTTP happens in the parse functions."""
import hashlib
import html
import json
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request

from ..fetch import UA, FetchError, Fetched, fetch as default_fetch, robots_allows as default_robots, utcnow
from ..htmltext import html_to_text
from ..public_web import urlopen
from ..urls import canonical
from . import listed_jobs
from .listed_jobs import ParseError

SITE = "https://jobs.sobeyscareers.com"
AJAX = f"{SITE}/wp-admin/admin-ajax.php"
MAX_BYTES = 15_000_000
PER_PAGE = 100
MAX_PAGES = 60
PAUSE = 10                # seconds between requests: the site's robots.txt asks for it


def post_form(url: str, form: str, *, timeout=60, opener=urlopen) -> Fetched:
    kind = "application/json" if form.startswith("{") else "application/x-www-form-urlencoded; charset=UTF-8"
    req = Request(url, data=form.encode(), method="POST", headers={"User-Agent": UA, "Content-Type": kind, "Accept": "application/json"})
    try:
        with opener(req, timeout=timeout) as r:
            data = r.read(MAX_BYTES + 1)
            if len(data) > MAX_BYTES:
                raise FetchError(f"{url}: the answer is too large")
            return Fetched(url, r.geturl(), r.status, r.headers.get_content_type(), data, hashlib.sha256(data).hexdigest(), utcnow())
    except HTTPError as e:
        raise FetchError(f"{url}: HTTP {e.code}", status=e.code) from e
    except (URLError, TimeoutError, ConnectionError) as e:
        raise FetchError(f"{url}: {e}") from e


def _s(v):
    return " ".join(html.unescape(str(v)).split()) if v not in (None, "") else ""


def nonce_of(page_html: str) -> str:
    m = re.search(r'"nonce":"(\w+)"', page_html)
    if not m:
        raise ParseError("the page no longer carries what its own search sends: the site may have changed")
    return m.group(1)


def list_form(nonce: str, page: int) -> str:
    return urlencode({"action": "Sobeys_Search_Filter", "nonce": nonce, "current": page, "keyword": "", "category": "",
                      "location": "", "language": "en", "page_slug": "homepage", "postperpage": PER_PAGE})


def parse_list(body: bytes) -> tuple:
    """([row, ...], pages, jobs stated) of one answer of the site's search."""
    try:
        data = json.loads(body)["data"]
        jobs, pages, total = data["result"], int(data["pages"]), int(data["total"])
    except (ValueError, KeyError, TypeError) as e:
        raise ParseError("the job list is not in the shape it had: the site may have changed") from e
    rows = []
    for j in jobs.values() if isinstance(jobs, dict) else jobs:
        number, title = _s(j.get("ID")), _s(j.get("Title"))
        if not number or not title or _s(j.get("Country")).upper() not in ("CA", "CAN", "CANADA", ""):
            continue
        text = "\n".join(filter(None, (html_to_text(j.get(k) or "").strip() for k in ("Header", "Description", "Footer"))))
        rows.append({"url": canonical(f"{SITE}/?jobid={number}"), "job_id": _s(j.get("ReqID")) or number, "title": title,
                     "location": ", ".join(filter(None, (_s(j.get("City")), _s(j.get("State"))))) or None,
                     "department": _s(j.get("Banner")) or None, "category": _s(j.get("Category")) or None,
                     "posted_date": m.group(0) if (m := re.match(r"\d{4}-\d\d-\d\d", _s(j.get("PostDate")))) else None,
                     "application_url": j.get("ApplyUrl") or None, "text": text or None})
    return rows, pages, total


def one_per_job(rows) -> list:
    out = {}
    for r in rows:
        first = out.setdefault(r["url"], dict(r, places=[]))
        if r["location"] and r["location"] not in first["places"]:
            first["places"].append(r["location"])
    return [{**{k: v for k, v in r.items() if k != "places"}, "location": "; ".join(r["places"]) or None} for r in out.values()]


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, post_fn=post_form, sleep=time.sleep,
                 limit=None, **kw):
    from ..run import RunResult      # imported here to avoid a circular import
    rows, total, complete, sha = [], 0, True, None
    try:
        for address in (f"{SITE}/", AJAX):
            if not robots_fn(address):
                raise FetchError(f"robots.txt does not allow fetching {address}")
        nonce = nonce_of(fetch_fn(f"{SITE}/", expect="html").body.decode("utf-8", errors="replace"))
        page = pages = 1
        while page <= min(pages, MAX_PAGES) and not (limit and len(rows) >= limit):
            sleep(PAUSE)
            try:
                got = post_fn(AJAX, list_form(nonce, page))
                found, pages, total = parse_list(got.body)
            except (FetchError, ParseError):
                if page == 1:
                    raise
                complete = False         # the pages read so far still count; nothing is closed this time
                break
            sha = sha or got.sha256
            rows += found
            page += 1
    except (FetchError, ParseError) as e:
        kind = "fetch_failed" if isinstance(e, FetchError) else "parse_failed"
        return RunResult(kind, f"{e}. Saved postings were kept unchanged.")
    if not rows:
        return RunResult("no_postings_found", "The job list loaded but held no jobs. Not treating that as 'all closed'. "
                                              "Saved postings were kept unchanged.")
    return listed_jobs.save(source, out_root, one_per_job(rows), listing_sha=sha, limit=limit,
                            complete=complete and len(rows) >= total * 0.95)
