"""Check a careers-page address that someone pasted: is it safe, may it be read automatically, and can the job
readers this app already has actually read its jobs?

  python -m pipeline.check_site https://careers.example.org/search/ --name "Example Org"

Rules (owner requirements, 2026-10-16):
 * Every request goes through pipeline.safefetch: public addresses only, redirects re-checked, robots.txt honoured,
   at most 8 requests, 3 MB each, 60 s in total. Nothing downloaded is ever run: pages are only parsed as text.
 * A site is "Full postings supported" only after sample job pages were actually read, with their posting text.
   Recognising its platform is never enough.
 * A timeout or temporary failure is "Couldn't connect", never "unsupported".
 * Nothing is written to disk and no profile is read: the preview counts requirements with the requirement reader only.
 * Addresses in the report have passwords, tokens and session ids masked (safefetch.redact_url)."""
import argparse
import ipaddress
import json
import re
import sys
from urllib.parse import urlsplit

from .fetch import utcnow
from .probe import find_job_postings
from .requirements import extract_requirements
from .safefetch import SafeFetchError, SafeSession, check_url, redact_url
from .sources import calgary_peoplesoft as peoplesoft
from .sources import edmonton_phenom as phenom
from .sources import goa_successfactors as successfactors
from .sources import job_board_api as boards
from .sources import schema_jobs as schema
from .urls import absolute

SAMPLES = 3
UNSUPPORTED = ("This careers site isn't supported yet. Claude needs to build and test an integration, then add it "
               "through a GitHub pull request.")
LIMIT_MESSAGE = ("The check reached its limit of requests or time before it could read enough sample jobs. If the "
                 "address redirects, try pasting the address you end up on.")
RESULTS = {      # key: (label shown in the app, default message)
    "full": ("Full postings supported", "Sample job pages were read in full, including their requirements."),
    "listings_only": ("Listings only", "Job titles can be read, but not the full postings, so automatic qualification "
                                       "matching is unavailable. These jobs would show as Needs manual review."),
    "pending": ("Pending integration", UNSUPPORTED),
    "connect_failed": ("Couldn't connect", "Couldn't check this site. Try again later."),
    "not_allowed": ("Automated reading not allowed", "This site doesn't allow automated reading."),
    "invalid_address": ("Invalid or unsafe address", "This address can't be checked."),
}
WORK = {
    "full": "Add this source with the {platform} reader (its host names as settings where needed), test it against "
            "the site's real pages, and open a pull request.",
    "listings_only": "Job pages can't be read automatically. Decide whether to collect titles only, or find another "
                     "readable source for the full postings.",
    "pending": "Build and test a collector for this site, then add it through a pull request.",
    "connect_failed": "None yet: run the check again later.",
    "not_allowed": "None: the site doesn't allow automated reading. Collecting it would need another source, such as "
                   "an official job feed.",
    "invalid_address": "None: check the address.",
}
PLATFORM_NAMES = {"phenom": "Phenom", "successfactors": "SAP SuccessFactors", "peoplesoft": "Oracle PeopleSoft",
                  "greenhouse": "Greenhouse", "lever": "Lever", "ashby": "Ashby",
                  "schema": "standard job data (schema.org JobPosting)"}
# readers that work for any employer on that platform, so adding the site needs only its sources.json entry
READY = ("greenhouse", "lever", "ashby", "schema")
READY_WORK = ("Add this entry to sources.json through a pull request (Actions > Add a job site does it for you), then "
              "merge it. No new code is needed.")
TEMPORARY = ("temporary",)
MIN_READ = 2                   # sample job pages that must be read for "Full postings supported" (all of them if fewer)
REFUSED = ("not_allowed", "access_denied")


