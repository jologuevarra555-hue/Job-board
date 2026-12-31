"""Any careers site whose job pages carry standard job data (schema.org "JobPosting", the data careers sites publish
so that search engines can show their jobs).

How it works:
 * The job pages are found in the site's sitemap ("sitemap_url") or, without one, as links on the careers page ("url").
   Only addresses containing "job_path" (for example "/job/") count as job pages, so other pages are never read.
 * Each job page is read once, and again only when the sitemap says it changed. Its JobPosting data gives the title,
   dates, location, salary and the full posting text. A page without that data is reported, never guessed at.
 * A job is closed only when its own closing date has passed or it leaves the list, as for the other sources.

    {"id": "example", "company": "Example Org", "adapter": "schema_jobs", "url": "https://careers.example.org/",
     "sitemap_url": "https://careers.example.org/sitemap.xml", "job_path": "/job/", "enabled": true}

Optional: "max_jobs" (safety limit, default 300) and "sitemap_lastmod_unreliable" (with "refresh_hours", see below),
"crawl_delay" (seconds between requests, when the site's robots.txt asks for more than one), "text_selector" (CSS: the
parts of the job page that hold the posting, for a site whose JobPosting data has only the first part of it, as Lethbridge's),
"automatic_deadline_days" (ATB: 180): the site gives every job a validThrough exactly that long after its posting time.
That is the hiring system's own default, not a deadline, so it is not shown as one; any other validThrough is. "always":
the site makes a new one at every visit (Enterprise Mobility: two months from now), so none is ever used;
"more_sitemaps": further lists of job pages, for a site with one per language (Enterprise Mobility);
"max_pages_per_run": at most this many job pages per run, new jobs first (Interior Health lists over 1,300);
"job_host": the hiring site the employer's own page links to, when the job pages are there (Outward Bound Canada: employmenthero.com);
"old_host": the site's former address, which its sitemap still names (Northern Health): its own current one is used instead;
"job_pattern" (regular expression): only job pages whose address matches it, for example those in Canadian towns;
"list_selector" (CSS; without a sitemap): only links in these parts of the list page, such as the rows that name Canada for an
employer that also hires abroad (Uline: 'li:has(.jobLocation:-soup-contains(", Canada"))');
"links_in_data" (regular expression; without a sitemap): the list page keeps its jobs as data and shows only the first few as links
(RONA: 10 of 269); the pattern's first group is the address of a job page;
"employment_type_unreliable" (ATB): the site's data calls every job FULL_TIME, part-time ones too, so it is left out.
"linked_posting" (MD of Greenview): the text is a summary with "Click here to see the full posting": the first PDF it links to on
the employer's own site is read too and added below it.
"skip_text": a pattern for postings that say they are not for the public (Santé Québec Saguenay: "Concours réservé au personnel"): not saved.
Loblaw, whose data has neither the pay nor the store: "salary_pattern" (regular expression: its groups are the pay, looked
for in the posting's own text) and "department_selector" (CSS: the logo or the words that name the store; "department_names"
corrects names the site shortens).

No HTTP happens in the parsing functions, only in fetch_source."""
import hashlib
import json
import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots, utcnow
from ..htmltext import html_to_text
from ..storage import read_json, write_bytes_atomic, write_json_atomic
from ..urls import absolute, ascii_url, canonical, same_site
from .vpd_civilian import ExtractError as PdfError, pdf_to_text

MAX_JOBS = 300            # more job pages than this means job_path matches too much: stop and say so
MAX_SITEMAPS = 5          # a sitemap index is followed this many child sitemaps deep, no more
MAX_CHARS = 60_000
SKIP_WORDS = ("/apply", "login", "signin", "jobcart", "chatbot")
LD_RE = re.compile(r"<script[^>]+type\s*=\s*[\"']application/ld(?:\+|&#x2B;|&#43;)json[\"'][^>]*>(.*?)</script>", re.S | re.I)
HREF_RE = re.compile(r"<a\b[^>]*\bhref\s*=\s*[\"']([^\"'#]+)[\"']", re.I)


