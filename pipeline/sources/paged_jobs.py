"""Careers sites that show their jobs on ordinary list pages (?page=1, 2, 3...) and describe each job on its own page with standard
job data (schema.org "JobPosting"), of employers that hire in several countries: GM (search-careers.gm.com), checked 2026-12-22.

    {"id": "gm", "adapter": "paged_jobs", "url": "https://search-careers.gm.com/en/jobs/",
     "list_url": "https://search-careers.gm.com/en/jobs/?page={page}&country=Canada", "row_selector": ".card-job",
     "place_selector": ".job-meta li:nth-of-type(2)", "job_id_pattern": "/jobs/([^/]+)/"}

 * "row_selector" (CSS): one job in the list; its first link is the job's page. "place_selector" (CSS, inside the row): its place.
 * A job whose place in the list is clearly abroad (abroad.py) is not opened. The others are ("Arlington, Texas plus 2
   locations", "Remote"): the country on the job's own page decides, and only its Canadian places are shown. Jobs found abroad
   are remembered (elsewhere.json) and not opened again. GM's list ignores its own country filter in this form.
 * "first_list_page": 0 for a site that counts its list pages from 0 (Ferrero). Default 1.
 * "max_list_pages" (default 60): more pages than this and the list counts as not read to its end: nothing is closed then.
robots.txt is honoured. No HTTP happens in the parse functions."""
import json
import re
import time
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from ..abroad import abroad, names_canada
from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..urls import canonical, same_site
from . import listed_jobs, schema_jobs
from .schema_jobs import ParseError


def _clean(el) -> str:
    return " ".join(el.get_text(" ").split()) if el is not None else ""


def parse_list(html: str, source) -> list:
    rows = []
    for box in BeautifulSoup(html, "html.parser").select(source["row_selector"]):
        a = next((a for a in box.select("a[href]") if _clean(a)), None)
        url = canonical(urljoin(source["url"], a["href"])) if a is not None else ""
        if not url or not same_site(url, source["url"]):
            continue
        m = re.search(source.get("job_id_pattern", r"/([^/?]+)/?$"), url)
        rows.append({"url": url, "job_id": m.group(1) if m else None, "title": _clean(a),
                     "location": _clean(box.select_one(source["place_selector"])) or None})
    return rows


def parse_job(html: str, source) -> dict:
    """The job page's fields, with only its Canadian places. Raises Elsewhere for a job without one."""
    found = schema_jobs.find_postings(html)
    if not found:
        raise ParseError("the job page carries no job data: the site may have changed")
    here, others = [], []
    places = found[0].get("jobLocation")
    for p in places if isinstance(places, list) else [places]:
        for a in p.get("address") if isinstance(p, dict) and isinstance(p.get("address"), list) else [(p or {}).get("address")]:
            country = a.get("addressCountry") if isinstance(a, dict) else None
            country = " ".join(str(country.get("name") if isinstance(country, dict) else country or "").split())
            if not country and isinstance(a, dict):         # Dropbox: only addressLocality "Remote - Canada: Select locations"
                town = next((a[k] for k in ("addressLocality", "name") if isinstance(a.get(k), str)), "")
                away = re.match(r"Remote - ([A-Z][A-Za-z ]+):", town)          # "Remote - US: All locations"
                country = "Canada" if re.search(r"\bCanada\b", town) and names_canada(town) else away[1] if away else ""
            if country.lower() in ("canada", "ca", "can"):
                here.append({"@type": "Place", "address": a})
            elif country:
                others.append(country)
    if not here:
        if not others:
            raise ParseError("the job page does not say in which country the job is")
        raise listed_jobs.Elsewhere(list(dict.fromkeys(others)))
    job = dict(found[0], jobLocation=here)
    page = f'<script type="application/ld+json">{json.dumps(job).replace("</", "<\\/")}</script>'
    out = schema_jobs.parse_job_page(page, None, source.get("automatic_deadline_days"))
    out.pop("source_job_id", None)
    return out


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, limit=None,
                 delay=1.0):
    from ..run import RunResult      # imported here to avoid a circular import
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, float(source.get("crawl_delay", 1))))
    rows, complete, sha = {}, False, None
    first = int(source.get("first_list_page", 1))
    for page in range(first, first + int(source.get("max_list_pages", 60))):
        try:
            got = get(source["list_url"].replace("{page}", str(page)), expect="html")
        except FetchError as e:
            if page > first:
                break                        # a later page failed: keep what was read, mark nothing closed
            kind = "blocked_by_robots" if "robots.txt" in str(e) else "fetch_failed"
            return RunResult(kind, f"{e}. Saved postings were kept unchanged.")
        sha = sha or got.sha256
        new = [r for r in parse_list(got.body.decode("utf-8", errors="replace"), source) if r["url"] not in rows]
        if page == first and not new:
            return RunResult("parse_failed", "No jobs were found on the list page: the site may have changed. Saved postings were "
                                             "kept unchanged.")
        rows.update({r["url"]: r for r in new})
        if not new:
            complete = True
            break
    kept = [r for r in rows.values() if not abroad(r["location"])]
    if not kept:
        return RunResult("no_postings_found", f"None of the {len(rows)} jobs listed can be in Canada. Not treating that as 'all "
                                              "closed'. Saved postings were kept unchanged.")

    def read(row):
        return parse_job(get(row["url"], expect="html").body.decode("utf-8", errors="replace"), source)

    return listed_jobs.save_in_countries(source, out_root, kept, read=read, wanted=["Canada"], listing_sha=sha, limit=limit,
                                         complete=complete, parse_errors=(ParseError,))
