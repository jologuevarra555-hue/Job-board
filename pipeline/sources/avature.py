"""Avature careers sites: National Bank of Canada (emplois.bnc.ca), checked 2026-12-21; Lululemon (careers.lululemon.com)
and EA (jobs.ea.com), checked 2026-12-22.

 * the job list: sources.json "url" (https://emplois.bnc.ca/en_CA/careers/SearchJobs) + ?jobRecordsPerPage=20&jobOffset=<n>,
   plain HTML: a table.table--jobs with one row per job (a link .../careers/JobDetail/<slug>/<number>, the place
   "Montreal, Quebec" and the attendance "Hybrid"), and "1-20 of 334" above it;
 * one job: .../careers/JobDetail/<slug>/<number>, plain HTML; its fields are .article__content__view__field blocks
   ("Job number", "Category", "Type of Contract", "Full Time / Part Time?", "Location(s): ...", then the posting text).
Lululemon and EA show the list as blocks (article.article--result) instead of a table, with places written "Canada · Ontario ·
Toronto" or "Vancouver, British Columbia, Canada". They hire all over the world, so sources.json gives "canada_only": true
(only jobs whose place in the list names Canada are opened), and can give the site's own filter, "search": {"1173": "15150"}
(Lululemon's Location = Canada), and "per_page" where the site shows fewer jobs a page than 20.
Siemens (jobs.siemens.com, checked 2026-12-22) lists what a search for the word "Canada" finds, six jobs a page, with its own names
for the page ("page_names": ["folderRecordsPerPage", "folderOffset"]), and says "Multiple Locations" for many jobs. With
"places_on_page": true the list of places on each job's own page decides: only Canadian ones are shown, and a job without one is
remembered (elsewhere.json) and not opened again.
A job whose place names a US state or country outside Canada is left out (jobvite.where). A closing date is read from the
posting text when the employer writes one. robots.txt is honoured (it forbids addresses with "qtvc=", never used here).
No HTTP happens in the parse functions."""
import re
import time

from bs4 import BeautifulSoup

from ..abroad import abroad as is_abroad
from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import html_to_text
from . import listed_jobs
from .jobvite import where
from .listed_jobs import ParseError
from .sf_rmk import CLOSING, parse_date

PER_PAGE = 20
MAX_PAGES = 60
MAX_JOBS = 1200


def _clean(s) -> str:
    return " ".join((s or "").split())


def page_url(source, offset: int) -> str:
    chosen = "".join(f"{k}={v}&" for k, v in (source.get("search") or {}).items())
    size, start = source.get("page_names") or ("jobRecordsPerPage", "jobOffset")
    return f"{source['url'].rstrip('/')}/?{chosen}{size}={source.get('per_page', PER_PAGE)}&{start}={offset}"


def places_on_page(html: str) -> list:
    """Siemens: ["Toronto - Ontario - Canada", ...], or ["Canada"] under "Any Siemens location in"."""
    soup = BeautifulSoup(html, "html.parser")
    named = [_clean(li.get_text(" ")) for li in soup.select(".tf_locations .list--locations li")]
    if named:
        return named
    # Omterra (Siemens Energy until 2026): country, province and town one after another, the town with a number: "Montreal2"
    said = [_clean(d.get_text(" ")) for d in soup.select(".article__content__view__field.posting-location")]
    here = [[re.sub(r"\s*\d+$", "", v) for v in reversed(said[i + 1:i + 3]) if v != "Canada"] + ["Canada"]
            for i, v in enumerate(said) if v == "Canada"]
    return [" - ".join(p) for p in here] or said[:1]


def place(text: str) -> "str | None":
    """"Canada · Ontario · Toronto" -> "Toronto, Ontario, Canada"; other places stay as they are."""
    parts = [p.strip() for p in _clean(text).split("·")]
    return ", ".join(reversed([p for p in parts if p])) if len(parts) > 1 else _clean(text) or None


