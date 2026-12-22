"""H&M's own careers site (career.hm.com), checked 2026-12-22. It hires in some seventy countries; Canada had 26 jobs.

 * the job list: the search the page itself runs, POST <site>/wp-json/hm/v1/sr/jobs/search with page=<n> and
   locations[]=cou:ca (the site's own Location box, set to Canada), nine jobs an answer:
   {"total": 26, "page": 1, "jobs": [{"ref_number", "title", "city", "region", "country_code", "job_description_text", ...}]};
 * every job comes with its full text and its page's address ("permalink"), so no job page has to be opened.
Jobs of another country are left out even if the site stops applying its filter. The site has no robots.txt (HTTP 404).
No HTTP happens in the parse functions."""
import json
import re
import time
from urllib.parse import urlencode

from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from ..urls import canonical, same_site
from . import listed_jobs
from .listed_jobs import ParseError
from .sobeys_jobs import _s, post_form

MAX_PAGES = 60
TEXTS = ("company_description", "job_description", "qualifications", "additional_information")


def list_form(page: int) -> str:
    return urlencode({"page": page, "locations[]": "cou:ca", "fulltext": "", "order_by": ""})


def parse_list(body: bytes, site: str) -> tuple:
    """([row, ...], how many jobs the answer held, how many the site states)"""
    try:
        data = json.loads(body)
        jobs, total = data["jobs"], int(data["total"])
        rows = []
        for j in jobs:
            if _s(j.get("country_code")).lower() != "ca":
                continue
            url, title = _s(j.get("permalink")), _s(j.get("title"))
            if not title or not same_site(url, site):
                raise ParseError("a job without a title or address: the site may have changed")
            parts = []
            for k in TEXTS:
                text = html_to_text(j.get(f"{k}_text") or "").strip()
                if text:
                    parts += [_s(j.get(f"{k}_title")), text]
            place = [_s(j.get("city")), _s(j.get("region_code")) or _s(j.get("region"))]
            day = re.match(r"\d{4}-\d\d-\d\d", _s(j.get("created_on")))
            rows.append({"url": canonical(url), "job_id": _s(j.get("ref_number")) or _s(j.get("sr_id")), "title": title,
                         "location": ", ".join(p for p in place if p) or None, "category": _s(j.get("job_family_label")) or None,
                         "employment_status": _s(j.get("type_of_employment_label")) or None,
                         "posted_date": day.group(0) if day else None, "application_url": _s(j.get("apply_on_web_url")) or None,
                         "text": "\n".join(p for p in parts if p) or None})
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        raise ParseError(f"the job list is not in the shape it had ({e}): the site may have changed") from e
    return rows, len(jobs), total


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, post_fn=post_form, sleep=time.sleep,
                 limit=None, delay=1.0):
    from ..run import RunResult      # imported here to avoid a circular import
    ask, rows, held, complete, sha = source["search_url"], {}, 0, True, None
    try:
        if not robots_fn(ask):
            return RunResult("blocked_by_robots", f"robots.txt does not allow fetching {ask}")
        for page in range(1, MAX_PAGES + 1):
            try:
                got = post_fn(ask, list_form(page))
                found, size, total = parse_list(got.body, source["url"])
                if page == 1 and size and not found:
                    raise ParseError("the first answer holds no job in Canada: the site did not apply its Location filter")
            except (FetchError, ParseError):
                if page == 1:
                    raise
                complete = False             # the pages read so far still count; nothing is closed this time
                break
            sha, held = sha or got.sha256, held + size
            rows.update({r["url"]: r for r in found})
            if not size or held >= total:
                break
            sleep(max(delay, float(source.get("crawl_delay", 2))))
    except (FetchError, ParseError) as e:
        kind = "fetch_failed" if isinstance(e, FetchError) else "parse_failed"
        return RunResult(kind, f"{e}. Saved postings were kept unchanged.")
    if not rows:
        return RunResult("no_postings_found", "The job list shows no jobs in Canada. Not treating that as 'all closed'. "
                                              "Saved postings were kept unchanged.")
    return listed_jobs.save(source, out_root, list(rows.values()), listing_sha=sha, complete=complete and held >= total * 0.95,
                            limit=limit)