# ------------------------------------------------------------------ recognising a platform (a hint, never proof)
def platform_signals(html: str) -> dict:
    low = html.lower()
    return {
        "phenom": [m for m in ("phApp.ddo", "phenompeople") if m.lower() in low],
        "successfactors": [m for m in ("jobTitle-link", "successfactors", "rmkcdn") if m.lower() in low],
        "peoplesoft": [m for m in (peoplesoft.JOB_PAGE, "/psc/") if m.lower() in low],
    }


def recognise(html: str):
    """The platform with the most signals, or None. Ties and single weak signals ('/psc/' alone) don't count."""
    sig = platform_signals(html)
    strong = {"phenom": "phApp.ddo", "successfactors": "jobTitle-link", "peoplesoft": peoplesoft.JOB_PAGE}
    found = [p for p, marks in sig.items() if strong[p] in marks or len(marks) >= 2]
    return (found[0] if len(found) == 1 else None), sig


def peoplesoft_links(html: str, base_url: str) -> list:
    """PeopleSoft job-page links on the page, whatever their host: [{'url','job_id','title'}]."""
    from bs4 import BeautifulSoup
    rows, seen = [], set()
    for a in BeautifulSoup(html, "html.parser").find_all("a", href=True):
        try:
            host = urlsplit(absolute(base_url, a["href"])).netloc
        except ValueError:
            continue
        got = peoplesoft.job_link(a["href"], base_url, job_host=host)
        if got and got[0] not in seen:
            seen.add(got[0])
            rows.append({"url": got[0], "job_id": got[1], "title": peoplesoft._clean(a.get_text(" ")) or None})
    return rows


# ------------------------------------------------------------------ the check
SHARED_SUFFIXES = ("github.io", "gitlab.io", "netlify.app", "vercel.app", "pages.dev", "web.app", "firebaseapp.com",
                   "appspot.com", "herokuapp.com", "azurewebsites.net", "cloudfront.net", "amazonaws.com",
                   "blogspot.com", "wordpress.com", "wixsite.com", "squarespace.com", "myshopify.com", "webflow.io")


def organisation(url: str) -> str:
    """The domain an organisation registers: careers.calgary.ca and recruiting.calgary.ca -> calgary.ca.
    Without the public suffix list this is an approximation, deliberately cautious:
     * an IP address is its own organisation;
     * names are compared in their encoded form (bücher.example = xn--bcher-kva.example);
     * a short second label under a two-letter country (example.co.uk, city.ab.ca, canada.gc.ca), and hosting
       domains shared by many unrelated sites (city.github.io, a.s3.amazonaws.com) count only the very same host.
    It can still be wrong for shared domains not in the list, which is why a site only counts as supported after its
    sample job pages were read, and the hosts are shown in the report."""
    host = (urlsplit(url).hostname or "").lower().rstrip(".")
    try:
        ipaddress.ip_address(host)
        return host
    except ValueError:
        pass
    try:
        host = host.encode("idna").decode("ascii")
    except UnicodeError:
        pass                                          # an unreadable name: compared as written
    labels = host.split(".")
    keep = 2
    if len(labels) >= 3 and len(labels[-1]) == 2 and len(labels[-2]) <= 3:
        keep = 3
    if any(host == sfx or host.endswith("." + sfx) for sfx in SHARED_SUFFIXES):
        return host                                   # shared hosting: only the very same host counts as the same site
    return ".".join(labels[-keep:])


def _hosts(rows) -> list:
    return sorted({urlsplit(r["url"]).hostname or "" for r in rows})


def _origin(url: str) -> str:
    s = urlsplit(url)
    return f"{s.scheme}://{s.netloc}"


def _page_problem(e: SafeFetchError):
    """(result, message) for a failure reading the address that was pasted."""
    if e.kind == "invalid_address":
        return "invalid_address", str(e)
    if e.kind in REFUSED:
        return "not_allowed", str(e)
    if e.kind in TEMPORARY:
        return "connect_failed", str(e)
    if e.kind == "certificate":
        return "invalid_address", "The site's security certificate couldn't be verified, so it isn't safe to read."
    if e.kind == "limit":
        return "connect_failed", LIMIT_MESSAGE
    if e.kind == "http_error" and e.status in (404, 410):
        return "invalid_address", f"The page was not found ({e.status}). Check the address."
    return "pending", str(e)


