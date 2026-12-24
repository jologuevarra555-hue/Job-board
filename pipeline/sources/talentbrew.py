"""TalentBrew careers sites (Radancy): IKEA, Ford, L'Oréal, Sanofi, Cargill, Unilever. Employers that hire all over the
world; only their jobs in Canada are read. Checked against the real sitemaps and pages on 2026-12-22 (tests/fixtures/talentbrew_*).

 * the job list: sources.json "sitemap_url", one file with every page of the site. It holds
     .../location/<town>-<province>-canada-jobs/<site>/6251999-.../4    a page for each Canadian town with jobs (6251999 is
                                                                      Canada's number in the GeoNames place list)
     .../job/<town>/<title>/<site>/<job number>                       a page for each job in the world
   so the Canadian towns come first, and only jobs whose address names one of them are opened: a few dozen, not thousands.
 * one job: standard job data (schema.org "JobPosting", read by schema_jobs). Its own country decides: London, Ontario is
   kept, London, England is left off and remembered (elsewhere.json), so its page is not read again.
The search pages, which robots.txt forbids on these sites, are not used. No HTTP happens in the parse functions."""
import re
import time
from urllib.parse import unquote, urlsplit

from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..urls import canonical, same_site
from . import listed_jobs, schema_jobs
from .schema_jobs import ParseError

# UniFirst's Canadian site is in French only: ".../lieu/offresdemploi-calgary-alberta-canada/...", ".../emploi/calgary/<title>/..." (2026-12-24)
CANADA = re.compile(r"/(?:location/([^/]+)-jobs|lieu/offresdemploi-([^/]+))/\d+/6251999(?:-[\d-]+)?/\d+/?$")
JOB = re.compile(r"/(?:job|emploi)/([^/]+)/([^/]+)/\d+/(\d+)/?$")
PROVINCES = ("newfoundland-and-labrador", "prince-edward-island", "northwest-territories", "british-columbia", "new-brunswick",
             "nova-scotia", "saskatchewan", "manitoba", "ontario", "alberta", "nunavut", "quebec", "yukon",
             "colombie-britannique", "nouveau-brunswick", "nouvelle-ecosse")
COUNTRY = {"ca": "Canada", "can": "Canada"}


def towns(pages) -> set:
    """How job addresses name the Canadian places of this site: {"toronto", "quebec-city", "ontario", "canada"}."""
    found = {"canada"}
    for url, _ in pages:
        m = CANADA.search(urlsplit(url).path)
        if not m:
            continue
        name = re.sub(r"-?canada$", "", unquote(m.group(1) or m.group(2)).lower())
        for p in PROVINCES:
            if name != p and name.endswith("-" + p):
                name = name[:-len(p) - 1]
                break
        found.add(name)
    return found - {""}


def job_rows(pages, site: str) -> list:
    """The jobs whose address names a Canadian place. (The sitemap's times are those of the sitemap itself: not used.)"""
    here, rows, seen = towns(pages), [], set()
    for loc, _ in pages:
        url = canonical(loc)
        m = JOB.search(urlsplit(url).path)
        if m and unquote(m.group(1)).lower() in here and url not in seen and same_site(url, site):
            seen.add(url)
            rows.append({"url": url, "job_id": m.group(3), "title": unquote(m.group(2)).replace("-", " "),
                         "title_from_address": True})
    return rows

KIND = re.compile(r"full|part|perman|regular|temp|contract|casual|term|season|intern|student|co-?op|relief|apprentice", re.I)


def countries(html: str) -> list:
    found = []
    for j in schema_jobs.find_postings(html)[:1]:
        places = j.get("jobLocation")
        for p in places if isinstance(places, list) else [places]:
            a = p.get("address") if isinstance(p, dict) else None
            c = a.get("addressCountry") if isinstance(a, dict) else None
            c = " ".join(str(c.get("name") if isinstance(c, dict) else c or "").split())
            if c:
                found.append(COUNTRY.get(c.lower(), c))
    return list(dict.fromkeys(found))


def in_canada(html: str) -> str:
    """The job's Canadian places, "Etobicoke, Ontario; Vaughan, Ontario"."""
    for j in schema_jobs.find_postings(html)[:1]:
        places = j.get("jobLocation")
        places = [p for p in (places if isinstance(places, list) else [places]) if isinstance(p, dict)
                  and isinstance(p.get("address"), dict) and str(p["address"].get("addressCountry")).lower() in ("canada", "ca", "can")]
        return schema_jobs._place(places)
    return None


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, limit=None,
                 delay=1.0):
    from ..run import RunResult      # imported here to avoid a circular import
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, float(source.get("crawl_delay", 1))))
    try:
        got = get(source["sitemap_url"])
        pages, _ = schema_jobs.parse_sitemap(got.body.decode("utf-8", errors="replace"))
        if not any(JOB.search(urlsplit(u).path) for u, _ in pages):
            raise ParseError("the sitemap lists no job pages: the site may have changed")
    except (FetchError, ParseError) as e:
        kind = ("parse_failed" if isinstance(e, ParseError) else "blocked_by_robots" if "robots.txt" in str(e)
                else "fetch_failed")
        return RunResult(kind, f"{e}. Saved postings were kept unchanged.")
    rows = job_rows(pages, source["url"])
    if not rows:
        return RunResult("no_postings_found", "The sitemap lists no jobs in Canada. Not treating that as 'all closed'. "
                                              "Saved postings were kept unchanged.")

    def read(row):
        html = get(row["url"], expect="html").body.decode("utf-8", errors="replace")
        job = schema_jobs.parse_job_page(html, source.get("text_selector"), source.get("automatic_deadline_days"))
        where = countries(html)
        if not where:
            raise ParseError("the job page does not say in which country the job is")
        if "Canada" not in where:
            raise listed_jobs.Elsewhere(where)
        job.update(location=in_canada(html) or job["location"])
        job.pop("source_job_id", None)
        if not KIND.search(job.get("employment_status") or ""):      # Cargill writes "Professional" or "Hourly" there
            job["employment_status"] = None
        return job

    return listed_jobs.save_in_countries(source, out_root, rows, read=read, wanted=["Canada"], listing_sha=got.sha256, limit=limit,
                                         parse_errors=(ParseError,))