def _hours_since(iso, now_iso) -> float:
    try:
        return (datetime.fromisoformat(now_iso) - datetime.fromisoformat(iso)).total_seconds() / 3600
    except (TypeError, ValueError):
        return float("inf")


class ParseError(Exception):
    pass


class ExtractError(Exception):
    pass


# ------------------------------------------------------------------ finding the job pages
def parse_sitemap(xml_text: str):
    """([(url, lastmod or None)], [child sitemap urls]) from a sitemap or a sitemap index."""
    try:
        root = ET.fromstring(xml_text.strip().encode("utf-8"))
    except ET.ParseError as e:
        raise ParseError(f"sitemap is not valid XML: {e}") from e
    pages, children = [], []
    index = root.tag.split("}")[-1] == "sitemapindex"
    for el in root:
        loc = lastmod = None
        for c in el:
            name = c.tag.split("}")[-1]
            if name == "loc":
                loc = (c.text or "").strip()
            elif name == "lastmod":
                lastmod = (c.text or "").strip() or None
        if loc:
            (children if index else pages).append(loc if index else (loc, lastmod))
    return pages, children


def is_job_url(url: str, job_path: str, base: str) -> bool:
    p = urlsplit(url)
    path = (p.path + ("?" + p.query if p.query else "")).lower()
    return (p.scheme in ("http", "https") and same_site(url, base) and job_path.lower() in path
            and not any(w in path for w in SKIP_WORDS) and path.rstrip("/") != job_path.lower().rstrip("/"))


def job_links(page_html: str, base_url: str, job_path: str, job_host: str = None) -> list:
    """Job page links on a careers page: [canonical url], in page order, without repeats. They are on the careers page's own
    site, or on "job_host" when that is given."""
    out, seen = [], set()
    for href in HREF_RE.findall(page_html or ""):
        try:
            u = canonical(ascii_url(absolute(base_url, href)))
        except ValueError:
            continue
        if u not in seen and is_job_url(u, job_path, f"https://{job_host}/" if job_host else base_url):
            seen.add(u)
            out.append(u)
    return out


def guess_job_path(urls) -> "str | None":
    """The first path segment most job pages share ('/job/', '/jobs/', '/careers/job/' ...), or None."""
    counts = {}
    for u in urls:
        parts = [x for x in urlsplit(u).path.split("/") if x]
        for n in (1, 2):
            if len(parts) > n and re.search(r"job|posting|vacanc|position|career|opening|requisition", parts[n - 1], re.I):
                key = "/" + "/".join(parts[:n]) + "/"
                counts[key] = counts.get(key, 0) + 1
    return max(counts, key=lambda k: (counts[k], len(k))) if counts else None


# ------------------------------------------------------------------ one job page
def find_postings(page_html: str) -> list:
    found = []

    def walk(o):
        if isinstance(o, list):
            for x in o:
                walk(x)
        elif isinstance(o, dict):
            t = o.get("@type")
            if "JobPosting" in (t if isinstance(t, list) else [t]):
                found.append(o)
            for k in ("@graph", "itemListElement", "item", "mainEntity"):
                if k in o:
                    walk(o[k])

    for block in LD_RE.findall(page_html or ""):
        try:
            walk(json.loads(block.strip(), strict=False))
        except ValueError:
            continue
    return found


def _s(v):
    if isinstance(v, dict):
        v = v.get("name") or v.get("value")
    v = " ".join(str(v).split()) if v not in (None, "") else ""
    return v or None


