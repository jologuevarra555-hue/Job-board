"""Look at a careers site BEFORE writing a scraper for it. Read-only: it adds nothing to your pipeline data.

  python -m pipeline.probe https://recruitment.edmonton.ca --search /search-results --job-pattern /job/

It downloads at most 2 + 1 + N pages (robots.txt, sitemap, the search page, N sample job pages), one per second,
only where robots.txt allows, saves raw copies under data/probe/<site>/ and writes report.txt there.
The report says which kinds of readable job data the raw pages contain. It guesses nothing: if it finds
nothing, it says so."""
import argparse
import json
import re
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from .fetch import FetchError, fetch as default_fetch, robots_allows as default_robots, utcnow
from .storage import write_bytes_atomic

ROOT = Path(__file__).resolve().parent.parent
SKIP_WORDS = ("/apply", "jobcart", "chatbot")          # never requested, even if someone passes such a link
LD_RE = re.compile(r"<script[^>]+type\s*=\s*[\"']application/ld\+json[\"'][^>]*>(.*?)</script>", re.S | re.I)
TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.S | re.I)
JOB_FIELDS = ("title", "identifier", "datePosted", "validThrough", "employmentType", "hiringOrganization",
              "jobLocation", "baseSalary", "description", "url", "directApply")
ID_KEYS = {"jobId", "jobSeqNo", "reqId", "jobReqId", "id", "requisitionId"}
TITLE_KEYS = {"title", "jobTitle"}
DDO_MARKERS = ("phApp.ddo", "phApp = ", "window.__INITIAL_STATE__")


# ------------------------------------------------------------------ analysing one page
def _short(v, n=160):
    s = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
    s = " ".join(s.split())
    return s if len(s) <= n else s[:n] + "..."


def find_job_postings(html: str) -> list:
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

    for block in LD_RE.findall(html):
        try:
            walk(json.loads(block, strict=False))
        except ValueError:
            continue
    return found


def json_after(html: str, marker: str, limit=3_000_000):
    """Parses the JSON object that follows `marker` (e.g. 'phApp.ddo ='), matching braces and ignoring braces
    inside strings. Returns the object, or None if there is none or it cannot be parsed."""
    i = html.find(marker)
    if i < 0:
        return None
    start = html.find("{", i)
    if start < 0 or start - i > 40:
        return None
    depth, in_str, esc = 0, False, False
    for j in range(start, min(len(html), start + limit)):
        c = html[j]
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
        elif c == '"':
            in_str = True
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                try:
                    return json.loads(html[start:j + 1])
                except ValueError:
                    return None
    return None


def find_job_lists(obj, path="$", depth=0) -> list:
    """Lists of objects that look like job records, anywhere inside obj."""
    out = []
    if depth > 9:
        return out
    if isinstance(obj, list):
        dicts = [x for x in obj if isinstance(x, dict)]
        if dicts:
            keys = set().union(*[set(d) for d in dicts[:3]])
            if keys & TITLE_KEYS and keys & ID_KEYS:
                out.append({"path": path, "count": len(dicts), "keys": sorted(keys)[:30], "sample": _short(dicts[0], 400)})
        for n, x in enumerate(obj[:5]):
            out += find_job_lists(x, f"{path}[{n}]", depth + 1)
    elif isinstance(obj, dict):
        for k, v in obj.items():
            out += find_job_lists(v, f"{path}.{k}", depth + 1)
    return out


def analyze_html(html: str, job_pattern: str = "/job/") -> dict:
    postings = find_job_postings(html)
    ddo_lists, ddo_marker = [], None
    for m in DDO_MARKERS:
        if m in html:
            ddo_marker = m
            data = json_after(html, m)
            if data is not None:
                ddo_lists = find_job_lists(data)
            break
    title = TITLE_RE.search(html)
    first = postings[0] if postings else {}
    return {
        "bytes": len(html.encode("utf-8", errors="replace")),
        "title": _short(title.group(1), 100) if title else None,
        "json_ld_blocks": len(LD_RE.findall(html)),
        "job_postings": len(postings),
        "job_posting_fields": {k: _short(first[k]) for k in JOB_FIELDS if k in first},
        "embedded_state_marker": ddo_marker,
        "embedded_job_lists": ddo_lists[:3],
        "job_links": len(set(re.findall(r'href=["\']([^"\'#]*' + re.escape(job_pattern) + r'[^"\'#]*)["\']', html))),
        "unfilled_placeholders": html.count("${"),
        "says_no_longer_available": "no longer available" in html.lower(),
    }


