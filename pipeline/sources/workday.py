"""Workday careers sites (<tenant>.wd<N>.myworkdayjobs.com/<site>): TD, CIBC, Canadian Tire, Enbridge, NAIT, McGill, ...

A Workday careers page is built in the browser from Workday's public job data, which this reads directly, read-only, the
same requests the page makes:
 * the job list: POST https://<host>/wday/cxs/<tenant>/<site>/jobs  {"limit": 20, "offset": n, "searchText": ""}
   (plus "appliedFacets" when sources.json gives "applied_facets", such as Canada only for a worldwide employer)
   -> {"total": 123, "jobPostings": [{"title", "externalPath": "/job/<place>/<slug>_<req id>", "locationsText", ...}]}
 * one job: GET https://<host>/wday/cxs/<tenant>/<site><externalPath>
   -> {"jobPostingInfo": {"title", "jobDescription" (HTML), "location", "timeType", "startDate", "endDate", ...}}
The job's own page is https://<host>/<site><externalPath>. sources.json gives "host", "tenant" and "site" (the parts of
the careers address the employer's own website links to). Nothing is applied to and nothing is signed in to.
robots.txt is honoured for every address. No HTTP happens in the parse functions."""
import functools
import hashlib
import json
import re
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request

from ..abroad import abroad, names_canada
from .. import own_scraper
from ..fetch import UA, FetchError, Fetched, fetch as default_fetch, robots_allows as default_robots, utcnow, wait_after
from ..htmltext import html_to_text
from ..locations import resolve
from ..public_web import urlopen
from . import listed_jobs
from .listed_jobs import ParseError

PAGE = 20                 # Workday answers at most 20 jobs per request
MAX_JOBS = 5000
ANSWERS = (400, 422)      # Workday did read the question and does not accept it: no refusal, and asking again does not help
GIVE_UP_AFTER_429 = 3     # job pages refused in a row with "too many requests" before the rest waits for the next run
SOURCE_BUDGET = 15 * 60   # seconds of job-page reading per employer per run; the rest waits for the next run


class NoneInCanada(Exception):
    pass


def api_base(source):
    return f"https://{source['host']}/wday/cxs/{source['tenant']}/{source['site']}"


def post_json(url, payload, *, timeout=30, retries=3, backoff=2.0) -> Fetched:
    """Workday's job search. If Workday refuses or fails even after the retries, the Scrapling backup sends the same
    question once more (scrapling_fetch.backup_fetch; only while collection runs as a program)."""
    if own_scraper.on():
        return own_scraper.fetch(url, payload=payload, retries=retries, backoff=backoff, max_bytes=5_000_000)
    try:
        return _post_direct(url, payload, timeout=timeout, retries=retries, backoff=backoff)
    except FetchError as e:
        from .. import scrapling_fetch
        if not (scrapling_fetch.backup_on() and scrapling_fetch.worth_backing_up(e)):
            raise
        try:
            return scrapling_fetch.backup_fetch(url, payload=payload, max_bytes=5_000_000)
        except FetchError as b:
            if b.status in ANSWERS:          # the question itself is wrong. "Too many requests" hid that until 2026-12-29 (Semtech)
                raise FetchError(f"{url}: HTTP {b.status} (answer to the Scrapling backup)", status=b.status) from e
            raise FetchError(f"{e}; {b}", status=e.status) from e


def _post_direct(url, payload, *, timeout, retries, backoff) -> Fetched:
    body = json.dumps(payload).encode()
    for attempt in range(retries + 1):
        try:
            req = Request(url, data=body, method="POST",
                          headers={"User-Agent": UA, "Content-Type": "application/json", "Accept": "application/json"})
            with urlopen(req, timeout=timeout) as r:
                data = r.read(5_000_001)
                return Fetched(url, r.geturl(), r.status, r.headers.get_content_type(), data,
                               hashlib.sha256(data).hexdigest(), utcnow())
        except HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and attempt < retries:
                time.sleep(wait_after(e, backoff, attempt))
                continue
            raise FetchError(f"{url}: HTTP {e.code}", status=e.code) from e
        except (URLError, TimeoutError, ConnectionError) as e:
            if attempt < retries:
                time.sleep(backoff * (attempt + 1))
                continue
            raise FetchError(f"{url}: {e}") from e
    raise FetchError(f"{url}: gave up")  # pragma: no cover


def page_base(source) -> str:
    """Where visitors open the jobs. Some employers use Workday's shared address instead of one of their own:
    https://wd10.myworkdaysite.com/recruiting/<tenant>/<site> (Burlington, Leduc); the job data's address is the same."""
    if source["host"].endswith(".myworkdaysite.com"):
        return f"https://{source['host']}/recruiting/{source['tenant']}/{source['site']}"
    return f"https://{source['host']}/{source['site']}"