def _counts(text: str) -> dict:
    reqs = extract_requirements(text or "").requirements
    return {"essential": sum(r.kind == "essential" for r in reqs), "assets": sum(r.kind == "asset" for r in reqs)}


def check_site(url: str, name: str = "", *, session: SafeSession = None, version: str = None) -> dict:
    """Returns the report as a dict (see render()). Never raises for anything the site does: an unexpected error while
    reading what the site sent gives "pending" with the error named."""
    s = session or SafeSession()
    holder = {}
    try:
        return _check(url, name, s, version, holder)
    except Exception as e:                           # last resort: a page that breaks a reader must not break the check
        if "done" not in holder:
            raise
        return holder["done"]("pending", problem=f"The check stopped on an unexpected {e.__class__.__name__} while "
                                                 "reading the site's pages.")


def _check(url, name, s, version, holder):
    report = {"name": (name or "").strip(), "url": redact_url(url), "final_url": None, "checked_at": utcnow(),
              "app_version": version, "result": None, "message": None, "platform": None, "signals": {},
              "job_posting_data": 0, "jobs_listed": 0, "samples": [], "problems": [], "steps": s.steps}

    def done(result, message=None, problem=None):
        if problem:
            report["problems"].append(problem)
        report["result"] = result
        report["label"] = RESULTS[result][0]
        report["message"] = message or RESULTS[result][1]
        report["work_needed"] = WORK[result].format(platform=PLATFORM_NAMES.get(report["platform"], "matching"))
        report["steps"] = [vars(st).copy() for st in s.steps]           # urls in steps are already masked
        return report
    holder["done"] = done

    try:
        check_url(url)
    except SafeFetchError as e:
        return done("invalid_address", str(e))
    try:
        page = s.fetch(url, expect="html")
    except SafeFetchError as e:
        result, msg = _page_problem(e)
        return done(result, msg if result != "pending" else None, msg)
    base = page.final_url or url
    report["final_url"] = redact_url(base)
    if organisation(base) != organisation(url):
        report["problems"].append(f"This address leads to another site, {organisation(base)}. The results describe "
                                  "that site.")
    html = page.body.decode("utf-8", errors="replace")
    platform, report["signals"] = recognise(html)
    try:
        report["job_posting_data"] = len(find_job_postings(html))
    except (RecursionError, MemoryError, ValueError, TypeError):
        report["problems"].append("The page's structured job data could not be read.")
    report["platform"] = platform
    if platform is None:
        found = boards.board_from_url(base) or boards.board_from_url(url) or next(iter(boards.boards_in_page(html)), None)
        if found:
            return _check_board(report, done, s, found, name, url)
        return _check_schema(report, done, s, html, base, name, url)

    # 1. the job list
    try:
        if platform == "phenom":
            sm = s.fetch(_origin(base) + "/sitemap.xml")
            rows = [{"url": u, "job_id": j, "title": None} for u, j, _ in
                    phenom.parse_sitemap(sm.body.decode("utf-8", errors="replace"))]
        elif platform == "successfactors":
            rows = successfactors.parse_search_page(html, base)["rows"]
            if not rows and not urlsplit(base).path.startswith("/search"):
                more = s.fetch(_origin(base) + "/search/", expect="html")
                rows = successfactors.parse_search_page(more.body.decode("utf-8", errors="replace"),
                                                        more.final_url)["rows"]
        else:
            rows = peoplesoft_links(html, base)
    except SafeFetchError as e:
        result, msg = _page_problem(e)
        if result == "invalid_address" and e.kind != "invalid_address":
            result = "pending"                       # the pasted page worked; only the job list was not found
        return done(result, msg if result in ("connect_failed", "not_allowed") else None,
                    f"The job list could not be read: {e}")
    except Exception as e:                           # a reader failing on a page it doesn't know is "not supported"
        return done("pending", problem=f"The {PLATFORM_NAMES[platform]} job list could not be read: {e}")
    elsewhere = [r for r in rows if organisation(r["url"]) != organisation(base)]
    rows = [r for r in rows if organisation(r["url"]) == organisation(base)]
    report["jobs_listed"] = len(rows)
    if elsewhere:
        report["other_sites"] = _hosts(elsewhere)
    if not rows and elsewhere:
        return done("pending", problem=f"The job links point to another site ({', '.join(report['other_sites'])}), not "
                                       f"to {organisation(base)}. A person needs to confirm that site belongs to this "
                                       "organisation before it counts as supported.")
    if not rows:
        return done("pending", problem=f"Recognised as {PLATFORM_NAMES[platform]}, but no job listings were found.")

    # 2. sample job pages, read with the existing readers
    for row in rows[:SAMPLES]:
        sample = {"title": row.get("title"), "url": redact_url(row["url"]), "closing_date": None, "essential": None,
                  "assets": None, "read": False, "problem": None, "kind": None}
        report["samples"].append(sample)
        try:
            job = s.fetch(row["url"], expect="html")
            body = job.body.decode("utf-8", errors="replace")
            if platform == "phenom":
                parsed = phenom.parse_job_page(body)
            elif platform == "successfactors":
                parsed = successfactors.parse_job_page(body, site=_origin(job.final_url or row["url"]) + "/")
            else:
                parsed = peoplesoft.parse_job_page(body)
            if not (parsed.get("text") or "").strip():
                raise ValueError("the job page has no posting text")
        except SafeFetchError as e:
            sample["problem"], sample["kind"] = str(e), e.kind
            if e.kind in TEMPORARY or e.kind == "limit":
                break                                # out of time or the site is struggling: don't keep asking
            continue
        except Exception as e:
            sample["problem"], sample["kind"] = f"The job page could not be read: {e}", "parse"
            continue
        sample.update(title=parsed.get("title") or sample["title"], read=True,
                      closing_date=parsed.get("closing_date") or row.get("closing_date"), **_counts(parsed["text"]))

    # 3. the result
    read = [x for x in report["samples"] if x["read"]]
    failed = [x for x in report["samples"] if not x["read"]]
    for x in failed:
        report["problems"].append(f"{x['url']}: {x['problem']}")
    if any(x["kind"] in TEMPORARY for x in failed):
        return done("connect_failed", "Couldn't finish checking this site's job pages. Try again later.")
    out_of_requests = [x for x in failed if x["kind"] == "limit"]
    others = [x for x in failed if x["kind"] != "limit"]
    if read and not others:
        if len(read) >= min(MIN_READ, len(rows)):
            if out_of_requests:
                report["problems"].append(f"{len(read)} of {len(report['samples'])} sample jobs were read before the "
                                          "check reached its request limit; every one read was complete.")
            return done("full")
        return done("connect_failed", LIMIT_MESSAGE)
    if out_of_requests and not others:
        return done("connect_failed", LIMIT_MESSAGE)
    if not read and all(x["kind"] in REFUSED for x in failed):
        if any(r.get("title") for r in rows):
            return done("listings_only")
        return done("not_allowed", "This site lists its jobs, but doesn't allow its job pages to be read automatically.")
    return done("pending")