# ------------------------------------------------------------------ sitemap
def parse_sitemap(xml_text: str):
    """(kind, [(url, lastmod or None)]); kind is 'urlset' or 'index'."""
    root = ET.fromstring(xml_text)
    kind = "index" if root.tag.split("}")[-1] == "sitemapindex" else "urlset"
    rows = []
    for el in root:
        loc = lastmod = None
        for c in el:
            name = c.tag.split("}")[-1]
            if name == "loc":
                loc = (c.text or "").strip()
            elif name == "lastmod":
                lastmod = (c.text or "").strip()
        if loc:
            rows.append((loc, lastmod))
    return kind, rows


def pick_samples(rows, pattern: str, n: int) -> list:
    jobs = [(u, m) for u, m in rows if pattern in urlsplit(u).path]
    jobs.sort(key=lambda r: r[1] or "", reverse=True)
    return jobs[:n]


# ------------------------------------------------------------------ the probe
def verdict(report: dict) -> list:
    pages = [p for p in report["pages"] if p.get("analysis")]
    jobs = [p for p in pages if p["kind"] == "job"]
    search = [p for p in pages if p["kind"] == "search"]
    lines = []
    rich = [p for p in jobs if p["analysis"]["job_postings"] and
            {"title", "datePosted"} <= set(p["analysis"]["job_posting_fields"]) | ({"datePosted"} if "validThrough" in p["analysis"]["job_posting_fields"] else set())]
    if rich:
        lines.append(f"A. Job pages carry standard JobPosting data ({len(rich)} of {len(jobs)} sampled). "
                     "A reader based on the sitemap plus those pages looks possible.")
    elif any(p["analysis"]["job_postings"] for p in jobs):
        lines.append("A. Some job pages carry JobPosting data, but without a posted or closing date. Check the report.")
    if any(p["analysis"]["embedded_job_lists"] for p in search):
        lines.append("B. The search page embeds a list of jobs as data in its HTML. A reader of that list looks possible.")
    if sum(p["analysis"]["job_links"] for p in search):
        lines.append("C. The search page's HTML contains links to job pages.")
    if report.get("sitemap_job_urls"):
        lines.append(f"D. The sitemap lists {report['sitemap_job_urls']} job pages (it may include closed jobs).")
    if not lines:
        lines.append("Nothing readable was found in the raw pages. The site probably builds its listings with JavaScript. "
                     "Nothing will be guessed: send this report back.")
    return lines


def render(report: dict) -> str:
    out = [f"Probe of {report['base']} at {report['at']}", ""]
    for p in report["pages"]:
        out.append(f"[{p['kind']}] {p['url']}")
        if p.get("error"):
            out.append(f"   NOT READ: {p['error']}")
            continue
        out.append(f"   HTTP {p['status']}, {p['type']}, saved as {p['file']}")
        a = p.get("analysis")
        if not a:
            if p.get("note"):
                out.append("   " + p["note"])
            continue
        out.append(f"   title: {a['title']} | {a['bytes']} bytes | job links: {a['job_links']} | "
                   f"placeholders: {a['unfilled_placeholders']} | says 'no longer available': {a['says_no_longer_available']}")
        out.append(f"   JSON-LD blocks: {a['json_ld_blocks']} | JobPosting objects: {a['job_postings']}")
        for k, v in a["job_posting_fields"].items():
            out.append(f"      {k}: {v}")
        if a["embedded_state_marker"]:
            out.append(f"   embedded state found ({a['embedded_state_marker']}); job lists in it: {len(a['embedded_job_lists'])}")
        for lst in a["embedded_job_lists"]:
            out.append(f"      {lst['path']}  ({lst['count']} items)  keys: {', '.join(lst['keys'][:14])}")
            out.append(f"      first item: {lst['sample']}")
    out += ["", "What this suggests (not a decision):"] + ["  " + v for v in verdict(report)]
    return "\n".join(out) + "\n"