def _blocks(soup) -> list:
    """The rows of a list shown as blocks (west-central Montreal's health network draws each as a <details>, not an <article>)."""
    rows = []
    for art in soup.select(".article--result"):
        a = art.select_one('a[href*="/JobDetail/"], a[href*="/FolderDetail/"]')                  # Rosewood: FolderDetail
        m = re.search(r"/(?:Job|Folder)Detail/(?:[^/?#]+/)?(\d+)", a["href"]) if a is not None else None
        if not m:
            continue
        where = art.select_one(".list-item-location") or next((x for x in art.select(".article__header__text__subtitle span")
                                                               if not re.match(r"(?:Job ID|Posted)\b", _clean(x.get_text(" ")))), None)      # CBRE
        rows.append({"url": a["href"].split("?")[0], "job_id": m.group(1), "title": _clean(a.get_text(" ")),
                     "location": place(where.get_text(" ").replace(" ,", ",")) if where is not None else None})
    return [r for r in rows if r["title"]]


def parse_list(html: str) -> tuple:
    """([row, ...], stated total or None)."""
    soup = BeautifulSoup(html, "html.parser")
    m = re.search(r"\bof\s+(\d[\d,]*)\b(?! results?)|\b(\d[\d,]*) results?\b", _clean(soup.get_text(" ")))
    total = int((m.group(1) or m.group(2)).replace(",", "")) if m else None
    table = soup.select_one("table.table--jobs")
    if table is None:
        if blocks := _blocks(soup):
            return blocks, total
        if re.search(r"\bno (?:results|jobs)\b", _clean(soup.get_text(" ")), re.I):
            return [], 0
        raise ParseError("the job list (table--jobs) was not found: the site layout may have changed")
    rows = []
    for tr in table.select("tr"):
        a = tr.select_one('a[href*="/JobDetail/"]')
        if a is None:
            continue
        m = re.search(r"/JobDetail/[^/]+/(\d+)", a["href"])
        if not m:
            continue
        cells = [_clean(c.get_text(" ")) for c in tr.find_all(["td", "th"])]
        # A posting written only in French has an empty link on the English list; its address still names it.
        title = _clean(a.get_text(" ")) or _clean(re.sub(r"[-_]+", " ", re.search(r"/JobDetail/([^/]+)/", a["href"])
                                                                         .group(1)))
        rows.append({"url": a["href"].split("?")[0], "job_id": m.group(1), "title": title,
                     "location": cells[1] if len(cells) > 1 else None})
    return rows, total


def _parse_details(soup) -> dict:
    """A job page made of blocks (Lululemon): facts written "City: Toronto", then the posting text."""
    labels, parts = {}, []
    for art in soup.select("article.article--details"):
        facts = art.select('[data-map="item-title"]')
        for f in facts:
            val = f.find_next_sibling()
            if val is not None:
                labels[_clean(f.get_text(" ")).rstrip(" :").lower()] = _clean(val.get_text(" "))
        if not facts:
            parts.append(html_to_text(str(art)) or "")
    text = "\n".join(p for p in parts if p)
    m = CLOSING.search(text)
    return {k: v for k, v in {
        "text": text, "employment_status": labels.get("time type"), "category": labels.get("business unit"),
        "closing_date": parse_date(m.group(1)) if m else None, "closing_date_text": m.group(0).strip() if m else None}.items() if v}


