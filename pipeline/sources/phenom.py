"""Phenom careers sites of large employers: RBC (https://jobs.rbc.com/ca/en), Air Canada (https://careers.aircanada.com/ca/en).
Checked against the real pages on 2026-12-21. The City of Edmonton's Phenom site has its own reader (edmonton_phenom.py);
this one reuses its job-page parser.

How it works, read-only, the same public pages a search engine reads:
 * the site's sitemap ("sitemap_url" in sources.json) lists every job page, /<country>/<lang>/job/<job number>/<title>
   (/global/en/job/... at Cisco, Winners' owner TJX and Roche),
   with a last-changed time. A sitemap index (sitemap1.xml, sitemap2.xml, ...) is followed, on the same site only.
 * each job page carries the job's data in a "phApp.ddo = {...}" block: title, description, location, country and every
   location of a multi-location job. edmonton_phenom.parse_job_page reads it.
 * Canada only: these employers also hire abroad, and the sitemap does not say where a job is. So a new job's page is
   read once; a job with no location in a country listed in sources.json "countries" (default ["Canada"]) is left off
   the board and remembered in elsewhere.json with its sitemap time, so it is not read again until the site changes it.
   A job not yet read (max_pages_per_run) is not shown until its country is known.
 * "search_url" (Michaels, Winners' owner TJX, Cisco, DHL, Skechers, ...: a few jobs in Canada among thousands abroad): the
   site's own list with its Country filter, <search_url>?qcountry=Canada&size=100&from=0, 100, ..., is read in place of the
   sitemap. The list carries its jobs in the same "phApp.ddo" block. Nearly every job of a filtered list names Canada: a page
   where most do not means the site ignored the filter, and is not used. "job_number": "jobSeqNo" for a site whose
   job addresses use its longer number (Cisco, Roche, DHL) in place of "jobId". "country_word": "CAN" for a site that writes
   the country so (OpenText: 0 jobs under "Canada", 109 under "CAN"); "countries" then needs that word too.
Never requested: apply, job cart or sign-in pages. robots.txt is honoured. No HTTP happens in the parse functions."""
import re
import time
import xml.etree.ElementTree as ET
from urllib.parse import quote, unquote, urlsplit

from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..urls import canonical, same_site
from . import edmonton_phenom, listed_jobs

JOB_PATH = re.compile(r"^(?:/(?:[a-z]{2}|global|amer|apac|emea|corporate/global)/[a-z]{2})?/job/([A-Za-z0-9_-]+)(?:/([^/]*))?/?$")
MAX_JOBS = 3000            # a sanity limit: more than this in the sitemap means something changed
MAX_SITEMAPS = 20
SEARCH_PAGE = 100


class ParseError(Exception):
    pass