def _s(v):
    v = " ".join(str(v).split()) if v not in (None, "") else ""
    return v or None


def _json(body: bytes, what: str) -> dict:
    try:
        d = json.loads(body.decode("utf-8", errors="replace"))
        if not isinstance(d, dict):
            raise TypeError("not an object")
        return d
    except (ValueError, TypeError) as e:
        raise ParseError(f"the Workday {what} is not readable data ({e}): Workday's format may have changed") from e


def parse_list(body: bytes, page_url) -> tuple:
    """(rows, total jobs the site states)."""
    d = _json(body, "job list")
    if "jobPostings" not in d:
        raise ParseError("the Workday job list has no jobPostings: Workday's format may have changed")
    rows = []
    for j in d.get("jobPostings") or []:
        path, title = _s(j.get("externalPath")), _s(j.get("title"))
        if not path or not title or not path.startswith("/"):
            continue
        req = _s(next((b for b in j.get("bulletFields") or [] if isinstance(b, str)), None))
        place = _s(j.get("locationsText"))
        if not place and req and not re.search(r"\d", req) and resolve("", req, "")[0]:
            place, req = req, None          # Michael Kors, Thomson Reuters: the place stands where others have the job's number
        rows.append({"url": page_url(path), "job_id": req or path.rsplit("_", 1)[-1], "path": path, "title": title,
                     "location": place})
    return rows, d.get("total")


def parse_detail(body: bytes) -> dict:
    d = _json(body, "job details").get("jobPostingInfo")
    if not isinstance(d, dict):
        raise ParseError("Workday answered with no details for this job (it may have just closed)")
    end = (_s(d.get("endDate")) or "")[:10] or None
    locs = [_s(d.get("location"))] + [_s(x) for x in d.get("additionalLocations") or []]
    locs = [x for x in locs if x]
    info = [f"{k}: {v}" for k, v in (("Job type", _s(d.get("timeType"))), ("Workplace", _s(d.get("remoteType"))),
                                     ("Requisition", _s(d.get("jobReqId")))) if v]
    text = html_to_text(d.get("jobDescription") or "")
    return {
        "title": _s(d.get("title")),
        "employment_status": _s(d.get("timeType")),
        "location": "; ".join(locs) or None,
        "posted_date": (_s(d.get("startDate")) or "")[:10] or None,
        "closing_date": end,
        "closing_date_text": f"Posting ends {end}" if end else None,
        "text": "\n".join(info + ([text] if text else [])) or None,
    }


def filter_names(body: bytes) -> dict:
    """{a filter value's id: the names this site gives its filter}, from the filter boxes ("facets") in a job list answer.
    The id of Canada is the same at every employer, the name of the Country box is not (locationCountry, Location_Country,
    Country), and some sites answer an unknown name with every job they have (Nike, 2026-12-22)."""
    names = {}

    def walk(node, name=None):
        if isinstance(node, list):
            for x in node:
                walk(x, name)
        elif isinstance(node, dict):
            name = node.get("facetParameter") or name
            if name and isinstance(node.get("id"), str):
                names.setdefault(node["id"], []).append(name)
            for v in node.values():
                if isinstance(v, (dict, list)):
                    walk(v, name)
    walk(_json(body, "job list").get("facets"))
    return names


def chosen(body: bytes, patterns: dict) -> dict:
    """The filter values whose name fits: {"locations": "^Canada - "} -> {"locations": [<ids of every such place>]}, for a site
    without a Country box (Signet, Onterris). Read from the site each time, so a new shop is never missed."""
    out = {}

    def walk(node, name=None):
        if isinstance(node, list):
            for x in node:
                walk(x, name)
        elif isinstance(node, dict):
            name = node.get("facetParameter") or name
            if name in patterns and isinstance(node.get("id"), str) and re.search(patterns[name], node.get("descriptor") or ""):
                out.setdefault(name, []).append(node["id"])
            for v in node.values():
                if isinstance(v, (dict, list)):
                    walk(v, name)
    walk(_json(body, "job list").get("facets"))
    return out


