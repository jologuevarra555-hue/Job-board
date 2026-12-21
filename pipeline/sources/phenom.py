"""Phenom careers sites of large employers: RBC (https://jobs.rbc.com/ca/en), Air Canada (https://careers.aircanada.com/ca/en).
Checked against the real pages on 2026-12-21. The City of Edmonton's Phenom site has its own reader (edmonton_phenom.py);
this one reuses its job-page parser.

How it works, read-only, the same public pages a search engine reads:
 * the site's sitemap ("sitemap_url" in sources.json) lists every job page, /<country>/<lang>/job/<job number>/<title>,
   with a last-changed time. A sitemap index (sitemap1.xml, sitemap2.xml, ...) is followed, on the same site only.
 * each job page carries the job's data in a "phApp.ddo = {...}" block: title, description, location, country and every
   location of a multi-location job. edmonton_phenom.parse_job_page reads it.
 * Canada only: these employers also hire abroad, and the sitemap does not say where a job is. So a new job's page is
   read once; a job with no location in a country listed in sources.json "countries" (default ["Canada"]) is left off
   the board and remembered in elsewhere.json with its sitemap time, so it is not read again until the site changes it.
   A job not yet read (max_pages_per_run) is not shown until its country is known.
Never requested: apply, job cart, sign-in or search pages. robots.txt is honoured. No HTTP happens in the parse functions."""
import re
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import unquote, urlsplit

from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..storage import read_json, write_json_atomic
from ..urls import canonical, same_site
from . import edmonton_phenom, listed_jobs

JOB_PATH = re.compile(r"^(?:/[a-z]{2}/[a-z]{2})?/job/([A-Za-z0-9_-]+)(?:/([^/]*))?/?$")
MAX_JOBS = 3000            # a sanity limit: more than this in the sitemap means something changed
MAX_SITEMAPS = 20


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
        m = JOB_PATH.match(urlsplit(loc).path)
        url = canonical(loc)
        if m and url not in seen:
            seen.add(url)
            title = " ".join(unquote(m.group(2) or "").replace("-", " ").split()) or f"Job {m.group(1)}"
            out.append((url, m.group(1), title, lastmod))
    return ("index" if kind == "sitemapindex" else "jobs"), out


def job_countries(html: str) -> list:
    """Every country the job page names for the job (main location and all others), as written by the site."""
    ddo = edmonton_phenom._json_after(html, "phApp.ddo")
    job = (((ddo or {}).get("jobDetail") or {}).get("data") or {}).get("job") if isinstance(ddo, dict) else None
    if not isinstance(job, dict):
        return []
    found = [job.get("country")] + [x.get("country") for x in job.get("multi_location") or [] if isinstance(x, dict)]
    return [str(c).strip() for c in found if c and str(c).strip()]


def in_countries(countries, wanted) -> bool:
    want = {w.casefold() for w in wanted}
    return any(c.casefold() in want for c in countries)


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep,
                 limit=None, delay=1.0):
    from ..run import RunResult      # imported here to avoid a circular import
    out_dir = Path(out_root) / "raw" / source["id"]
    wanted = source.get("countries") or ["Canada"]
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, float(source.get("crawl_delay", 1))))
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

    # jobs already known to be outside the wanted countries, unchanged since: skipped without asking the site again
    elsewhere_file = out_dir / "elsewhere.json"
    old_elsewhere = read_json(elsewhere_file, default=None) or {}
    lastmods = {u: lm for u, _, _, lm in unique}
    elsewhere = {u: v for u, v in old_elsewhere.items() if u in lastmods and v.get("sitemap_lastmod") == lastmods[u]}
    rows = [{"url": u, "job_id": jid, "title": title} for u, jid, title, lm in unique if u not in elsewhere]
    found_out = {}

    def read(row):
        page = get(row["url"], expect="html")
        html = page.body.decode("utf-8", errors="replace")
        job = edmonton_phenom.parse_job_page(html)
        countries = job_countries(html)
        if not in_countries(countries, wanted):
            found_out[row["url"]] = {"countries": countries, "sitemap_lastmod": lastmods.get(row["url"])}
            raise ParseError("outside " + ", ".join(wanted))
        return job

    result = listed_jobs.save(source, out_root, rows, read=read, listing_sha=sha, complete=complete, limit=limit,
                              parse_errors=(ParseError, edmonton_phenom.ParseError))
    elsewhere.update(found_out)
    write_json_atomic(elsewhere_file, elsewhere)

    # Only jobs whose page was read and found in a wanted country are kept on the board.
    out_file = out_dir / "postings.json"
    saved = read_json(out_file, default=None) or {}
    keep = [p for p in saved.get("postings", [])
            if p["canonical_url"] not in elsewhere and (p.get("document_text") or p.get("document_fetched_at"))]
    saved["postings"] = keep
    write_json_atomic(out_file, saved)
    result.postings = keep
    result.message += (f" {len(elsewhere)} jobs outside {', '.join(wanted)} left off ({len(found_out)} found this run, "
                       "counted as failed above). Shown: " + str(len(keep)) + ".")
    return result