def _ready(report, done, entry, rows, samples_read, failed_problems):
    """The result for the readers that need only a sources.json entry."""
    report["jobs_listed"] = len(rows)
    report["problems"] += failed_problems
    if not rows:
        return done("pending", problem=f"Recognised as {PLATFORM_NAMES[report['platform']]}, but no job listings were found.")
    if len(samples_read) >= min(MIN_READ, len(rows)):          # sample jobs were read in full, never just recognised
        report["source_entry"] = entry
        r = done("full")
        r["work_needed"] = READY_WORK
        return r
    return done("listings_only" if any(x.get("title") for x in rows) else "pending")


def _check_board(report, done, s, found, name, url):
    """A Greenhouse, Lever or Ashby board: one request to its public job list gives every job with its posting text."""
    platform, board = found
    report["platform"] = platform
    try:
        got = s.fetch(boards.api_url(platform, board))
    except SafeFetchError as e:
        result, msg = _page_problem(e)
        if result == "invalid_address":
            msg = f"The {PLATFORM_NAMES[platform]} board '{board}' was not found."
        return done(result if result != "pending" else "pending", msg, f"The job list could not be read: {e}")
    try:
        jobs = boards.parse_board(platform, got.body)
    except boards.ParseError as e:
        return done("pending", problem=f"The {PLATFORM_NAMES[platform]} job list could not be read: {e}")
    read = []
    for j in jobs[:SAMPLES]:
        sample = {"title": j["title"], "url": redact_url(j["url"]), "closing_date": j["closing_date"], "essential": None,
                  "assets": None, "read": bool((j["text"] or "").strip()), "problem": None, "kind": None}
        if sample["read"]:
            sample.update(_counts(j["text"]))
            read.append(sample)
        else:
            sample["problem"], sample["kind"] = "the board gives no posting text for this job", "parse"
        report["samples"].append(sample)
    company = (name or "").strip() or board
    return _ready(report, done, boards.source_entry(platform, board, company, url),
                  [{"url": j["url"], "title": j["title"]} for j in jobs], read,
                  [f"{x['url']}: {x['problem']}" for x in report["samples"] if not x["read"]])