def _place(loc):
    if isinstance(loc, list):
        got = [p for p in (_place(x) for x in loc) if p]
        return "; ".join(dict.fromkeys(got)) or None
    if not isinstance(loc, dict):
        return _s(loc)
    a = loc.get("address") or {}
    if isinstance(a, str):
        return _s(a)
    region = re.sub(r",\s*CA$", "", _s(a.get("addressRegion")) or "")      # ATB: "AB,CA" (Alberta, Canada)
    town = _s(a.get("addressLocality"))
    if town == region == "Canada":                   # Food Banks Canada's remote jobs; "Quebec, Quebec" stays, that is the city
        return "Canada"
    return ", ".join(x for x in (town, _s(region)) if x) or _s(loc.get("name"))


def _salary(bs):
    if not isinstance(bs, dict):
        return _s(bs)
    v = bs.get("value") if isinstance(bs.get("value"), dict) else {"value": bs.get("value")}
    lo, hi, one = v.get("minValue"), v.get("maxValue"), v.get("value")
    unit = str(v.get("unitText") or bs.get("unitText") or "").lower()
    per = {"hour": "per hour", "year": "per year", "month": "per month", "week": "per week", "day": "per day",
           "hourly": "per hour", "yearly": "per year", "annually": "per year", "annual": "per year", "monthly": "per month",
           "weekly": "per week", "daily": "per day"}.get(unit, "")
    cur = bs.get("currency") or ""
    # a number written as text: "18.50" (Enterprise Mobility); "0" and "TBD" stay as they are
    number = lambda x: float(x) if isinstance(x, str) and re.fullmatch(r"[1-9]\d*(?:\.\d+)?", x.strip()) else x   # noqa: E731
    money = lambda x: f"${number(x):,.2f}".replace(".00", "") if isinstance(number(x), (int, float)) else str(x)
    if lo not in (None, "") and hi not in (None, ""):
        txt = f"{money(lo)} to {money(hi)}"
    elif one not in (None, "", {}):
        txt = money(one)
    else:
        return None
    if not re.search(r"\d", txt):        # Lightspeed: "TBD"
        return None
    return " ".join(x for x in (txt, cur if cur and cur != "CAD" else "", per) if x)


def _date(v):
    m = re.match(r"(\d{4})-(\d{1,2})-(\d{1,2})(?!\d)", str(v or ""))      # Interior Health writes 2026-12-1
    return f"{m[1]}-{int(m[2]):02d}-{int(m[3]):02d}" if m else None


def _automatic(posted, until, days) -> bool:
    """True when `until` is exactly `days` days after `posted`, to the second: a date no person chose."""
    if days == "always":
        return True
    try:
        return bool(days) and datetime.fromisoformat(until) - datetime.fromisoformat(posted) == timedelta(days=days)
    except (TypeError, ValueError):
        return False


def parse_job_page(page_html: str, text_selector: "str | None" = None, automatic_deadline_days=None) -> dict:
    """The job's fields from its JobPosting data. Raises ParseError when the page has none (reported as a retrieval
    problem, never treated as 'the job closed')."""
    posts = [p for p in find_postings(page_html) if _s(p.get("title"))]
    if not posts:
        raise ParseError("no job data (JobPosting) on the page")
    j = posts[0]
    text = html_to_text(j.get("description") or "")
    if re.search(r"<(?:div|p|br|strong|li)\b[^>]*>", text):       # applytojobs.ca writes the text's own HTML twice encoded
        text = html_to_text(text)
    for k in ("qualifications", "responsibilities", "educationRequirements", "experienceRequirements"):
        extra = j.get(k)
        if isinstance(extra, str) and extra.strip() and html_to_text(extra)[:80] not in text:
            text += "\n" + html_to_text(extra)
    if text_selector:
        shown = "\n".join(html_to_text(str(b)) for b in BeautifulSoup(page_html, "html.parser").select(text_selector)).strip()
        text = shown if len(shown) > len(text) else text
    ident = j.get("identifier") or j.get("identifer")            # misspelled by Interior Health
    org = j.get("hiringOrganization")
    emp = j.get("employmentType")
    until = None if _automatic(j.get("datePosted"), j.get("validThrough"), automatic_deadline_days) else j.get("validThrough")
    number = _s(ident.get("value") if isinstance(ident, dict) else ident)
    return {
        "source_job_id": None if re.match(r"https?://", number or "") else number,      # WP Job Manager gives an address, not a number
        "title": _s(j.get("title")),
        "category": _s(j.get("occupationalCategory") if isinstance(j.get("occupationalCategory"), str) else None),
        "employment_status": (", ".join(str(e).replace("_", " ").title() for e in emp if _s(e)) or None) if isinstance(emp, list)
        else (_s(emp).replace("_", " ").title() if _s(emp) else None),
        "department": _s(org.get("department")) if isinstance(org, dict) and org.get("department") else None,
        "classification": None,
        "location": _place(j.get("jobLocation")) or ("Remote" if j.get("jobLocationType") == "TELECOMMUTE" else None),
        "salary_text": _salary(j.get("baseSalary")),
        "posted_date": _date(j.get("datePosted")),
        "closing_date": _date(until),
        "closing_date_text": _s(until),
        "application_url": _s(j.get("url")),
        "text": text.strip()[:MAX_CHARS] or None,
    }