def probe(base, search_path, job_pattern, samples, out_dir, *, extra_pages=(), fetch_fn=default_fetch,
          robots_fn=default_robots, sleep=time.sleep, delay=1.0) -> dict:
    base = base.rstrip("/")
    out_dir = Path(out_dir)
    report = {"base": base, "at": utcnow(), "pages": [], "sitemap_job_urls": 0}
    requests = [0]

    def get(kind, url, filename, analyse=True):
        page = {"kind": kind, "url": url}
        report["pages"].append(page)
        if any(w in urlsplit(url).path.lower() for w in SKIP_WORDS):
            page["error"] = "skipped: this kind of page is excluded by robots.txt rules"
            return None
        try:
            if kind != "robots" and not robots_fn(url):
                page["error"] = "blocked by robots.txt, not requested"
                return None
            if requests[0]:
                sleep(delay)
            requests[0] += 1
            got = fetch_fn(url)
        except FetchError as e:
            page["error"] = str(e)
            return None
        write_bytes_atomic(out_dir / filename, got.body)
        page.update(status=got.status, type=got.content_type, file=str((out_dir / filename).as_posix()))
        if analyse and "html" in got.content_type:
            page["analysis"] = analyze_html(got.body.decode("utf-8", errors="replace"), job_pattern)
        return got

    robots = get("robots", base + "/robots.txt", "robots.txt", analyse=False)
    sitemap_urls = []
    if robots:
        sitemap_urls = re.findall(r"(?im)^sitemap:\s*(\S+)", robots.body.decode("utf-8", errors="replace"))
    sitemap_url = next((u for u in sitemap_urls if urlsplit(u).path.rstrip("/") == "/sitemap.xml"), None) \
        or (sitemap_urls[0] if sitemap_urls else base + "/sitemap.xml")
    rows = []
    sm = get("sitemap", sitemap_url, "sitemap.xml", analyse=False)
    if sm:
        try:
            kind, rows = parse_sitemap(sm.body.decode("utf-8", errors="replace"))
            report["pages"][-1]["note"] = f"{kind}: {len(rows)} entries"
        except ET.ParseError as e:
            report["pages"][-1]["note"] = f"could not parse as XML: {e}"
    report["sitemap_job_urls"] = len([1 for u, _ in rows if job_pattern in urlsplit(u).path])
    get("search", urljoin(base + "/", search_path.lstrip("/")), "search.html")
    for n, extra in enumerate(extra_pages, 2):          # e.g. page 2 of the results, to learn how paging works
        get("search", urljoin(base + "/", extra.lstrip("/")), f"search-{n}.html")
    for n, (u, m) in enumerate(pick_samples(rows, job_pattern, samples), 1):
        get("job", u, f"job-{n}.html")
        report["pages"][-1]["lastmod"] = m
    text = render(report)
    write_bytes_atomic(out_dir / "report.txt", text.encode("utf-8"))
    return report


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("base", help="site address, e.g. https://recruitment.edmonton.ca")
    ap.add_argument("--search", default="/search-results", help="path of the job search page")
    ap.add_argument("--job-pattern", default="/job/", help="text that job page addresses contain")
    ap.add_argument("--extra", action="append", default=[], help="another page to look at, e.g. page 2 of the results (repeatable, at most 3)")
    ap.add_argument("--samples", type=int, default=3, help="how many job pages to look at (1 to 5)")
    args = ap.parse_args(argv)
    if not 1 <= args.samples <= 5:
        print("--samples must be between 1 and 5")
        return 1
    host = urlsplit(args.base).netloc
    out_dir = ROOT / "data" / "probe" / host
    if len(args.extra) > 3:
        print("--extra can be used at most 3 times")
        return 1
    report = probe(args.base, args.search, args.job_pattern, args.samples, out_dir, extra_pages=args.extra)
    print((out_dir / "report.txt").read_text(encoding="utf-8"))
    print(f"Saved raw pages and report.txt in data/probe/{host}/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
