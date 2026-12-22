"""The Municipal Information Network's job boards, in English (municipalinfonet.com) and French (rimq.qc.ca), for cities
whose own careers site may not be read. The cities post these jobs there themselves. robots.txt of both allows it and asks
for 20 seconds between pages (checked 2026-12-22): "crawl_delay": 20.

 * the list: the board's own sitemap of open jobs (sources.json "url"; robots.txt names the index it is in). Each
   address holds the employer: /job/opportunity/municipal/<number>/<employer>/<category>/<province>/<title>.html, or
   /offre/emplois/municipal/<number>/<employer>/... in French. The employers' own pages there answer HTTP 500: not used;
 * one job: a schema.org JobPosting with title, place and post date; the deadline as shown on the page; the posting text
   in titled boxes (Description, Requirements, Salary & Benefits, Contact). Most cities add a PDF instead of a description:
   then that is read too.

sources.json: "employer" is a pattern the employer's name in the address must match in full ("city-of-kelowna"). All
sources of one board share a lane, and one run reads its list once. No HTTP happens in the parse functions."""
import html as htmllib
import json
import re
import time
from urllib.parse import unquote, urlsplit

from bs4 import BeautifulSoup

from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from ..urls import absolute, canonical, same_site
from . import listed_jobs
from .listed_jobs import ParseError
from .sf_rmk import parse_date
from .vpd_civilian import ExtractError, pdf_to_text

LIST_AGE = 3600                    # seconds a board's list is reused by its other cities in the same run
JOB = re.compile(r"/(?:job/opportunity|offre/emplois)/municipal/(\d+)/([^/]+)/(?:[^/]+/)*([^/]+)\.html$")
DEADLINE, KIND = ("application deadline", "fin du concours"), ("type", "type du poste")
FRENCH = {m: i for i, m in enumerate(("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre",
                                      "octobre", "novembre", "décembre"), 1)}
_lists = {}


def _t(el):
    return " ".join(el.get_text(" ").split()) if el else ""


def parse_list(xml: str, page_url: str) -> list:
    """Every open job on the board, with its employer as written in the address."""
    if "<urlset" not in xml:
        raise ParseError("the municipal job board's list is not a sitemap any more: the site may have changed")
    rows = {}
    for loc in re.findall(r"<loc>\s*(.*?)\s*</loc>", xml, re.S):
        url = canonical(htmllib.unescape(loc))
        m = JOB.search(urlsplit(url).path)
        if m and url.startswith("https://") and same_site(url, page_url):
            title = " ".join(unquote(m.group(3)).replace("-", " ").split())
            rows.setdefault(url, {"url": url, "job_id": m.group(1), "employer": m.group(2).strip("-"),
                                  "title": title[:1].upper() + title[1:], "title_from_address": True})
    if not rows:
        raise ParseError("no job could be read from the municipal job board's list: the site may have changed")
    return list(rows.values())


def _day(text):
    """'January 11, 2027 before 12:00' or 'Le lundi 11 janvier 2027 avant 12:00' -> '2027-01-11'"""
    m = re.match(r"(?:le\s+)?(?:[a-z]+di\s+|dimanche\s+)?(\d{1,2})(?:er)?\s+([a-zéû]+)\s+(20\d\d)\b", text or "", re.I)
    if m and m.group(2).lower() in FRENCH:
        return f"{m.group(3)}-{FRENCH[m.group(2).lower()]:02d}-{int(m.group(1)):02d}"
    m = re.match(r"([A-Za-z]+ \d{1,2}, 20\d\d)\b", text or "")
    return parse_date(m.group(1)) if m else None


def _posting(page) -> dict:
    for s in page.select('script[type="application/ld+json"]'):
        try:
            d = json.loads(s.string or "", strict=False)
        except ValueError:
            continue
        if isinstance(d, dict) and d.get("@type") == "JobPosting":
            return d
    return {}


def parse_job_page(html: str, url: str) -> dict:
    """The job; "pdf" is the address of its document when the page itself has no description."""
    page = BeautifulSoup(html, "html.parser")
    facts = {_t(x).rstrip(": ").casefold(): _t(x.find_next_sibling("div")) for x in page.select(".col_titre")}
    posting = _posting(page)
    title = " ".join(htmllib.unescape(posting.get("title") or "").split())
    if not title or not facts:
        raise ParseError("the job's details were not found on the municipal job board: the page layout may have changed")
    parts, described = [], False
    for box in page.select(".panel"):
        name, body = _t(box.select_one(".panel-heading strong")), box.select_one(".panel-boite")
        text = html_to_text(str(body)).strip() if body else ""
        if text:
            described = described or name.casefold() == "description"
            parts.append(text if name.casefold() == "description" else f"{name}\n{text}")
    pdf = page.select_one('embed[type="application/pdf"][src]')
    deadline, kind = (next((facts[k] for k in labels if facts.get(k)), None) for labels in (DEADLINE, KIND))
    place = (posting.get("jobLocation") or {}).get("address") or {}
    city, province = (place.get("addressLocality") or "").strip(" ,"), place.get("addressRegion")
    return {"title": title, "text": "\n\n".join(parts) or None, "employment_status": re.sub(r"^\(([^()]*)\)$", r"\1", kind or "") or None,
            "location": f"{city}, {province}" if city and province else None,
            "posted_date": (re.match(r"20\d\d-\d\d-\d\d", posting.get("datePosted") or "") or [None])[0],
            "closing_date": _day(deadline), "closing_date_text": deadline,
            "pdf": absolute(url, pdf["src"]) if pdf and not described else None}


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep,
                 limit=None, delay=1.0, clock=time.monotonic):
    from ..run import RunResult
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, float(source.get("crawl_delay", 20))))
    try:
        saved = _lists.get(source["url"])
        if fetch_fn is default_fetch and saved and clock() - saved[0] < LIST_AGE:
            _, everything, sha = saved
        else:
            page = get(source["url"])
            everything, sha = parse_list(page.body.decode("utf-8", errors="replace"), source["url"]), page.sha256
            _lists[source["url"]] = (clock(), everything, sha)
    except (FetchError, ParseError) as e:
        kind = "fetch_failed" if isinstance(e, FetchError) else "parse_failed"
        return RunResult(kind, f"{e}. Saved postings were kept unchanged.")
    rows = [dict(r) for r in everything if re.fullmatch(source["employer"], r["employer"])]

    def read(row):
        got = get(row["url"], expect="html")
        job = parse_job_page(got.body.decode("utf-8", errors="replace"), row["url"])
        pdf = job.pop("pdf")
        if pdf and same_site(pdf, row["url"]):
            text, _ = pdf_to_text(get(pdf, expect="pdf").body)
            text = (text or "").strip() or f"The full posting is a scanned PDF: {pdf}"         # Maple Ridge
            job["text"] = "\n\n".join(x for x in (text, job["text"]) if x)
        return job

    return listed_jobs.save(source, out_root, rows, read=read, listing_sha=sha, complete=True, limit=limit,
                            parse_errors=(ExtractError,),
                            note="" if rows else f"{source['company']} has no jobs on {urlsplit(source['url']).hostname} right now.")
