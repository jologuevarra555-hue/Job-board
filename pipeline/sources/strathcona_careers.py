"""Strathcona County (https://www.strathcona.ca/council-county/careers/). Checked against the real pages saved on 2026-11-29
(tests/fixtures/strathcona_*):
 * The careers page lists every open job as a card in div#career-list: a link "opportunity/<competition number>",
   "Competition number 13053", the title in <h3>, then "Position" (Permanent, Temporary, Non-Permanent Hourly) and
   "Apply Before" (Dec. 10, 2026). Applications go to an Oracle portal, which is never requested.
 * Each job page (/council-county/careers/opportunity/<number>/) has a header with "Label / value" pairs (Job Category,
   Permanent/Temporary/Non-Permanent Hourly, Apply Before, Job Schedule, Hours per week, Pay range) and the posting text
   from "Job Description" on.
 * The site's robots.txt allows these pages (not its careers feed, which is never used) and asks for 4 seconds between
   requests: sources.json sets crawl_delay accordingly.
No HTTP happens here (see html_pages.py)."""
import re
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from ..htmltext import html_to_text
from ..urls import absolute, canonical
from .goa_successfactors import parse_long_date
from . import html_pages

HOST = "www.strathcona.ca"
JOB_PATH = re.compile(r"^/council-county/careers/opportunity/(\d+)/?$")
HEADER_LABELS = ("Job Category", "Permanent/Temporary/Non-Permanent Hourly", "Apply Before", "Job Schedule",
                 "Hours per week", "Pay range")


class ParseError(Exception):
    pass


def _clean(s) -> str:
    return " ".join((s or "").split())


def job_link(href, base_url):
    url = canonical(absolute(base_url, href))
    s = urlsplit(url)
    m = JOB_PATH.match(s.path)
    if s.scheme != "https" or s.netloc != HOST or not m:
        return None
    return f"https://{HOST}/council-county/careers/opportunity/{m.group(1)}/", m.group(1)


def _card_value(card, label):
    for p in card.find_all("p"):
        if _clean(p.get_text(" ")).lower() == label.lower():
            box = p.find_parent("div")
            nxt = box.find_next_sibling("div") if box else None
            return _clean(nxt.get_text(" ")) if nxt else None
    return None


def parse_listing(html: str, base_url: str) -> list:
    soup = BeautifulSoup(html, "html.parser")
    box = soup.find(id="career-list")
    if box is None:
        raise ParseError("the job list (career-list) was not found: the page layout may have changed")
    rows, seen = [], set()
    for a in box.find_all("a", href=True):
        got = job_link(a["href"], base_url)
        if not got or got[0] in seen:
            continue
        h3 = a.find("h3")
        if not h3:
            continue
        seen.add(got[0])
        closing_text = _card_value(a, "Apply Before")
        rows.append({"url": got[0], "job_id": got[1], "title": _clean(h3.get_text(" ")), "category": None,
                     "employment_status": _card_value(a, "Position"), "closing_text": closing_text,
                     "closing_date": parse_long_date(closing_text)})
    return rows


def _header_pairs(lines):
    out, i = {}, 0
    while i < len(lines):
        if lines[i] in HEADER_LABELS and i + 1 < len(lines) and lines[i + 1] not in HEADER_LABELS:
            out[lines[i]] = lines[i + 1]
            i += 2
            continue
        i += 1
    return out


def parse_job_page(html: str, url: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    main = soup.find("main", id="main-content")
    head = main.find("div", class_="lf-career-header") if main else None
    if not head:
        raise ParseError("job details not found in the page: the site layout may have changed")
    lines = html_to_text(str(head)).split("\n")
    num = re.search(r"Competition number\s+(\d+)", "\n".join(lines))
    title = next((l for l in lines if l and not l.startswith("Competition number") and l not in HEADER_LABELS), None)
    pairs = _header_pairs(lines)
    body = "\n".join(html_to_text(str(d)) for d in main.find_all("div", recursive=False) if d is not head)
    body = re.sub(r"\n(?:Apply now|Back to Careers)\s*(?=\n|$)", "", body).strip()
    hours = pairs.get("Hours per week")
    status = ", ".join(x for x in (pairs.get("Permanent/Temporary/Non-Permanent Hourly"), pairs.get("Job Schedule")) if x) or None
    closing_text = pairs.get("Apply Before")
    return {
        "source_job_id": num.group(1) if num else None,
        "title": title,
        "category": pairs.get("Job Category"),
        "employment_status": status,
        "department": pairs.get("Job Category"),
        "classification": None,
        "location": None,                 # Sherwood Park (the source's default location); the page names no other place
        "salary_text": pairs.get("Pay range"),
        "hours_of_work": f"{hours} hours per week" if hours else None,
        "closing_date": parse_long_date(closing_text),
        "closing_date_text": closing_text,
        "text": body or None,
    }


def fetch_source(source, out_root, **kw):
    import sys
    return html_pages.fetch_source(sys.modules[__name__], source, out_root, **kw)
