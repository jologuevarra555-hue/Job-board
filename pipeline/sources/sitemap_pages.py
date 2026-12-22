"""Employers whose own website lists every job page in its sitemap and shows each job as an ordinary page, without standard job
data: West Fraser (www.westfraser.com/jobs/<title>), checked against its real pages of 2026-12-22.

    {"id": "westfraser", "adapter": "sitemap_pages", "url": "https://www.westfraser.com/careers",
     "sitemap_url": "https://www.westfraser.com/sitemap.xml", "job_path": "^/jobs/([a-z0-9-]+)$", "text_selector": "...",
     "place_selector": ".address", "facts_selector": "..."}

 * "job_path": a pattern for the path of a job page's address; its first group is the job's id. The sitemap must be on the same site.
 * "place_selector" (CSS): the job's address, in the parts Drupal sites give it: .locality, .administrative-area, .country. Only jobs
   in Canada are shown. Jobs abroad are remembered with their sitemap time (elsewhere.json) and not opened again until the site
   changes them. An address without a country is reported, never guessed at.
 * "text_selector": the posting. "facts_selector": the box with "Posted Dec 15, 2026", "Full-Time" and "Requisition number: X".
robots.txt is honoured. No HTTP happens in the parse functions."""
import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from ..urls import canonical, same_site
from . import listed_jobs
from .listed_jobs import ParseError


def _clean(el) -> str:
    return " ".join(el.get_text(" ").split()).strip(" ,") if el is not None else ""


def parse_sitemap(xml: bytes, source) -> list:
    """[(url, id, the sitemap's time for it)] of the job pages."""
    if b"<!DOCTYPE" in xml or b"<!ENTITY" in xml:
        raise ParseError("the sitemap is not a plain sitemap")
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as e:
        raise ParseError(f"the sitemap is not valid XML: {e}") from e
    rows = {}
    for el in root:
        facts = {c.tag.split("}")[-1]: (c.text or "").strip() for c in el}
        url = canonical(facts.get("loc") or "")
        m = re.search(source["job_path"], urlsplit(url).path)
        if m and same_site(url, source["url"]):
            rows.setdefault(url, (url, m.group(1), facts.get("lastmod") or None))
    return list(rows.values())


def parse_job_page(html: str, source) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    title, where = _clean(soup.select_one("h1")), source["place_selector"]
    town, region, country = (_clean(soup.select_one(f"{where} {part}")) for part in (".locality", ".administrative-area", ".country"))
    text = html_to_text(str(soup.select_one(source["text_selector"]) or ""))
    if not title or len(text) < 100:
        raise ParseError("the job page has no title or text where they used to be: the site may have changed")
    if not country:
        raise ParseError("the job page does not say in which country the job is")
    if country != "Canada":
        raise listed_jobs.Elsewhere([country])
    facts = _clean(soup.select_one(source["facts_selector"]))
    posted, number = re.search(r"Posted (\w{3} \d{1,2}, \d{4})", facts), re.search(r"Requisition number: (\w+)", facts)
    kind = re.search(r"\b(Full|Part)-Time\b", facts)
    return {"title": title, "location": ", ".join(p for p in (town, region) if p) or "Canada",
            "posted_date": datetime.strptime(posted.group(1), "%b %d, %Y").date().isoformat() if posted else None,
            "requisition": number.group(1) if number else None, "employment_status": kind.group(0) if kind else None, "text": text}


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, limit=None, delay=1.0):
    from ..run import RunResult      # imported here to avoid a circular import
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, float(source.get("crawl_delay", 1))))
    try:
        got = get(source["sitemap_url"])
        listed = parse_sitemap(got.body, source)
    except (FetchError, ParseError) as e:
        kind = "parse_failed" if isinstance(e, ParseError) else "blocked_by_robots" if "robots.txt" in str(e) else "fetch_failed"
        return RunResult(kind, f"{e}. Saved postings were kept unchanged.")
    if not listed:
        return RunResult("no_postings_found", "The sitemap lists no job pages. Not treating that as 'all closed'. Saved postings were kept "
                                              "unchanged.")
    rows = [{"url": u, "job_id": i, "title": i.replace("-", " ").capitalize(), "title_from_address": True} for u, i, _ in listed]

    def read(row):
        return parse_job_page(get(row["url"], expect="html").body.decode("utf-8", errors="replace"), source)

    return listed_jobs.save_in_countries(source, out_root, rows, read=read, wanted=["Canada"], lastmods={u: t for u, _, t in listed},
                                         listing_sha=got.sha256, limit=limit, parse_errors=(ParseError,))