def _check_schema(report, done, s, html, base, name, url):
    """Any site whose job pages carry standard job data (JobPosting): job links from the page, or from its sitemap."""
    links = schema.job_links(html, base, "/")
    job_path = schema.guess_job_path(links)
    rows, sitemap_url = (schema.job_links(html, base, job_path) if job_path else []), None
    if not rows:
        try:                                     # no job links on the page itself (often drawn by JavaScript): the sitemap
            sm_url = _origin(base) + "/sitemap.xml"
            sm = s.fetch(sm_url)
            pages, children = schema.parse_sitemap(sm.body.decode("utf-8", errors="replace"))
            if not pages and children:
                sm_url = children[0]
                pages, _ = schema.parse_sitemap(s.fetch(sm_url).body.decode("utf-8", errors="replace"))
            urls = [u for u, _ in pages if organisation(u) == organisation(base)]
            job_path = schema.guess_job_path(urls)
            rows = [u for u in urls if job_path and schema.is_job_url(u, job_path, u)]
            sitemap_url = sm_url if rows else None
        except (SafeFetchError, schema.ParseError) as e:
            if isinstance(e, SafeFetchError) and e.kind in TEMPORARY:
                return done("connect_failed", problem=f"The sitemap could not be read: {e}")
            rows = []
    if not rows:
        return done("pending", problem="No careers platform this app can read was recognised on the page, and no "
                                       "job page links were found.")
    report["platform"] = "schema"
    read = []
    for u in rows[:SAMPLES]:
        sample = {"title": None, "url": redact_url(u), "closing_date": None, "essential": None, "assets": None,
                  "read": False, "problem": None, "kind": None}
        report["samples"].append(sample)
        try:
            job = schema.parse_job_page(s.fetch(u, expect="html").body.decode("utf-8", errors="replace"))
            if not (job["text"] or "").strip():
                raise schema.ParseError("the job data has no posting text")
        except SafeFetchError as e:
            sample["problem"], sample["kind"] = str(e), e.kind
            if e.kind in TEMPORARY or e.kind == "limit":
                break
            continue
        except schema.ParseError as e:
            sample["problem"], sample["kind"] = str(e), "parse"
            continue
        sample.update(title=job["title"], read=True, closing_date=job["closing_date"], **_counts(job["text"]))
        read.append(sample)
    if not read:
        report["platform"] = None
        for x in report["samples"]:
            report["problems"].append(f"{x['url']}: {x['problem']}")
        if any(x["kind"] in TEMPORARY for x in report["samples"]):
            return done("connect_failed", "Couldn't finish checking this site's job pages. Try again later.")
        return done("pending", problem="Job pages were found, but they don't carry standard job data (JobPosting).")
    entry = {"id": re.sub(r"[^a-z0-9]+", "-", ((name or "").strip() or organisation(base).split(".")[0]).lower())
             .strip("-")[:40] or "new-site", "company": (name or "").strip() or organisation(base),
             "adapter": "schema_jobs", "url": url, "job_path": job_path, "enabled": True}
    if sitemap_url:
        entry["sitemap_url"] = sitemap_url
    return _ready(report, done, entry, [{"url": u, "title": None} for u in rows], read,
                  [f"{x['url']}: {x['problem']}" for x in report["samples"] if not x["read"] and x["kind"] != "limit"])


