"""Oracle Taleo Enterprise careers sites (<company>.taleo.net/careersection/<section>/): Hamilton Health Sciences (job page
checked 2026-12-22). (Taleo Business Edition, tre.tbe.taleo.net, is another product: reader taleo_business.)

How it works, read-only, with the pages Taleo makes for visitors and search engines:
 * the list: https://<host>/careersection/sitemap.jss?portalCode=<section>&lang=en, the site's own sitemap: one address per open
   job. The visible job list shows ten jobs at a time and needs form submissions for the rest, so it is not used;
 * one job: https://<host>/careersection/<section>/jobdetail.ftl?job=<number>&lang=en. The page carries its data as two lists,
   "_hlid" (the field names: reqlistitem.title, .primarylocation, .postingdate, .description ...) and "fillList" (their values,
   in the same order). Fields the employer added have a number for a name; their visible label is not used.
sources.json gives "host" and "section"; "canada_only": true for an employer that also hires abroad (Bell Textron: its places read
"CA-Quebec-Mirabel" and "US-Texas-Fort Worth"). No HTTP happens in the parse functions."""
import re
import time
from datetime import datetime
from urllib.parse import parse_qs, unquote, urlsplit

from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from . import listed_jobs
from .listed_jobs import ParseError

LOC = re.compile(r"<loc>\s*([^<]+?)\s*</loc>", re.I)
STRING = re.compile(r"'((?:[^'\\]|\\.)*)'", re.S)
MAX_JOBS = 1500
CA = {"Ontario", "Alberta", "British Columbia", "Quebec", "Québec", "Manitoba", "Saskatchewan", "Nova Scotia", "New Brunswick",
      "Newfoundland and Labrador", "Prince Edward Island", "Yukon", "Northwest Territories", "Nunavut"}

CODES = set("AB BC MB NB NL NS NT NU ON PE QC SK YT".split())


def list_url(source) -> str:
    return f"https://{source['host']}/careersection/sitemap.jss?portalCode={source['section']}&lang=en"


def job_url(source, job_id) -> str:
    return f"https://{source['host']}/careersection/{source['section']}/jobdetail.ftl?job={job_id}&lang=en"


def parse_list(text: str, source) -> list:
    """One row per job in the sitemap. Only this careers section's own job pages count."""
    rows, seen = [], set()
    for address in LOC.findall(text):
        parts = urlsplit(address.replace("&amp;", "&"))
        job = (parse_qs(parts.query).get("job") or [""])[0]
        if parts.hostname != source["host"] or not parts.path.endswith("/jobdetail.ftl") or not re.fullmatch(r"\w[\w-]*", job):
            continue
        if f"/careersection/{source['section']}/".lower() not in parts.path.lower() or job in seen:
            continue
        seen.add(job)
        rows.append({"url": job_url(source, job), "job_id": job, "title": f"Job {job}", "title_from_address": True})
    if not rows and "<urlset" not in text:
        raise ParseError("the list of job pages (sitemap) was not found: the site may have changed")
    return rows


def _value(raw: str) -> str:
    """A value as the page writes it: backslash escapes, and "!*!" in front of percent-encoded HTML."""
    text = re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m[1], 16)), raw)
    text = re.sub(r"\\(.)", r"\1", text, flags=re.S)
    text = unquote(text)                            # short values too: "Children%27s Hospital"; a lone "%" stays
    return html_to_text(text[3:]).strip() if text.startswith("!*!") else " ".join(text.split())


def fields(html: str) -> dict:
    """{field name: value} of a job page, in the page's order, first value of each name; {} when it is not a job page."""
    names = re.search(r"\bdescRequisition: \{.*?_hlid: \[(.*?)\]", html, re.S)
    values = re.search(r"fillList\('requisitionDescriptionInterface', 'descRequisition', \[(.*?)\]\);", html, re.S)
    if not names or not values:
        return {}
    names = [n.removeprefix("reqlistitem.") for n in STRING.findall(names.group(1))]
    values = STRING.findall(values.group(1))
    if len(names) != len(values):
        raise ParseError(f"{len(names)} field names but {len(values)} values: the page layout may have changed")
    out = {}
    for name, value in zip(names, values):
        if value and name not in out:
            out[name] = (value.startswith("!*!"), _value(value))
    return out