def parse_job(html: str, job_id: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    fields = soup.select(".article__content__view__field")
    if not fields and soup.select("article.article--details"):
        return _parse_details(soup)
    if not fields:
        raise ParseError("job details not found in the page: the site layout may have changed")
    labels, parts = {}, []
    for f in fields:
        lab = f.select_one(".article__content__view__field__label")
        val = f.select_one(".article__content__view__field__value") or f
        if lab is not None:
            labels[_clean(lab.get_text(" ")).lower()] = _clean(val.get_text(" "))
        text = html_to_text(str(f))
        if text:
            parts.append(text)
    if labels.get("job number") and labels["job number"] != job_id:
        raise ParseError(f"the page is for job {labels['job number']}, not {job_id}")
    text = "\n".join(parts)
    m = CLOSING.search(text)
    h2 = soup.select_one("h2.title--11")
    out = {"title": _clean(h2.get_text(" ")) if h2 else None, "text": text or None, "category": labels.get("category"),
           "employment_status": ", ".join(x for x in (labels.get("type of contract"),
                                                      labels.get("full time / part time?")) if x) or None}
    loc = re.search(r"Location\(s\):\s*([^\n]+)", text)
    if loc:
        out["work_address"] = loc.group(1).strip()
    elif labels.get("province/city"):
        out["location"] = labels["province/city"]
    if m:
        out["closing_date"], out["closing_date_text"] = parse_date(m.group(1)), m.group(0).strip()
    return {k: v for k, v in out.items() if v}


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, limit=None,
                 delay=1.0):
    from ..run import RunResult      # imported here to avoid a circular import
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, float(source.get("crawl_delay", 1))))
    rows, seen, total, complete, sha = [], set(), None, True, None
    try:
        for n in range(MAX_PAGES):
            got = get(page_url(source, n * int(source.get("per_page", PER_PAGE))), expect="html")
            sha = sha or got.sha256
            page, stated = parse_list(got.body.decode("utf-8", errors="replace"))
            total = total if total is not None else stated
            new = [r for r in page if r["job_id"] not in seen]
            seen.update(r["job_id"] for r in new)
            rows += new
            if not new or (total is not None and len(rows) >= total):
                break
    except FetchError as e:
        if not rows:
            kind = "blocked_by_robots" if "robots.txt" in str(e) else "fetch_failed"
            return RunResult(kind, f"{e}. Saved postings were kept unchanged.")
        complete = False                       # a later page failed: keep what was read, mark nothing closed
    except ParseError as e:
        return RunResult("parse_failed", f"{e}. Saved postings were kept unchanged.")
    if not rows:
        return RunResult("no_postings_found", "The job list shows no jobs. Not treating that as 'all closed'. "
                                              "Saved postings were kept unchanged.")
    if len(rows) > MAX_JOBS:
        return RunResult("parse_failed", f"{len(rows)} jobs listed, more than the safety limit of {MAX_JOBS}. "
                                         "Saved postings were kept unchanged.")
    if total is not None and len(rows) < total:
        complete = False
    if source.get("places_on_page"):
        kept = [r for r in rows if not is_abroad(r["location"])]
    elif source.get("canada_only"):
        kept = [dict(r, location=re.sub(r",? *Canada$", "", r["location"]) or "Canada") for r in rows
                if re.search(r"\bCanada\b", r["location"] or "")]
        if not kept:
            return RunResult("no_postings_found", f"None of the {len(rows)} jobs listed names Canada. Not treating that as 'all "
                                                  "closed'. Saved postings were kept unchanged.")
    else:
        kept = [r for r in rows if where(r["location"] or "") != "abroad"]
    abroad = len(rows) - len(kept)

    def read(row):
        html = get(row["url"], expect="html").body.decode("utf-8", errors="replace")
        job = parse_job(html, row["job_id"])
        if source.get("places_on_page"):
            places = places_on_page(html)
            here = [", ".join(p.split(" - ")[:-1]) or "Canada" for p in places if p.split(" - ")[-1] == "Canada"]
            if not places:
                raise ParseError("the job page names no place: the site layout may have changed")
            if not here:
                raise listed_jobs.Elsewhere(list(dict.fromkeys(p.split(" - ")[-1] for p in places)))
            job["location"] = "; ".join(here)
        if re.search(r"possible locations", row.get("location") or "", re.I) and job.get("work_address"):
            job["location"] = job["work_address"]      # "3 possible locations": the page names them
        return job

    note = f"{abroad} job(s) outside Canada left out." if abroad else ""
    if not complete:
        note = (note + f" The list showed {len(rows)} of the {total} jobs it states.").strip()
    if source.get("places_on_page"):
        return listed_jobs.save_in_countries(source, out_root, kept, read=read, wanted=["Canada"], listing_sha=sha,
                                             complete=complete, limit=limit, parse_errors=(ParseError,), note=note)
    return listed_jobs.save(source, out_root, kept, read=read, listing_sha=sha, complete=complete, limit=limit,
                            parse_errors=(ParseError,), note=note)