# ------------------------------------------------------------------ the fetch step
def list_jobs(source, fetch_fn, robots_fn):
    """[(url, lastmod or None)] of the job pages, and the bytes the list came from. Raises FetchError / ParseError."""
    job_path = source.get("job_path") or "/job"
    base = source["url"]
    if source.get("sitemap_url"):
        todo, pages, bodies = [source["sitemap_url"], *source.get("more_sitemaps", [])], [], []
        for _ in range(MAX_SITEMAPS + 1):
            if not todo:
                break
            sm_url = todo.pop(0)
            if not robots_fn(sm_url):
                raise FetchError(f"robots.txt does not allow fetching {sm_url}")
            sm = fetch_fn(sm_url)
            bodies.append(sm.body)
            got, children = parse_sitemap(sm.body.decode("utf-8", errors="replace"))
            pages += got
            todo += [c for c in children if same_site(c, sm_url)]
        rows, seen = [], set()
        for u, lastmod in pages:
            if source.get("old_host"):
                u = u.replace(f"://{source['old_host']}/", f"://{urlsplit(base).netloc}/", 1)
            cu = canonical(ascii_url(u))
            if cu not in seen and is_job_url(cu, job_path, base):
                seen.add(cu)
                if not source.get("job_pattern") or re.search(source["job_pattern"], cu, re.I):
                    rows.append((cu, lastmod))
        return rows, b"".join(bodies)
    if not robots_fn(base):
        raise FetchError(f"robots.txt does not allow fetching {base}")
    page = fetch_fn(base, expect="html")
    html = page.body.decode("utf-8", errors="replace")
    if source.get("list_selector"):
        html = "".join(x.decode(formatter=None) for x in BeautifulSoup(html, "html.parser").select(source["list_selector"]))
    if source.get("links_in_data"):
        html = "".join(f'<a href="{m[1]}">' for m in re.finditer(source["links_in_data"], html))
    links = job_links(html, page.final_url or base, job_path, source.get("job_host"))
    if source.get("job_pattern"):
        links = [u for u in links if re.search(source["job_pattern"], u, re.I)]
    return [(u, None) for u in links], page.body


def _add_shown(job: dict, page_html: str, source: dict) -> None:
    """Pay and store as the page shows them, for a site that leaves them out of its job data."""
    if source.get("salary_pattern") and not job["salary_text"]:
        m = re.search(source["salary_pattern"], job["text"] or "")
        job["salary_text"] = " ".join(g for g in m.groups() if g) if m else None
    if source.get("department_selector") and not job["department"]:
        el = BeautifulSoup(page_html, "html.parser").select_one(source["department_selector"])
        job["department"] = _s(el.get("alt") or el.get_text(" ")) if el else None


