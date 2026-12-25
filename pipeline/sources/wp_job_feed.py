"""Organizations whose WordPress site lists its jobs with the plugin "WP Job Manager". The careers page draws the list with a
script, but the plugin also gives it as a feed, on every such site at the same address (<site>/?feed=job_feed):

    {"id": "example", "company": "Example Health", "adapter": "wp_job_feed", "url": "https://example.org/careers/", "enabled": true}

 * "feed_url": the feed's address, when the site is not at the top of its domain ("https://example.org/en/?feed=job_feed").
 * "text_selector", "skip_titles", "skip_talent_pools": as in schema_jobs.py and listed_jobs.py.
The feed comes 100 jobs at a time ("&paged=2"), until a page has fewer. Quebec's public health network ("Santé Québec") uses
this plugin for all its hospitals and regions, each on its own address (chum.carrieresante.gouv.qc.ca), checked 2026-12-25.
The feed names each job, its page, town and hours; the page's own JobPosting data gives the text and dates (schema_jobs.py).
Some associations use the same plugin as a job board for their members (Children's Mental Health Ontario). A feed that names more
than one employer is refused: we only collect from an employer's own site.
An empty feed means that nothing is open. robots.txt is honoured for the feed and every page. No HTTP happens in parse_feed."""
import re
import time
from email.utils import parsedate_to_datetime
from html import unescape
from urllib.parse import urlsplit
from xml.etree import ElementTree

from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..urls import canonical, same_site
from . import listed_jobs, schema_jobs
from .listed_jobs import ParseError

AT_ONCE = 100               # the feed gives 10 jobs unless it is asked for more
MOST_PAGES = 15             # of 100 jobs; Quebec's health regions have a few hundred each


def _words(text) -> "str | None":
    return " ".join(unescape(text or "").split()) or None


def _day(text) -> "str | None":
    try:
        return parsedate_to_datetime(text).date().isoformat()
    except (TypeError, ValueError):
        return None


def feed_url(source) -> str:
    s = urlsplit(source["url"])
    return f"{source.get('feed_url') or f'{s.scheme}://{s.netloc}/?feed=job_feed'}&posts_per_page={AT_ONCE}"


def parse_feed(xml: bytes, source) -> list:
    """One row per job. Raises ParseError when this is not the plugin's feed, or a board with other organizations' jobs."""
    if b"<!DOCTYPE" in xml or b"<!ENTITY" in xml:
        raise ParseError("the job feed is not a plain feed")
    try:
        root = ElementTree.fromstring(xml.strip())
    except ElementTree.ParseError as e:
        raise ParseError(f"the job feed is not valid XML: {e}") from e
    if root.tag != "rss" or root.find("channel") is None:
        raise ParseError("the address of the job feed gives something else")
    rows, employers = {}, set()
    for item in root.iter("item"):
        facts = {}
        for el in item:
            facts.setdefault(el.tag.split("}")[-1], _words(el.text))
        url = canonical(facts.get("link") or "")
        if not url or not same_site(url, source["url"]) or not facts.get("title"):
            continue
        if facts.get("company"):
            employers.add(re.sub(r"\W+", "", facts["company"]).lower())
        rows.setdefault(url, {"url": url, "job_id": None, "title": facts["title"], "location": facts.get("location"),
                              "employment_status": facts.get("job_type"), "posted_date": _day(facts.get("pubDate"))})
    if len(employers) > 1:
        raise ParseError(f"the feed holds jobs of {len(employers)} employers: a job board, not an employer's own list")
    return list(rows.values())


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, limit=None, delay=1.0):
    from ..run import RunResult      # imported here to avoid a circular import
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, float(source.get("crawl_delay", 1))))
    try:
        got = get(feed_url(source))
        rows = parse_feed(got.body, source)
        complete, seen = len(rows) < AT_ONCE, {r["url"] for r in rows}
        for page in range(2, MOST_PAGES + 1):
            if complete:
                break
            more = parse_feed(get(f"{feed_url(source)}&paged={page}").body, source)
            new = [r for r in more if r["url"] not in seen]
            if more and not new:                    # this site gives the same jobs again: the rest of the list stays unread
                break
            rows, complete = rows + new, len(more) < AT_ONCE
            seen.update(r["url"] for r in new)
    except (FetchError, ParseError) as e:
        kind = "parse_failed" if isinstance(e, ParseError) else "blocked_by_robots" if "robots.txt" in str(e) else "fetch_failed"
        return RunResult(kind, f"{e}. Saved postings were kept unchanged.")
    if not rows:
        return RunResult("no_postings_found", "The job feed is empty: nothing is open. Not treating that as 'all closed'. "
                                              "Saved postings were kept unchanged.")

    def read(row):
        page = get(row["url"], expect="html").body.decode("utf-8", errors="replace")
        job = schema_jobs.parse_job_page(page, source.get("text_selector"), "always" if source.get("deadline_unreliable") else None)
        return {**job, "title": row["title"], "application_url": None}

    return listed_jobs.save(source, out_root, rows, read=read, listing_sha=got.sha256, complete=complete, limit=limit,
                            parse_errors=(schema_jobs.ParseError,))
