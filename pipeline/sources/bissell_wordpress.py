"""Bissell Centre (https://bissellcentre.org/careers/), an Edmonton non-profit. Checked against the real pages saved on
2026-11-29 (tests/fixtures/bissell_*):
 * The careers page is plain HTML. Each job is a block with an <h2> title, an <h4> "Type • Program" line, a short summary,
   "Application Deadline: November 27th, 2026", and two buttons: "Apply Now" (/careers/apply/?pos=..., an application form,
   never requested) and "Learn More" (https://bissellcentre.org/career/<slug>/, the full posting).
 * A job page has the same title in <h1> and the "Type • Program" line in <h4>; the posting text is in the main column
   (div.c8), the deadline again in the side column. There is no JSON-LD job data and no job number: the page's slug is used.
No HTTP happens here (see html_pages.py)."""
import re
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from ..htmltext import html_to_text
from ..urls import absolute, canonical
from .goa_successfactors import parse_long_date
from . import html_pages

HOST = "bissellcentre.org"
JOB_PATH = re.compile(r"^/career/([a-z0-9-]+)/?$")
DEADLINE = re.compile(r"Application Deadline:\s*(.+)", re.I)


class ParseError(Exception):
    pass


def _clean(s) -> str:
    return " ".join((s or "").split())


def job_link(href, base_url):
    """(canonical url, slug) for a Bissell job page link, else None. Application-form links never match."""
    url = canonical(absolute(base_url, href))
    s = urlsplit(url)
    m = JOB_PATH.match(s.path)
    if s.scheme != "https" or s.netloc.removeprefix("www.") != HOST or not m:
        return None
    return url.rstrip("/") + "/", m.group(1)


def _type_and_program(h4):
    parts = [_clean(p) for p in re.split(r"\s*[•·|]\s*", h4 or "") if _clean(p)]
    return (parts[0] if parts else None), (parts[1] if len(parts) > 1 else None)


def parse_listing(html: str, base_url: str) -> list:
    soup = BeautifulSoup(html, "html.parser")
    rows, seen = [], set()
    for a in soup.find_all("a", href=True):
        got = job_link(a["href"], base_url)
        if not got or got[0] in seen:
            continue
        block = a.find_parent("div", class_="c12") or a.parent
        h2, h4 = block.find("h2"), block.find("h4")
        if not h2:
            continue
        seen.add(got[0])
        m = DEADLINE.search(block.get_text("\n"))
        closing_text = _clean(m.group(1)) if m else None
        etype, program = _type_and_program(h4.get_text(" ") if h4 else "")
        rows.append({"url": got[0], "job_id": got[1], "title": _clean(h2.get_text(" ")), "category": program,
                     "employment_status": etype, "closing_text": closing_text, "closing_date": parse_long_date(closing_text)})
    return rows                           # none found: reported as "no postings found", never as "all closed"


def parse_job_page(html: str, url: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    main = soup.find("main")
    h1 = main.find("h1") if main else None
    row = h1.find_parent("div", class_="row") if h1 else None
    body = row.find("div", class_="c8") if row else None
    if not h1 or not body:
        raise ParseError("job details not found in the page: the site layout may have changed")
    h4 = row.find("h4")
    etype, program = _type_and_program(h4.get_text(" ") if h4 else "")
    side = row.find("div", class_="c4")
    m = DEADLINE.search(side.get_text("\n") if side else "")
    closing_text = _clean(m.group(1)) if m else None
    text = html_to_text(str(body))
    wage = re.search(r"^(?:Wage|Salary)\s*:?\s*(.+)$", text, re.I | re.M)
    m_slug = JOB_PATH.match(urlsplit(url).path)
    return {
        "source_job_id": m_slug.group(1) if m_slug else None,
        "title": _clean(h1.get_text(" ")),
        "category": program,
        "employment_status": etype,
        "department": program,
        "classification": None,
        "location": None,                 # Edmonton (the source's default location)
        "salary_text": _clean(wage.group(1)) if wage else None,
        "closing_date": parse_long_date(closing_text),
        "closing_date_text": closing_text,
        "text": text or None,
    }


def fetch_source(source, out_root, **kw):
    import sys
    return html_pages.fetch_source(sys.modules[__name__], source, out_root, **kw)