def linked_posting(page_html: str, url: str) -> "str | None":
    """The address of the first PDF the posting's own text links to, on the employer's site."""
    text = next(p.get("description") for p in find_postings(page_html) if _s(p.get("title"))) or ""
    links = (canonical(absolute(url, a["href"].strip())) for a in BeautifulSoup(text, "html.parser").find_all("a", href=True))
    return next((u for u in links if urlsplit(u).path.lower().endswith(".pdf") and same_site(u, url)), None)


def _add_document(job: dict, page_html: str, url: str, fetch_fn, robots_fn, wait) -> None:
    """The full posting below its summary ("linked_posting"). A scan or a Word file has no text to add: the summary stays."""
    doc = linked_posting(page_html, url)
    if not doc or not robots_fn(doc):
        return
    wait()
    try:
        text, _ = pdf_to_text(fetch_fn(doc, expect="pdf").body)
    except PdfError:
        return
    except FetchError as e:
        if "expected a PDF" in str(e):
            return
        raise                                     # a failed download: the job is tried again in the next run
    if text:
        job["text"] = f"{job['text'] or ''}\n\n{text}".strip()[:MAX_CHARS]


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots,
                 sleep=time.sleep, limit=None, delay=1.0):
    from ..run import RunResult      # imported here to avoid a circular import
    out_dir = Path(out_root) / "raw" / source["id"]
    out_file = out_dir / "postings.json"
    existing = read_json(out_file, default=None) or {}
    old = {p["canonical_url"]: p for p in existing.get("postings", [])}
    kept_msg = f"Kept {len(old)} existing postings unchanged."
    delay = max(float(delay), float(source.get("crawl_delay", 0)))
    try:
        entries, listing_body = list_jobs(source, fetch_fn, robots_fn)
    except FetchError as e:
        kind = "blocked_by_robots" if "robots.txt" in str(e) else "fetch_failed"
        return RunResult(kind, f"{e}. {kept_msg}")
    except ParseError as e:
        return RunResult("parse_failed", f"{e}. {kept_msg}")
    if not entries:
        return RunResult("no_postings_found", "No job pages were found. Not treating that as 'all closed'. " + kept_msg)
    max_jobs = int(source.get("max_jobs", MAX_JOBS))
    if len(entries) > max_jobs:
        return RunResult("parse_failed", f"{len(entries)} job pages found, more than the safety limit of {max_jobs}: "
                                         f'"job_path" may match more than job pages. Nothing was changed. {kept_msg}')
    now, records, fetched_n = utcnow(), {}, 0
    # Some sitemaps (Walmart Canada's) give every job the time the sitemap was made, so their times say nothing about a
    # job changing: "sitemap_lastmod_unreliable" reads a job page again only after refresh_hours instead.
    stamp_all = bool(source.get("sitemap_lastmod_unreliable"))
    refresh = float(source.get("refresh_hours", 24))
    listed = {u for u, _ in entries}

    def up_to_date(prior, lastmod):
        return prior.get("structured") and not prior.get("retrieval_error") and \
            (lastmod is None and source.get("sitemap_url") is None and prior.get("document_fetched_at", "")[:10] == now[:10]
             or (lastmod is not None and prior.get("sitemap_lastmod") == lastmod)
             or (stamp_all and _hours_since(prior.get("document_fetched_at"), now) < refresh))
    entries = entries[:limit] if limit else entries
    waiting = set()                                # job pages left for the next run
    if source.get("max_pages_per_run"):
        due = [u for u, lastmod in entries if not up_to_date(old.get(u, {}), lastmod)]
        due.sort(key=lambda u: old.get(u, {}).get("document_fetched_at") or "")       # never read, then the oldest
        waiting = set(due[int(source["max_pages_per_run"]):])
    for url, lastmod in entries:
        prior = old.get(url, {})
        rec = {
            "canonical_url": url, "source_job_id": prior.get("source_job_id"), "title": prior.get("title") or url,
            "section": prior.get("section"), "company": source["company"], "posting_url": url,
            "listing_url": source["url"], "application_url": prior.get("application_url"),
            "first_seen": prior.get("first_seen", now), "last_seen": now, "listed_now": True,
            "document_text": prior.get("document_text"), "document_sha256": prior.get("document_sha256"),
            "document_pages": None, "document_fetched_at": prior.get("document_fetched_at"),
            "retrieval_error": None, "sitemap_lastmod": prior.get("sitemap_lastmod"), "structured": prior.get("structured"),
        }
        if url in waiting:
            rec["retrieval_error"] = prior.get("retrieval_error")
            if not rec.get("structured"):
                continue
        elif not up_to_date(prior, lastmod):
            page = None
            try:
                if not robots_fn(url):
                    raise FetchError("blocked by robots.txt")
                if fetched_n or source.get("crawl_delay"):      # the list was a request too
                    sleep(delay)
                fetched_n += 1
                page = fetch_fn(url, expect="html")
                html = page.body.decode("utf-8", errors="replace")
                job = parse_job_page(html, source.get("text_selector"), source.get("automatic_deadline_days"))
                _add_shown(job, html, source)
                if source.get("linked_posting"):
                    _add_document(job, html, url, fetch_fn, robots_fn, lambda: sleep(delay))
                text = job.pop("text")
                if source.get("skip_text") and re.search(source["skip_text"], text or ""):      # not for the public: a saved copy goes too
                    old.pop(url, None)
                    continue
                rec.update(source_job_id=job["source_job_id"], title=job["title"], section=job["category"],
                           application_url=job["application_url"] or url, document_text=text,
                           document_fetched_at=page.fetched_at, sitemap_lastmod=lastmod, structured=job,
                           document_sha256=hashlib.sha256(text.encode("utf-8")).hexdigest() if text else None)
            except FetchError as e:
                if e.status in (404, 410) and not prior:
                    continue                      # gone before it was ever read: nothing worth a record
                rec["retrieval_error"] = str(e)   # the previous data, if any, is kept above
            except ParseError as e:
                rec["retrieval_error"] = str(e)
                if page is not None:
                    name = re.sub(r"[^A-Za-z0-9_-]+", "_", urlsplit(url).path)[-80:] or "page"
                    write_bytes_atomic(out_dir / "failed" / f"{name}.html", page.body)   # evidence to inspect
            if not rec.get("structured"):
                if not prior:
                    continue                      # never read: no title, nothing to show
        if source.get("employment_type_unreliable") and rec.get("structured"):
            rec["structured"] = dict(rec["structured"], employment_status=None)      # also for jobs saved before
        st = rec.get("structured") or {}
        if st.get("department") in source.get("department_names", {}):
            rec["structured"] = dict(st, department=source["department_names"][st["department"]])
        records[url] = rec
    kept = []
    for u, prior in old.items():
        if u not in records:
            prior = dict(prior)
            if u not in listed:
                prior["listed_now"] = False       # no longer listed: kept, not deleted
            kept.append(prior)
    postings = list(records.values()) + kept
    if not any(p.get("structured") for p in postings):
        return RunResult("parse_failed", f"{len(entries)} job pages found but none had readable job data "
                                         f"(JobPosting). {kept_msg}")
    write_json_atomic(out_file, {"source_id": source["id"], "company": source["company"], "listing_url": source["url"],
                                 "retrieved_at": now, "listing_sha256": hashlib.sha256(listing_body).hexdigest(),
                                 "postings": postings})
    errors = sum(1 for p in records.values() if p["retrieval_error"])
    later = f" {len(waiting)} job pages wait for the next run (max_pages_per_run)." if waiting else ""
    return RunResult("ok", f"{len(records)} postings processed ({fetched_n} pages downloaded), {errors} with retrieval "
                           f"problems, {sum(1 for p in postings if not p['listed_now'])} no longer listed.{later}", postings)