def canadian_places(body: bytes) -> tuple:
    """({filter name: ids}, whether every place is clearly abroad), for a site without a Country box (Canopy Growth, 2026-12-28): the
    places in its own location box that name Canada by themselves. Only one box is used, because Workday joins boxes with AND."""
    boxes = {}

    def walk(node, name=None):
        for x in node if isinstance(node, list) else []:
            if isinstance(x, dict):
                box = x.get("facetParameter") or name
                if isinstance(x.get("id"), str) and x.get("descriptor") and re.search("location|country", box or "", re.I):
                    boxes.setdefault(box, []).append((x["id"], str(x["descriptor"])))
                walk(x.get("values"), box)
    walk(_json(body, "job list").get("facets"))
    here = {box: [i for i, place in values if names_canada(place)] for box, values in boxes.items()}
    here = {box: ids for box, ids in here.items() if ids}
    if here:
        best = "locations" if "locations" in here else max(here, key=lambda box: len(here[box]))
        return {best: here[best]}, False
    return {}, bool(boxes) and all(abroad(place) for values in boxes.values() for _, place in values)


def named(facets: dict, names: dict) -> dict:
    """The same filter values under the names the site itself gives them; a value the site does not show keeps its name."""
    out = {}
    for name, ids in facets.items():
        for i in ids:
            known = names.get(i, [name])
            out.setdefault(name if name in known else known[0], []).append(i)
    return out


SLOW_LIST_PAGES = 5      # list pages a "slow" employer reads per run besides the first (newest jobs)
# The owner's computer reads each employer some 8 times a day instead of every hour, from an address that Workday trusts more: it takes
# more each time (2026-12-30), and the whole list since 2026-12-31. Jobs are only closed after a reading of the whole list, so with a slice of
# 320 not one job of TD, CIBC, BMO and six others had ever been closed. It still pauses between pages and stops at the first refusal.
OWN_SCRAPER = {"list_pages_per_run": 250, "max_pages_per_run": 30}


