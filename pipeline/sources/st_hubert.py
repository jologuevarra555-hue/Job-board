"""St-Hubert's own careers sites: https://carrieres.st-hubert.com/fr/ and https://careers.st-hubert.com/en/. Checked against
the real pages on 2026-12-23. Each start page carries every open job with its full text as page data (Astro):
<astro-island component-url="/_astro/Home..." props="{&quot;jobs&quot;:[1,[[0,{...}],...]]}">, where a value is written
[0, value] and a list [1, [values]]. A job written in both languages is shown once, in English (same number).

"url" is the French page (339 jobs), "english_url" the English one (4 jobs, New Brunswick and Ontario). When one of the two
cannot be read, nothing is marked closed. No HTTP happens in the parse functions."""
import json
import time
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from . import listed_jobs
from .listed_jobs import ParseError


def plain(v):
    """Astro's page data as ordinary values: [0, x] is x, [1, [..]] a list."""
    if isinstance(v, list) and len(v) == 2 and v[0] == 1:
        return [plain(x) for x in v[1]]
    if isinstance(v, list) and v:
        return plain(v[1]) if len(v) > 1 else None
    return {k: plain(x) for k, x in v.items()} if isinstance(v, dict) else v


def _s(v):
    v = " ".join(str(v).split()) if v not in (None, "") else ""
    return v if v and v.lower() != "n/a" else None


def _date(v):
    """"Mon, 30 Mar 2026 17:00:11 UTC" -> "2026-03-30"."""
    try:
        return parsedate_to_datetime(v or "").date().isoformat()
    except (ValueError, TypeError):
        return None


def parse_list(html: str, base: str) -> list:
    """One row per job, with its text. Raises ParseError when the page no longer carries its jobs."""
    for island in BeautifulSoup(html, "html.parser").select("astro-island[props]"):
        if '"jobs"' not in island["props"]:
            continue
        try:
            jobs = plain(json.loads(island["props"]).get("jobs"))
        except (ValueError, AttributeError, TypeError, IndexError) as e:
            raise ParseError(f"St-Hubert's page data is not as expected ({e}): the site may have changed") from e
        if isinstance(jobs, list):
            break
    else:
        raise ParseError("St-Hubert's page carries no job data: the site may have changed")
    rows = []
    for j in jobs:
        c = j.get("context") if isinstance(j, dict) else None
        if not isinstance(c, dict) or not _s(c.get("title")) or not _s(j.get("path")):
            continue
        address = _s(c.get("fullAddress"))
        facts = [("Restaurant", c.get("storeName")), ("Address", address), ("Hours", c.get("horaire")), ("Shift", c.get("quartDeTravail"))]
        text = html_to_text(str(c.get("description") or ""))
        rows.append({"url": urljoin(base, j["path"]), "job_id": _s(c.get("businessProcessId")) or _s(c.get("reqNumber")), "title": _s(c["title"]),
                     "location": ", ".join(filter(None, (_s(c.get("city")), _s(c.get("province"))))) or None,
                     "work_address": address, "category": _s(c.get("category")), "employment_status": _s(c.get("horaire")),
                     "posted_date": _date(_s(c.get("postingDate"))),
                     "text": "\n".join([f"{k}: {_s(v)}" for k, v in facts if _s(v)] + [text]) if text else None})
    return rows


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, limit=None, delay=1.0, **kw):
    from ..run import RunResult      # imported here to avoid a circular import
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, delay)
    rows, sha, complete = [], None, True
    for url in filter(None, (source.get("english_url"), source["url"])):
        try:
            got = get(url)
            found = parse_list(got.body.decode("utf-8", errors="replace"), got.final_url or url)
        except (FetchError, ParseError) as e:
            if url == source["url"]:
                return RunResult("fetch_failed" if isinstance(e, FetchError) else "parse_failed", f"{e}. Saved postings were kept unchanged.")
            complete = False
            continue
        sha = got.sha256
        known = {r["job_id"] for r in rows}
        rows += {r["url"]: r for r in found if r["job_id"] not in known}.values()        # a few jobs stand in the page twice
    if not rows:
        return RunResult("no_postings_found", "The job list loaded but held no jobs. Not treating that as 'all closed'. "
                                              "Saved postings were kept unchanged.")
    return listed_jobs.save(source, out_root, rows, listing_sha=sha, limit=limit, complete=complete)