def _day(s):
    """'Dec 24, 2026, 11:59:00 PM' -> '2026-12-24'; 'Ongoing' -> None."""
    m = re.match(r"([A-Z][a-z]{2})[a-z]*\.? (\d{1,2}), (\d{4})\b", s or "")
    try:
        return datetime.strptime(" ".join(m.groups()), "%b %d %Y").date().isoformat() if m else None
    except ValueError:
        return None


def place(s):
    """'Ontario-Hamilton' -> 'Hamilton, Ontario'; 'Canada-Alberta-Edmonton', 'CA-Alberta-Edmonton' -> 'Edmonton, Alberta'."""
    parts = [p.strip() for p in re.split(r"\s*-\s*", s or "") if p.strip() and p.strip() not in ("Canada", "CA")]
    if len(parts) > 1 and parts[0] in CA:
        return f"{'-'.join(parts[1:])}, {parts[0]}"
    if len(parts) > 1 and parts[0] in CODES:                    # Jazz: "CA-ON-Toronto", "CA-TBD-TBD" (not decided)
        return f"{'-'.join(parts[1:])}, {parts[0]}"
    if parts and set(parts) == {"TBD"}:
        return None
    return s or None


def in_canada(s) -> bool:
    """Whether a place as Taleo writes it, country or province first, is in Canada. A page without a place counts as one:
    it is then shown without a place, as for every other employer."""
    first = re.split(r"\s*-\s*", (s or "").strip())[0]
    return not first or first in CA or first in ("Canada", "CA")


def _pay(got):
    low, high, per = (got.get(k, (False, ""))[1] for k in ("payvalue", "maximumsalary", "payfrequencybasis"))
    amounts = []
    for x in (low, high):
        if re.fullmatch(r"\d[\d,]*(?:\.\d+)?", x) and float(x.replace(",", "")) > 0:
            amounts.append(f"${float(x.replace(',', '')):,.2f}")
    amounts = list(dict.fromkeys(amounts))
    return " ".join([" to ".join(amounts), {"hourly": "per hour", "yearly": "per year", "annual": "per year", "annually":
                    "per year"}.get(per.lower(), per)]).strip() if amounts else None


def parse_job_page(html: str, job_id: str) -> dict:
    got = fields(html)
    text = lambda name: got.get(name, (False, ""))[1] or None
    if not text("title"):
        raise ParseError("the job's details were not found in the page: the job may be closed or the layout has changed")
    if job_id not in (text("contestnumber"), text("no")):
        raise ParseError(f"the page is for job {text('contestnumber')}, not {job_id}")
    body = "\n\n".join(value for long, value in got.values() if long and value)
    closes = text("unpostingdate")
    return {"title": text("title"), "text": body or None, "location": place(text("primarylocation")),
            "department": text("organization"), "category": text("jobfield"), "employment_status": text("jobschedule"),
            "salary_text": _pay(got), "posted_date": _day(text("postingdate")), "closing_date": _day(closes),
            "closing_date_text": closes if _day(closes) else None}


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, limit=None, delay=1.0):
    from ..run import RunResult      # imported here to avoid a circular import
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, float(source.get("crawl_delay", 1))))
    try:
        got = get(list_url(source))
        rows = parse_list(got.body.decode("utf-8", errors="replace"), source)
    except FetchError as e:
        kind = "blocked_by_robots" if "robots.txt" in str(e) else "fetch_failed"
        return RunResult(kind, f"{e}. Saved postings were kept unchanged.")
    except ParseError as e:
        return RunResult("parse_failed", f"{e}. Saved postings were kept unchanged.")
    if not rows:
        return RunResult("no_postings_found", "The site's list shows no jobs. Not treating that as 'all closed'. "
                                              "Saved postings were kept unchanged.")
    if len(rows) > MAX_JOBS:
        return RunResult("parse_failed", f"{len(rows)} jobs listed, more than the safety limit of {MAX_JOBS}. "
                                         "Saved postings were kept unchanged.")

    def read(row):
        html = get(row["url"], expect="html").body.decode("utf-8", errors="replace")
        if source.get("canada_only"):
            where = fields(html).get("primarylocation", (False, ""))[1]
            if not in_canada(where):
                raise listed_jobs.Elsewhere([where])
        return parse_job_page(html, row["job_id"])

    if source.get("canada_only"):
        return listed_jobs.save_in_countries(source, out_root, rows, read=read, wanted=["Canada"], listing_sha=got.sha256,
                                             complete=True, limit=limit, parse_errors=(ParseError,))
    return listed_jobs.save(source, out_root, rows, read=read, listing_sha=got.sha256, complete=True, limit=limit,
                            parse_errors=(ParseError,))