def list_offsets(source, now, total):
    """Which list pages to ask for. Normally every page from the start. For an employer marked "slow" (Workday servers
    that refuse GitHub's computers after a few requests): the first page (the newest jobs, and the total), then a few
    pages from a starting point that moves on every hour, so over many short runs the whole list is covered."""
    if not source.get("slow"):
        yield from range(0, MAX_JOBS, PAGE)
        return
    yield 0
    n = total()
    if not n or n <= PAGE:
        return
    pages = (n + PAGE - 1) // PAGE - 1                # pages after the first
    per = int(source.get("list_pages_per_run", SLOW_LIST_PAGES))
    start = (int(now() // 3600) * per) % pages
    for i in range(min(per, pages)):
        yield PAGE * (1 + (start + i) % pages)


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep,
                 limit=None, delay=1.0, post_fn=post_json, clock=time.monotonic, now=time.time):
    from .. import own_scraper
    from ..run import RunResult
    base = api_base(source)
    page_url = lambda path: page_base(source) + path   # noqa: E731
    delay = max(delay, float(source.get("crawl_delay", 2)))      # Workday is shared by many employers: go gently
    slow = bool(source.get("slow"))
    if slow and own_scraper.on():
        source = {**source, **OWN_SCRAPER}
    # With the backup at hand, a refused question goes there at once. Waiting 15 + 30 + 45 seconds first hardly ever helped and took
    # three quarters of the wd3 lane's time (2026-12-28). The pauses between pages stay; cli.py rests between employers.
    from .. import scrapling_fetch
    at_once = scrapling_fetch.backup_on()
    if at_once and robots_fn is default_robots:
        robots_fn = functools.partial(default_robots, retries=0)
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, delay)
    try:
        if not robots_fn(base + "/jobs"):
            return RunResult("blocked_by_robots", f"robots.txt does not allow reading {base}/jobs")
    except FetchError as e:
        return RunResult("fetch_failed", f"{e}. Saved postings were kept unchanged.")
    rows, seen, total, complete, sha = [], set(), None, True, None
    # Optional list filter, the same one the careers page's own "Country" box applies, e.g. Canada only for an employer
    # hiring worldwide: sources.json "applied_facets": {"Location_Country": ["<Workday's id for Canada>"]}.
    # For a site without a Country box, "facet_pattern": {"locations": "^Canada - "} picks its places by name.
    facets = dict(source.get("applied_facets") or {})
    renamed = ""

    def ask(offset, chosen, size=PAGE):
        return post_fn(base + "/jobs", {"appliedFacets": chosen, "limit": size, "offset": offset, "searchText": ""},
                       **({"retries": 0} if slow or at_once else {}))

    def first():
        """The first page, with the filter under the name this site knows it by."""
        nonlocal facets, renamed
        got = None
        if source.get("facet_pattern"):
            facets = chosen(ask(0, {}, 1).body, source["facet_pattern"])
            if not facets:
                raise ParseError(f"no place in the site's own filter fits {source['facet_pattern']}: there may be no job in Canada now")
            sleep(delay)
            return ask(0, facets)
        try:
            got = ask(0, facets)
        except FetchError as e:
            if not facets or getattr(e, "status", None) != 400:      # 400: this site refuses a filter name it does not know
                raise
        if facets:
            if got is None:
                sleep(delay)
            names = filter_names(got.body) if got and _json(got.body, "job list").get("jobPostings") else None
            if names is None:                     # refused, or no jobs: an empty list does not show the filters, the whole list does
                if got:
                    sleep(delay)
                try:
                    whole = ask(0, {}, 1).body
                    names = filter_names(whole)
                except FetchError:
                    if got is None:
                        raise
                    names = {}                    # only this second look failed: the empty list stands
            right = named(facets, names)
            if got is None and right == facets:
                right, none_here = canadian_places(whole)
                if none_here:
                    raise NoneInCanada()
                if right:
                    facets, renamed = right, " The site has no Country filter: its Canadian places were chosen instead."
                    sleep(delay)
                    return ask(0, facets)
                shown = ", ".join(sorted({n for each in names.values() for n in each})) or "none"
                raise FetchError(f"{base}/jobs: HTTP 400 for the filter {facets}, and the site shows no such filter "
                                 f"(its filters: {shown})", status=400)
            if right != facets:
                facets, renamed = right, f" The site calls the filter {', '.join(right)}: correct applied_facets in sources.json."
                sleep(delay)
                got = ask(0, facets)
        return got
    for offset in list_offsets(source, now, lambda: total):
        try:
            if offset or rows:
                sleep(delay)
            got = ask(offset, facets) if rows or offset else first()
            page, stated = parse_list(got.body, page_url)
        except NoneInCanada:
            return RunResult("no_postings_found", "The site has no Country filter, and every place in its own list is abroad: no jobs in "
                                                  "Canada now. Saved postings were kept unchanged.")
        except (FetchError, ParseError) as e:
            if not rows:
                kind = "fetch_failed" if isinstance(e, FetchError) else "parse_failed"
                return RunResult(kind, f"{e}. Saved postings were kept unchanged.")
            complete = False
            break
        far = sum(abroad(r["location"]) for r in page) if facets and not rows else 0
        here = sum(names_canada(r["location"]) for r in page) if far else 0
        if far > len(page) / 2 or (far >= 3 and far > here):         # Invesco, Expedia: places like "Dublin, Leinster" are not known as abroad
            return RunResult("parse_failed", f"The site did not apply the filter {facets}: {far} of the first {len(page)} jobs "
                                             "are outside Canada. Saved postings were kept unchanged.")
        sha = sha or got.sha256
        if stated:                       # Workday states the total on the first page only
            total = stated if total is None else total
        new = [r for r in page if r["url"] not in seen]
        seen.update(r["url"] for r in new)
        rows.extend(new)
        if not slow and (len(page) < PAGE or not new or (total is not None and len(rows) >= total)
                         or (limit and len(rows) >= limit)):
            break
    else:
        if slow and total and len(rows) < total:
            complete = False             # this run read only a slice of the list
    if not rows:
        return RunResult("no_postings_found", "The Workday job list answered with no jobs. Not treating that as 'all "
                                              "closed'. Saved postings were kept unchanged.")
    if total and len(rows) < total * 0.95:
        complete = False
    # Optional "skip_locations": a pattern for places outside Canada, for a small employer whose board has no Country box
    if source.get("skip_locations"):
        rows = [r for r in rows if not re.search(source["skip_locations"], r["location"] or "", re.I)]

    # Workday's shared servers can refuse an employer for an hour once asked too often. Waiting out every refusal made
    # one employer take an hour (2026-12-15), so after a few refusals in a row, or after SOURCE_BUDGET, the remaining
    # job pages are left for the next run instead (their saved text, if any, is kept).
    started, refused = clock(), [0]
    give_up = 1 if slow else GIVE_UP_AFTER_429
    budget = float(source.get("time_budget_seconds", SOURCE_BUDGET))

    def read(row):
        if refused[0] >= give_up or clock() - started > budget:
            raise FetchError("not read this run: Workday asked to slow down or this employer's time was used up; "
                             "it will be read on the next run")
        try:
            got = get(base + row["path"], retries=0 if slow or at_once else 1)
        except FetchError as e:
            refused[0] = refused[0] + 1 if getattr(e, "status", None) == 429 else 0
            raise
        refused[0] = 0
        return parse_detail(got.body)

    result = listed_jobs.save(source, out_root, rows, read=read, listing_sha=sha, complete=complete, limit=limit)
    result.message += renamed
    return result