# ------------------------------------------------------------------ the report as text
def render(r: dict) -> str:
    lines = [f"Result: {r['label']}", r["message"], ""]
    if r["name"]:
        lines.append(f"Name: {r['name']}")
    lines.append(f"Address: {r['url']}")
    if r["final_url"] and r["final_url"] != r["url"]:
        lines.append(f"After redirects: {r['final_url']}")
    lines.append(f"Checked: {r['checked_at']}" + (f" (app version {r['app_version']})" if r["app_version"] else ""))
    if r["platform"]:
        lines.append(f"Platform recognised: {PLATFORM_NAMES[r['platform']]}")
    found = [f"{PLATFORM_NAMES[p]}: {', '.join(m)}" for p, m in r["signals"].items() if m]
    lines.append("Platform signals: " + ("; ".join(found) if found else "none"))
    lines.append(f"Structured job data (JobPosting) on the page: {r['job_posting_data']}")
    lines.append(f"Jobs listed: {r['jobs_listed']}")
    if r.get("other_sites"):
        lines.append(f"Job links to other sites (not counted): {', '.join(r['other_sites'])}")
    if r["samples"]:
        lines += ["", "Sample jobs:"]
        for x in r["samples"]:
            if x["read"]:
                lines.append(f"- {x['title']} | closes {x['closing_date'] or 'no date found'} | requirements read: "
                             f"{x['essential']} essential, {x['assets']} assets" if x["essential"] or x["assets"] else
                             f"- {x['title']} | closes {x['closing_date'] or 'no date found'} | no requirements found")
            else:
                lines.append(f"- {x['title'] or x['url']}: not read ({x['problem']})")
    if r["problems"]:
        lines += ["", "Problems:"] + [f"- {p}" for p in r["problems"]]
    lines += ["", "Requests:"]
    for st in r["steps"]:
        what = f"{st['status'] or '-'} {st['content_type'] or ''} {st['size']} bytes".strip()
        lines.append(f"- {st['url']}: {what}" + (f" -> {st['redirect_to']}" if st.get("redirect_to") else "")
                     + (f" ({st['error']})" if st.get("error") else ""))
    if r.get("source_entry"):
        lines += ["", "sources.json entry:", json.dumps(r["source_entry"], ensure_ascii=False)]
    lines += ["", f"Work needed: {r['work_needed']}"]
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("url")
    ap.add_argument("--name", default="")
    ap.add_argument("--json", action="store_true", help="print the report as JSON")
    args = ap.parse_args(argv)
    r = check_site(args.url, args.name)
    print(json.dumps(r, indent=2, ensure_ascii=False) if args.json else render(r))
    return 0


if __name__ == "__main__":
    sys.exit(main())
