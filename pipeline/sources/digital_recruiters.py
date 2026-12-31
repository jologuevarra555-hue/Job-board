"""Job sites made by DigitalRecruiters (Cegid), which stand on the employer's own address: Moment Factory (jobs.momentfactory.com),
Innovair Solutions, Soucy, Mecachrome. Written from Moment Factory's real pages of 2026-12-25 (shortened copies are in
tests/test_digital_recruiters.py).

 * the list: the page fills itself from public data, asked for in the same way here (POST; a GET is answered with 405):
   https://api.digitalrecruiters.com/public/v1/careers-site/job-ads?domainName=<the site>&limit=20&page=<n>&locale=<language>:
   {"count": 25, "items": [{"job_ad_id", "title", "contract", "location": "Montréal", "url": "4746771-buyer-h2v-4h8-montreal"}]}.
   A job with several places stands there once for each of them, each with a page of its own;
 * one job: <the site>/<language>/annonce/<that url>, whose schema.org JobPosting has the text, the dates and the full address.
   The list names a town and no country, so the job's page decides: jobs abroad (Moment Factory's in Paris, Mecachrome's in
   France) are left off and not read again (listed_jobs.save_in_countries). An address with a French postcode is not opened.
sources.json: "url" is the site's own list ("https://jobs.momentfactory.com/en/annonces"); "locale" the language its page asks for
("en_GB", "fr_CA"). No HTTP happens in the parse functions."""
import json
import re
import time
from urllib.parse import urlencode, urlsplit

from ..abroad import abroad
from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..locations import resolve
from . import listed_jobs, schema_jobs
from .listed_jobs import Elsewhere, ParseError
from .workday import post_json

API = "https://api.digitalrecruiters.com/public/v1/careers-site/job-ads"
PAGE = 20
MAX_PAGES = 100
SLUG = re.compile(r"\d+-[a-z0-9-]+")
FRENCH_POSTCODE = re.compile(r"-\d{5}-[a-z]")          # ".../4749139-responsable-uap-hf-37400-amboise"


def parse_listing(body: str, base: str) -> tuple:
    """One page of the list: its jobs, how many rows it holds, and how many jobs there are in all."""
    try:
        got = json.loads(body)
        items, count = got["items"], int(got["count"])
    except (ValueError, KeyError, TypeError) as e:
        raise ParseError("the answer holds no job list: the site may have changed") from e
    rows = []
    for x in items:
        slug, title = x.get("url") or "", " ".join((x.get("title") or "").split())
        if title and SLUG.fullmatch(slug) and not x.get("is_external") and not FRENCH_POSTCODE.search(slug):
            rows.append({"url": f"{base}/annonce/{slug}", "job_id": str(x.get("job_ad_id") or "") or None, "title": title,
                         "location": " ".join((x.get("location") or "").split()) or None, "employment_status": x.get("contract") or None})
    return rows, len(items), count


def parse_job(html: str) -> dict:
    """The job page's own data. Raises Elsewhere for a job outside Canada."""
    job = schema_jobs.parse_job_page(html)
    posting = next(p for p in schema_jobs.find_postings(html) if p.get("title"))
    places = posting.get("jobLocation") or []
    lands = {str((x.get("address") or {}).get("addressCountry") or "").strip().upper()
             for x in (places if isinstance(places, list) else [places]) if isinstance(x, dict) and isinstance(x.get("address"), dict)} - {""}
    if lands and not lands & {"CA", "CAN", "CANADA"} or not lands and abroad(job["location"]):
        raise Elsewhere(sorted(lands) or [job["location"]])
    if not job.get("text"):
        raise ParseError("the job page has no text")
    return job


def fetch_source(source, out_root, *, fetch_fn=default_fetch, post_fn=post_json, robots_fn=default_robots, sleep=time.sleep,
                 limit=None, delay=1.0):
    from ..run import RunResult      # imported here to avoid a circular import
    delay = max(delay, float(source.get("crawl_delay", 1)))
    get, ask = listed_jobs.polite(fetch_fn, robots_fn, sleep, delay), listed_jobs.polite(post_fn, robots_fn, sleep, delay)
    site, base = urlsplit(source["url"]).netloc, source["url"].rstrip("/").rsplit("/", 1)[0]
    rows, held, sha = {}, 0, None
    try:
        for n in range(1, MAX_PAGES + 1):
            asked = {"domainName": site, "limit": PAGE, "page": n, "locale": source.get("locale", "en_GB")}
            page = ask(f"{API}?{urlencode(asked)}", payload={})
            sha = sha or page.sha256
            got, size, count = parse_listing(page.body.decode("utf-8", errors="replace"), base)
            rows.update((r["url"], r) for r in got)
            held += size
            if held >= count:
                break
            if not size:
                raise ParseError(f"page {n} of the job list is empty, after {held} of {count} jobs")
        else:
            raise ParseError(f"the job list has more than {MAX_PAGES} pages")
    except (FetchError, ParseError) as e:
        kind = "parse_failed" if isinstance(e, ParseError) else "blocked_by_robots" if "robots.txt" in str(e) else "fetch_failed"
        return RunResult(kind, f"{e}. Saved postings were kept unchanged.")
    if not rows:
        return RunResult("no_postings_found", "The job list shows no jobs that could be in Canada. Not treating that as 'all closed'. "
                                              "Saved postings were kept unchanged.")

    def read(row):
        job = parse_job(get(row["url"], expect="html").body.decode("utf-8", errors="replace"))
        # the page's address is the fuller one; the list's own town stays when the page names none
        job["location"] = job["location"] if job.get("location") and resolve("", job["location"], "")[0] else row["location"]
        return {**job, "employment_status": job.get("employment_status") or row["employment_status"], "application_url": None}

    return listed_jobs.save_in_countries(source, out_root, list(rows.values()), read=read, wanted=["Canada"], listing_sha=sha, limit=limit,
                                         parse_errors=(ParseError,))
