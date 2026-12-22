"""The Municipal Information Network's job board (municipalinfonet.com/jobs), for cities whose own careers site may not be
read. The cities post these jobs there themselves. Its robots.txt allows it and asks for 20 seconds between pages
(checked 2026-12-22): "crawl_delay": 20.

 * the list: sources.json "url", the city's own page there (/jobs/municipal/employer/<n>/0/<name>.html), with its open jobs;
 * one job: /job/opportunity/municipal/<job number>/<employer>/<category>/<province>/<title>.html, a schema.org JobPosting
   with title, place, post date and deadline ("validThrough" is the deadline shown on the page), and the posting text in
   titled boxes (Description, Requirements, Salary & Benefits, Contact).

No HTTP happens in the parse functions."""
import re
import time
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from ..urls import absolute, canonical, same_site
from . import listed_jobs
from .listed_jobs import ParseError
from .sf_rmk import parse_date

JOB = re.compile(r"/job/opportunity/municipal/(\d+)/([^/]+)/")


def _t(el):
    return " ".join(el.get_text(" ").split()) if el else ""


def parse_job_page(html: str, url: str) -> dict:
    page = BeautifulSoup(html, "html.parser")
    facts = {}
    for label in page.select(".col_titre"):
        facts[_t(label).rstrip(":").casefold()] = _t(label.find_next_sibling("div"))
    parts = []
    for box in page.select(".panel"):
        name, body = _t(box.select_one(".panel-heading strong")), box.select_one(".panel-boite")
        text = html_to_text(str(body)).strip() if body else ""
        if text:
            parts.append(f"{name}\n{text}" if name and name != "Description" else text)
    deadline = facts.get("application deadline")
    if deadline is None and not parts:
        raise ParseError("the job's details were not found on municipalinfonet.com: the page layout may have changed")
    return {"text": "\n\n".join(parts) or None, "employment_status": facts.get("type") or None,
            "closing_date": parse_date(re.sub(r"\s*before.*$", "", deadline or "")), "closing_text": deadline or None}