def parse_sitemap(xml_text: str):
    """('index', [child sitemap urls]) or ('jobs', [(url, job number, title from the address, lastmod)])."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as e:
        raise ParseError(f"sitemap is not valid XML: {e}") from e
    kind = root.tag.split("}")[-1]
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
        if kind == "sitemapindex":
            out.append(loc)
            continue
        # Circle K's titles, and so its addresses, contain (hidden) spaces: "/Préposé-e-au-service -ACT"
        loc = re.sub(r"\s", lambda s: quote(s.group(0)), loc)
        m = JOB_PATH.match(urlsplit(loc).path)
        url = canonical(loc)
        if m and url not in seen:
            seen.add(url)
            title = " ".join(unquote(m.group(2) or "").replace("-", " ").split()) or f"Job {m.group(1)}"
            out.append((url, m.group(1), title, lastmod))
    return ("index" if kind == "sitemapindex" else "jobs"), out


def parse_search(html: str, base: str, number: str = "jobId", country: str = "Canada"):
    """One page of the site's own filtered list: ([rows], how many jobs the whole list has). ParseError when the page is not
    such a list, or when most jobs on it name another country (the site did not apply the filter). A few that do not name it
    (Winners' list has some) are kept: their own pages decide."""
    found = (edmonton_phenom._json_after(html, "phApp.ddo") or {}).get("eagerLoadRefineSearch")
    jobs = (found.get("data") or {}).get("jobs") if isinstance(found, dict) else None
    if not isinstance(jobs, list):
        raise ParseError("the page carries no job list: the site may have changed")
    names = [" | ".join(map(str, [j.get("country"), *(j.get("multi_location") or [])])) for j in jobs]
    if sum(not re.search(rf"\b{re.escape(country)}\b", n, re.I) for n in names) * 2 > len(jobs):
        raise ParseError(f"the list shows jobs outside {country}: the site did not apply its Country filter")
    rows = []
    for j in jobs:
        jid, title = str(j.get(number) or "").strip(), " ".join(str(j.get("title") or "").split())
        if jid and title:
            slug = re.sub(r"\W+", "-", title).strip("-")
            rows.append({"url": canonical(f"{base}/job/{jid}/{slug}"), "job_id": jid, "title": title,
                         "location": " ".join(str(j.get("cityStateCountry") or "").split()) or None})
    total = found.get("totalHits")
    return rows, int(total) if str(total).isdigit() else None


def read_search(source, get):
    """(rows, whether the whole list was read, checksum of the first page). Raises when the first page cannot be used."""
    base, country = source["search_url"].rsplit("/", 1)[0], source.get("country_word", "Canada")
    rows, total, sha, start = {}, None, None, 0
    while start < int(source.get("max_jobs", MAX_JOBS)):
        try:
            got = get(f"{source['search_url']}?qcountry={quote(country)}&size={SEARCH_PAGE}&from={start}", expect="html")
            page, stated = parse_search(got.body.decode("utf-8", errors="replace"), base, source.get("job_number", "jobId"), country)
        except (FetchError, ParseError):
            if not rows:
                raise
            return list(rows.values()), False, sha
        sha, total = sha or got.sha256, total if total is not None else stated
        new = [r for r in page if r["url"] not in rows]
        rows.update((r["url"], r) for r in new)
        start += len(page)
        if not new or total is None or start >= total:
            break
    return list(rows.values()), total is not None and len(rows) >= total * 0.95, sha       # Michaels: 2 of 128 stand there twice


def _job(html: str) -> dict:
    ddo = edmonton_phenom._json_after(html, "phApp.ddo")
    job = (((ddo or {}).get("jobDetail") or {}).get("data") or {}).get("job") if isinstance(ddo, dict) else None
    return job if isinstance(job, dict) else {}


def places_here(html: str, wanted) -> "str | None":
    """For a job whose first place is abroad and which is open in Canada too (Marsh: Chicago, Toronto): its places here."""
    job, found = _job(html), []
    if not in_countries([str(job.get("country") or "")], wanted):
        for x in job.get("multi_location") or []:
            if isinstance(x, dict) and in_countries([str(x.get("country") or "").strip()], wanted):
                name = " ".join(str(x.get("cityStateCountry") or x.get("location") or x.get("country")).split())
                if name not in found:
                    found.append(name)
    return "; ".join(found) or None


def job_countries(html: str) -> list:
    """Every country the job page names for the job (main location and all others), as written by the site."""
    job = _job(html)
    found = [job.get("country")] + [x.get("country") for x in job.get("multi_location") or [] if isinstance(x, dict)]
    return [str(c).strip() for c in found if c and str(c).strip()]


def in_countries(countries, wanted) -> bool:
    want = {w.casefold() for w in wanted}
    return any(c.casefold() in want for c in countries)


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep,
                 limit=None, delay=1.0):
    from ..run import RunResult      # imported here to avoid a circular import
    wanted = source.get("countries") or ["Canada"]
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, float(source.get("crawl_delay", 1))))

    def read(row):
        page = get(row["url"], expect="html")
        html = page.body.decode("utf-8", errors="replace")
        job = edmonton_phenom.parse_job_page(html)
        countries = job_countries(html)
        if not in_countries(countries, wanted):
            raise listed_jobs.Elsewhere(countries)
        job["location"] = places_here(html, wanted) or job["location"]
        return job

    if source.get("search_url"):
        try:
            rows, complete, sha = read_search(source, get)
        except (FetchError, ParseError) as e:
            kind = "parse_failed" if isinstance(e, ParseError) else "blocked_by_robots" if "robots.txt" in str(e) else "fetch_failed"
            return RunResult(kind, f"{e}. Saved postings were kept unchanged.")
        if not rows:
            return RunResult("no_postings_found", "The site's own list shows no jobs in Canada. Not treating that as 'all "
                                                  "closed'. Saved postings were kept unchanged.")
        return listed_jobs.save_in_countries(source, out_root, rows, read=read, wanted=wanted, listing_sha=sha, complete=complete,
                                             limit=limit, parse_errors=(ParseError, edmonton_phenom.ParseError))
    first = source["sitemap_url"]
    entries, todo, done, sha, complete = [], [first], set(), None, True
    while todo and len(done) < MAX_SITEMAPS:
        sm_url = todo.pop(0)
        if sm_url in done or not same_site(sm_url, first):
            continue
        done.add(sm_url)
        try:
            got = get(sm_url)
            kind, items = parse_sitemap(got.body.decode("utf-8", errors="replace"))
        except (FetchError, ParseError) as e:
            if sm_url == first:
                kind_ = "fetch_failed" if isinstance(e, FetchError) else "parse_failed"
                return RunResult(kind_, f"{e}. Saved postings were kept unchanged.")
            complete = False                 # one part of the sitemap failed: nothing is marked no longer listed
            continue
        sha = sha or got.sha256
        if kind == "index":
            todo.extend(items)
        else:
            entries.extend(e for e in items if same_site(e[0], first))
    if todo:
        complete = False
    seen, unique = set(), []
    for e in entries:
        if e[0] not in seen:
            seen.add(e[0])
            unique.append(e)
    if not unique:
        return RunResult("no_postings_found", "The sitemap lists no job pages. Not treating that as 'all closed'. "
                                              "Saved postings were kept unchanged.")
    if len(unique) > int(source.get("max_jobs", MAX_JOBS)):
        return RunResult("parse_failed", f"The sitemap lists {len(unique)} jobs, more than the safety limit. Nothing "
                                         "was changed. Saved postings were kept unchanged.")

    return listed_jobs.save_in_countries(
        source, out_root, [{"url": u, "job_id": jid, "title": title, "title_from_address": True} for u, jid, title, _ in unique],
        read=read, wanted=wanted,
        lastmods={u: lm for u, _, _, lm in unique}, listing_sha=sha, complete=complete, limit=limit,
        parse_errors=(ParseError, edmonton_phenom.ParseError))
