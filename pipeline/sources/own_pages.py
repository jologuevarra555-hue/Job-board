"""Organizations that list their jobs on their own website: a careers page with a link to one page of text per job, and no
hiring system or standard job data behind it. One reader for all of them; what differs is said in sources.json:

    {"id": "example", "company": "Example Society", "adapter": "own_pages", "url": "https://example.org/careers/",
     "job_path": "^/jobs/[a-z0-9-]+/?$", "text_selector": "article .entry-content", "enabled": true}

 * "job_path": a pattern for the path of a job page's address. Only links on the careers page, to the same site, whose path
   matches are read; an application form ("/apply") never is.
 * "text_selector" (CSS): the part of the job page that holds the posting. Without it: the page's <main> or <article>.
 * "title_selector" (CSS, default "h1"): the job's title on its page. The links often say only "Learn more". A page
   without it: the page's <title>, up to the " | " before the organization's name.
 * "location_selector" (CSS): where the page shows the job's town, for an organization with work in several (PHS: Vancouver
   and Victoria). Without it: a "Location" or "Province" line in the text, when that names a town or province.
 * "place_in_title": a pattern whose group is the town in the title, for a page that names it nowhere else (OK Tire: "Tire Technician
   (Rosetown, SK)"). It counts only when it is a town or province we know.
 * "links_in_data": a pattern whose group is a job page's address, for a list page that keeps its jobs as data and shows only the
   first few as links (Transdev: 25 of 33); "links_prefix" goes before it ("/careers").
 * "location_attribute": the attribute of that part which names the town, when its words do not (Baker Tilly: title="Sudbury,
   North Bay, Timmins, Ontario").
 * "row_selector" and "row_location" (CSS): the careers page's row around a job's link, and the part of that row with the
   town, for job pages that do not name it (Pan American Silver, White Spot).
 * "row_closing" (CSS), with "row_selector": the part of the row with the last day, for job pages that do not label it (Shawinigan).
 * "title_prefix": a pattern cut from the start of titles ("Careers: "); "title_suffix": one cut from their end
   (Collingwood Neighbourhood House: "Internal/External Job Posting #HC01-26-06").
 * "more_urls": other lists of the same employer (YM Inc.: one for its offices, one for its shops); all are read;
 * "more_pages": the address of the list's further pages, "https://example.org/careers?page={page}", from page 2 until a page
   adds no job (Mondou). When one of them cannot be read, nothing is changed in this run.
 * "list_selector" (CSS): the part of the careers page with the jobs, when other links of the page look the same (news).
 * "job_query": a pattern for the part after "?" of a job's address, for a site whose job pages all have the same path
   (St. Andrew's College: "/page/careers-detail?pk=1646016"). Without it an address with a "?" is not a job.
 * "job_host": the address that keeps the postings, when it is another official one of the same employer than the list's own
   (Newfoundland and Labrador Hydro: the list on nlhydro.com, the postings on www.nlh.nl.ca).
 * "drop_query": true when job addresses end in "?l=fr", which only names the page's language (Musée McCord Stewart).
 * "skip_titles": a pattern for links that are not jobs (a call for board members).
 * "skip_rows": a pattern for table rows to leave out by what the row says ("Filled", "Internal Posting").
 * "skip_text": a pattern for job pages whose text says the job is not for the public (Santé Québec Gaspésie: a competition only
   for its own staff). Such a page is not saved.
 * "heading_selector": where the title stands above a PDF's link, when it is not a real heading (Westlock's p.heading).
 * "place_pattern": a pattern for the line of the text that names the town, for an employer in several towns.
 * "places": {"Saskatchewan Men's": "Allan, SK"}, for an organization with centres in several towns whose postings name the centre
   and not the town: the town of the first centre (a pattern) that the title, or the start of the text, names (as in pdf_list.py).
 * "day_first": true when a closing date is written "29/12/2026", the day before the month (Kerry's Place, YWCA Québec);
   "month_first": the same for the month before the day (Manitoba Liquor & Lotteries).
 * "pdf_on_page": true when the job page only links to the posting as a PDF (Hay River): that PDF's text is added.
   A pattern instead of true, for document addresses that do not end in ".pdf" ("/showpublisheddocument/", Taber).
   "pdf_host": the host that keeps those PDFs for the employer's website, when it is not the site itself (Community Builders).
 * "empty_text": a pattern for "no openings right now", for a list page with hardly any other words (Collage).
 * "encoding": how an older site writes its letters, when that is not UTF-8 ("cp1252": UNI, whose accents were lost otherwise).
Towns often post each job as a PDF: let "job_path" end in "\\.pdf$" ("^/media/.*\\.pdf$"). The title is then the link's own
text, else the heading above the link, else the file's name; policies, forms and "job description" files are left out.
"pdf_titles": "file" skips the headings, for a page whose headings are departments (Pembroke).
A link to a page that is gone (HTTP 404) is left out: people could not open that job either.
The day a job was posted is the page's own publication date, where it states one. The job's text gives the pay, closing date
and hours where it states them (pipeline/extract.py). A page whose text is not found is reported, never guessed at.
The fetching rules (robots.txt, waiting, what counts as closed) are html_pages.fetch_source's, unchanged. No HTTP happens in the parse functions."""
import re
import time
from dataclasses import replace
from datetime import date
from html import escape
from types import SimpleNamespace
from urllib.parse import unquote, urlsplit

from bs4 import BeautifulSoup

from ..abroad import abroad
from ..extract import extract_fields
from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..htmltext import INVISIBLE, html_to_text
from ..locations import resolve
from ..urls import absolute, canonical, page_base, same_site
from . import html_pages
from .municipal_network import _day as french_day
from .vpd_civilian import ExtractError, pdf_to_text

NEVER = re.compile(r"/(?:apply|login|sign-?in)\b", re.I)
# what a "Status" line says about the posting or the number of openings, not about the kind of job (Niagara-on-the-Lake, Collingwood)
NOT_THE_JOBS = re.compile(r"(?:open|closed|active|this posting|accepting applications)\b.*|[^.\n]{0,20}\b(?:existing|new) vacanc(?:y|ies)", re.I | re.S)
# a line with only the pay (Collage)
PAY_LINE = re.compile(r"^\$[\d,.]+ ?[-–] ?\$[\d,.]+(?: CAD)? per (?:year|hour)$", re.I | re.M)
VAGUE = re.compile(r"(?:learn|read|find out) more|apply(?: now\b.*)?|(?:view|see)(?: (?:the|full|job))* ?(?:details|posting|job|description)?|"
                   r"more (?:info|information|details)|details|en savoir plus|(?:full |complete )?(?:job|position|role) (?:description|details|posting)s?|description (?:du poste|compl[eè]te)", re.I)
# the same for a PDF, which is often linked as "Posting" or "Detailed Job Description" under a heading with the job's title
VAGUE_PDF = re.compile(r"(?:(?:view|see|read|download|full|detailed|complete|external|printable|the|this|for|please|click|to|job) )*"
                       r"(?:posting|description|advertisement|ad|details|(?:more )?information|here|pdf|download)[.:]?|"
                       r"(?:for more information, )?click here.*|(?:view|see) (?:job|the|full).*|en savoir plus|cliquant ici|\[?pdf\]?|(?:view|open|see|read|download)(?: more)?", re.I)
JOB_DESCRIPTION = re.compile(r"\b(?:job|position) descriptions?\b|\bJDs?\b|\bdescriptions? de (?:poste|tâches)\b", re.I)
GENERIC = re.compile(r".*\b(?:opportunit(?:y|ies)|postings?|positions|vacancies|careers|employment|location|status|deadline|closing|apply|"
                     r"emplois|offres?)\b.*", re.I)
NOT_A_POSTING = re.compile(r"\b(?:application(?: for employment)? form|application for|employment application|student application|request for applications|"
                           r"polic(?:y|ies)$|policy and|(?:hiring|employment|accommodation|conduct) policy|collective agreement|cupe|"
                           r"convention collective|organi[sz]ation(?:al)? chart|organigramme|(?:strategic|accessibility) plan|report|"
                           r"consent form|disclosure form|privacy|rapport|politique|code of conduct|committee|working group)\b|"
                           r"\bby-?law\b(?! (?:enf|off|serv|&|and))|^benefits(?: guide| summary| package)?$", re.I)
MAX_LIST_PAGES = 40
MIN_TEXT = 200          # shorter than this is a menu or a notice, not a posting


class ParseError(Exception):
    pass




def _text(el) -> str:
    return " ".join(INVISIBLE.sub("", el.get_text(" ")).split()) if el else ""


def says(soup) -> str:
    """What a page without any text does say, for the run's message: "One moment, please..." is a robot check, and that is a no."""
    title, sent = _text(soup.title) if soup.title else "", soup.select_one('meta[http-equiv="refresh" i][content]')
    return (f'its title: "{title[:80]}", its text: "{_text(soup.body or soup)[:120]}"'
            + (f', it sends visitors on to "{sent["content"][:80]}"' if sent else ""))


def _said(text, *names):
    """The value of a "Location: Edmonton, AB" line, or of a line that says only "Location" (the next line then)."""
    for name in names:
        m = re.search(rf"(?mi)^[*\s]*{re.escape(name)}[*\s]*(?::[*\s]*|\n\s*)([^\n]+)", text)
        if m and len(m.group(1)) <= 100:
            return m.group(1).strip(" *") or None
    return None


def _place(text, shown=None):
    """The place the page shows ("location_selector"), else what a "Location" or "Province" line says, when it names a
    town or province: "In person." or a shelter's name is left to pipeline/locations.py. A place abroad that the employer's
    own setting points at is kept too, so that "skip_locations" can leave the job out (Supremex: "Naperville, IL, 60563")."""
    if shown and abroad(shown):
        return shown
    for said in (shown, _said(text, "Location", "Work Location"), _said(text, "Province")):
        if said and (resolve("", said, "")[0] or re.match(r"Remote\b", said)):        # Shopify: "Remote - Americas"
            return said
    return None


NOT_A_PLACE = re.compile(r"(?:^|[,\s]+)\(?(?:PT|FT|IT|HR)\)?$")


def place_of_part(part: str):
    """The place one part of a title names ("Cook - Regina, SK"). "Custodian, PT" is part-time, not Portugal; "Analyst - IT" is not Italy."""
    return _place("", NOT_A_PLACE.sub("", part.strip()))


def _is_pdf(url) -> bool:
    return urlsplit(url).path.lower().endswith(".pdf")


def _heading_above(a, selector=None):
    """The job's title for a link that says only "Posting": the start of its own table row, or the nearest heading before it."""
    row = a.find_parent("tr")
    first = _text(row.find(["td", "th"])) if row else ""
    if first and not VAGUE_PDF.fullmatch(first):
        return first[:150]
    above = a.find_previous(lambda x: x.css.match(selector)) if selector else a.find_previous(["h2", "h3", "h4", "h5", "h6", "strong", "b"])
    return _text(above).strip(" :-–")[:150] if above else ""


def _file_words(url) -> str:
    """'/media/x/2026-42-posting_poc-firefighter-07Dec26.pdf' -> '2026 42 posting poc firefighter 07Dec26'."""
    return " ".join(re.split(r"[-_\s]+", re.sub(r"(?i)\.pdf$", "", unquote(urlsplit(url).path.rstrip("/").split("/")[-1])))).strip()


def _tidy(title) -> str:
    """The job's title without what says that it is a file: "Job Posting - Planner II (PDF)" -> "Planner II"."""
    title = re.sub(r"(?i)\s*[-–]\s*posting$|\s+closes \d.*$", "", title)
    t = re.sub(r"(?i)\s*\((?:job posting, )?pdf\b[^)]*\)|\.pdf$|\s*[-–,(]*\s*opens in a new (?:tab|window)\)?", "", title)
    t = re.sub(r"(?i)^(?:external )?(?:job|employment|career)? ?(?:posting|ad|advertisement|opportunity)\b(?: ad\b)?\s*[-–:]?\s*|"
               r"\s*[-–:]?\s*\b(?:external )?job (?:posting|ad)(?: external)?$|\s+\d{1,2}[A-Z][a-z]{2}\d{2,4}(?: \d)?$", "", t).strip(" -–:")
    return t or title


def _file_title(url) -> str:
    """The job's title out of a file's name: "2026-54-tft-planner-external-job-posting-july-2026.pdf" -> "Tft planner"."""
    month = r"(?:jan|feb|mar|apr|may|june?|july?|aug|sept?|oct|nov|dec)[a-z]*"
    name = re.sub(rf"(?i)^(?:(?:job )?posting |hr |jd )*(?:20\d\d \d{{1,3}}|\d{{1,3}} 20\d\d|20\d\d) |^jd |"
                  rf"(?: external)?(?: job)? (?:posting|ad|advertisement|summary)(?: external)?(?: updated)?(?: {month} ?\d*)?(?: \d+)?$|"
                  rf" {month} ?20\d\d(?: \d)?$| \d{{1,2}}{month}\d\d(?: \d)?$|(?: \d){{2,}}$", "", _file_words(url)).strip()
    name = name or _file_words(url)
    return name[:1].upper() + name[1:]


def _pdf_titles(rows, headings) -> list:
    """The PDFs that are postings, each with the best title: the link's text, else the heading above it, unless that heading
    stands above several PDFs ("Current opportunities"), else the file's name. A job description beside its posting is left out."""
    alone = [headings[r["url"]] for r in rows if not r["title"] and not JOB_DESCRIPTION.search(_file_words(r["url"]))]
    out = []
    for r in rows:
        name, above = _file_words(r["url"]), headings[r["url"]]
        described = bool(JOB_DESCRIPTION.search(name) or JOB_DESCRIPTION.search(r["said"]))
        if not r["title"]:
            r["title"] = above if above and alone.count(above) <= 1 and not GENERIC.fullmatch(above) else _file_title(r["url"])
        r["title"] = _tidy(r["title"])
        if not NOT_A_POSTING.search(r["title"]) and not NOT_A_POSTING.search(name):
            out.append((r, described, above))
    postings = {k for r, described, above in out if not described for k in (r["title"].lower(), above.lower())}
    kept = [r for r, described, above in out if not described or not {r["title"].lower(), above.lower()} & postings]
    return [{k: v for k, v in r.items() if k != "said"} for r in kept]


def _cut(title: str, source) -> str:
    """The title without what "title_prefix" and "title_suffix" name."""
    if source.get("title_prefix"):
        title = re.sub(rf"^(?:{source['title_prefix']})", "", title).strip()
    if source.get("title_suffix"):
        title = re.sub(rf"(?:{source['title_suffix']})$", "", title).strip(" -–—,") or title
    return title


def parse_listing(html: str, base_url: str, source) -> list:
    soup = BeautifulSoup(html, "html.parser")
    if source.get("links_in_data"):
        named = re.finditer(source["links_in_data"], html)
        soup = BeautifulSoup("".join(f'<a href="{source.get("links_prefix", "")}{m[1]}"></a>' for m in named), "html.parser")
    path, skip = re.compile(source["job_path"]), re.compile(source.get("skip_titles") or r"(?!)", re.I)
    where_listed = soup.select(source["list_selector"]) if source.get("list_selector") else [soup]
    if not where_listed:
        raise ParseError("the part of the careers page with the jobs was not found: the site layout may have changed")
    rows, headings, base = {}, {}, page_base(soup, base_url)
    for a in (a for part in where_listed for a in part.find_all("a", href=True)):
        url = canonical(absolute(base, a["href"].strip()).partition("#")[0])
        pdf = _is_pdf(url)
        url = url.partition("?")[0] if pdf or source.get("drop_query") else url    # "?sfvrsn=3a1e" only names the file's version
        if url.startswith("http://") and base_url.startswith("https://") and same_site(url, base_url):
            url = "https" + url[4:]                                  # its own old-style links (Johnston Group)
        where = urlsplit(url)
        if not url.startswith("https://") or not (where.hostname == source["job_host"] if source.get("job_host") else same_site(url, base_url)):
            continue
        if where.query and not (source.get("job_query") and re.search(source["job_query"], where.query)):
            continue
        if not path.search(where.path) or NEVER.search(where.path) or url == canonical(base_url):
            continue
        said = _text(a)
        if source.get("skip_rows") and (tr := a.find_parent("tr")) and re.search(source["skip_rows"], _text(tr), re.I):
            continue
        if pdf and not said and not a.find("img"):                   # a leftover of an older posting that nobody can see
            continue
        row = rows.setdefault(url, {"url": url, "job_id": None, "title": "", "category": None, "employment_status": None,
                                    "department": None, "closing_text": None, "closing_date": None})
        if source.get("row_selector") and (around := a.css.closest(source["row_selector"])):
            if source.get("row_closing") and (day := around.select_one(source["row_closing"])):
                row["closing_text"] = re.sub(r"^[^:]*:\s*", "", _text(day)) or None
                row["closing_date"] = french_day(row["closing_text"])
            if source.get("row_location"):
                row["location"] = re.sub(r"^(?:location|lieu|city|ville)\s*:\s*", "", _text(around.select_one(source["row_location"])).replace(" ,", ","), flags=re.I) or None
        if pdf:
            row["said"] = f"{row.get('said', '')} {said}".strip()
            headings.setdefault(url, "" if source.get("pdf_titles") == "file" else _heading_above(a, source.get("heading_selector")))
        if said and not (VAGUE_PDF if pdf else VAGUE).fullmatch(said) and len(said) > len(row["title"]):
            row["title"] = said
    if not rows and len(_text(soup)) < 200 and not (source.get("empty_text") and re.search(source["empty_text"], _text(soup), re.I)):
        raise ParseError(f'the careers page has no text ({says(soup)}): a robot check, or the site changed')
    for r in rows.values():                      # a link that says only "Learn more": the address names the job
        if r["url"] not in headings:
            r["title"] = _cut(r["title"] or urlsplit(r["url"]).path.rstrip("/").split("/")[-1].replace("-", " ").capitalize(), source)
    pages = [r for r in rows.values() if r["url"] not in headings]
    return [r for r in pages + _pdf_titles([r for r in rows.values() if r["url"] in headings], headings) if not skip.search(r["title"])]


def _posted(html):
    """The day the page was published, which most website systems state for search engines. Not used when the page was still
    being changed four months later: then it is an old page used again for a new posting (PHS: published 2024, changed 2026)."""
    def day(name, key):
        m = re.search(rf'property="article:{name}"[^>]*content="(\d{{4}}-\d\d-\d\d)', html) or \
            re.search(rf'"{key}"\s*:\s*"(\d{{4}}-\d\d-\d\d)', html)
        try:
            return date.fromisoformat(m[1]) if m else None
        except ValueError:
            return None
    published, changed = day("published_time", "datePublished"), day("modified_time", "dateModified")
    return published.isoformat() if published and (changed is None or (changed - published).days <= 120) else None


def parse_job_page(html: str, url: str, source) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    title = _text(soup.select_one(source.get("title_selector") or "h1")) or \
        re.split(rf" [|–] | - (?={re.escape(source.get('company') or '?')}$)", _text(soup.title))[0]
    shown = soup.select_one(source["location_selector"]) if source.get("location_selector") else None
    place = (shown.get(source["location_attribute"]) or "").strip() if shown and source.get("location_attribute") else _text(shown)
    if shown is not None and place and shown.find_parent(source.get("title_selector") or "h1") and title.endswith(place):
        title = title[:-len(place)].strip(" -–—,")        # "<h1>Agent(e) administratif(ve)<small>La Tuque</small></h1>"
    title = _cut(title, source)
    title = re.sub(r"\s*\((?:job|posting|competition) (?:id|no\.?|number|#):? ?[\w-]+\)\s*$", "", title, flags=re.I)
    if not place:                                         # Collage: "Full Time . Sudbury, ON . $60,000"
        place = next((_text(x) for x in soup.select(".ATS-commitment-and-location span") if any(resolve("", _text(x), "")[0].values())), None)
    for dot in soup.select(".ATS-bullet-point"):          # Collage: a drawn dot between "Full Time", "Remote" and the pay
        dot.replace_with(soup.new_tag("br"))
    body = soup.select(source["text_selector"]) if source.get("text_selector") else [soup.find("main") or soup.find("article")]
    for b in filter(None, body):
        for x in b.find_all(["script", "style", "nav", "form", "header", "footer", "noscript"]) + b.select(".author-block"):
            x.decompose()                                 # .author-block: about the employee who wrote the page (Greenpeace)
        for cell in b.find_all(["td", "th"]):
            cell.append(" ")                              # else a table row reads "Pay$76,583" (Northumberland Hills, Haliburton)
    text = "\n".join(filter(None, (html_to_text(str(b)).strip() for b in body if b))).strip()
    if len(text) < MIN_TEXT:
        raise ParseError("the job's text was not found in the page: the site layout may have changed")
    if source.get("skip_text") and re.search(source["skip_text"], text):
        raise html_pages.LeftOut(title)
    named = source.get("place_pattern") and re.search(source["place_pattern"], text, re.M)
    named = named[0].strip() if named else None
    in_title = source.get("place_in_title") and re.search(source["place_in_title"], title)
    in_title = next(filter(None, in_title.groups()), None) if in_title else None
    centres = (source.get("places") or {}).items()
    centre = next((town for part in (title, text[:400]) for name, town in centres if re.search(name, part or "", re.I)), None)
    found, _ = extract_fields(text)
    if (source.get("day_first") or source.get("month_first")) and not found.get("closing_date") and (
            m := re.match(r"(\d\d?)[/-](\d\d?)[/-](\d{4})\b", _said(text, "Closing Date", "Application Deadline", "Deadline", "Date limite pour postuler",
                                                                    "Date limite de candidature", "Date de fin d’affichage", "Date de fin d'affichage") or "")):
        try:
            day, month = (m[1], m[2]) if source.get("day_first") else (m[2], m[1])
            found.update(closing_date=date(int(m[3]), int(month), int(day)).isoformat(), closing_date_text=m[0])
        except ValueError:                                # not a day of the calendar: say nothing
            pass
    if not found.get("closing_date") and (m := re.search(r"(?mi)^Date d['’]affichage ?: ?.+? au (\d.*)$", text)) and french_day(m[1]):
        found.update(closing_date=french_day(m[1]), closing_date_text=m[1])       # "Date d'affichage : 10 décembre 2026 au 13 janvier 2027"
    status = found.get("employment_status") or ""
    said = _said(text, "Statut de l’employé", "Statut de l'emploi", "Type", "Job Type", "Employment Type", "Position Type", "Status", "Job Status")
    if NOT_THE_JOBS.fullmatch(status):
        status = ""
    return {"source_job_id": found.get("source_job_id"), "title": title or None, "category": None,
            "employment_status": status or (None if NOT_THE_JOBS.fullmatch(said or "") else said),
            "department": _said(text, "Department"), "classification": None, "location": centre or _place(text, place or named) or _place("", in_title),
            "salary_text": found.get("salary_text") or (m[0].strip() if (m := PAY_LINE.search(text)) else None),
            "posted_date": _posted(html), "closing_date": found.get("closing_date"),
            "closing_date_text": found.get("closing_date_text"), "text": text}


def recoded(fetch_fn, encoding):
    """The same fetch, with every web page turned into UTF-8 from the site's own older encoding."""
    def fetch_page(url, **options):
        got = fetch_fn(url, **options)
        if got.body[:5] == b"%PDF-":
            return got
        return replace(got, body=got.body.decode(encoding, errors="replace").encode("utf-8"))
    return fetch_page


def _pdf_lines(got) -> str:
    try:
        text, _ = pdf_to_text(got.body)
    except ExtractError as e:
        raise ParseError(str(e)) from e
    if not text:
        raise ParseError("the PDF has no text (it may be a scan)")
    return "".join(f"<p>{escape(line)}</p>" for line in text.splitlines())


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, delay=1.0, **kw):
    titles = {}
    if source.get("encoding"):
        fetch_fn = recoded(fetch_fn, source["encoding"])

    def listing(html, base):
        rows = parse_listing(html, base, source)
        pages = [source["more_pages"].replace("{page}", str(n)) for n in range(2, MAX_LIST_PAGES + 1)] if source.get("more_pages") and rows else []
        others = source.get("more_urls", [])
        for n, url in enumerate(others + pages, 2):
            if not robots_fn(url):
                raise ParseError(f"robots.txt does not allow page {n} of the job list")
            sleep(max(delay, float(source.get("crawl_delay", 0))))
            try:
                page = fetch_fn(url, expect="html")
            except FetchError as e:
                raise ParseError(f"page {n} of the job list could not be read: {e}") from e
            known = {r["url"] for r in rows}
            new = [r for r in parse_listing(page.body.decode("utf-8", errors="replace"), page.final_url or url, source) if r["url"] not in known]
            if not new and url not in others:
                break
            rows += new
        titles.update({r["url"]: r["title"] for r in rows})
        return rows

    def get(url, **options):
        """A PDF becomes a plain page with the link's title and the PDF's text, so it is read like the others."""
        if url not in titles:
            return fetch_fn(url, **options)
        if _is_pdf(url):
            got = fetch_fn(url, expect="pdf")
            return replace(got, body=f"<h1>{escape(titles[url])}</h1><main>{_pdf_lines(got)}</main>".encode("utf-8"))
        got = fetch_fn(url, **options)
        if not source.get("pdf_on_page"):
            return got
        soup = BeautifulSoup(got.body.decode("utf-8", errors="replace"), "html.parser")
        part = (soup.select_one(source["text_selector"]) if source.get("text_selector") else None) or soup.find("main") or soup
        links = [canonical(absolute(url, a["href"].strip())) for a in part.find_all("a", href=True)]
        named = source["pdf_on_page"] if isinstance(source["pdf_on_page"], str) else None
        links = [u for u in links if (re.search(named, u) if named else _is_pdf(u))
                 and (same_site(u, url) or urlsplit(u).hostname == source.get("pdf_host"))
                 and not NOT_A_POSTING.search(_file_words(u))]
        links.sort(key=lambda u: bool(JOB_DESCRIPTION.search(_file_words(u))))         # the posting before the job description
        if links and robots_fn(links[0]):
            sleep(max(delay, float(source.get("crawl_delay", 0))))
            try:
                part.append(BeautifulSoup(_pdf_lines(fetch_fn(links[0], expect="pdf")), "html.parser"))
            except ParseError:                       # a scan: what the page itself says is still read
                pass
            except FetchError as e:
                if "expected a PDF" not in str(e):   # a Word file is left out too; a failed download is tried again
                    raise
        return replace(got, body=str(soup).encode("utf-8"))

    def job(html, url):
        plain = {k: v for k, v in source.items() if not k.endswith("_selector")} if _is_pdf(url) else source
        return parse_job_page(html, url, plain)
    site = SimpleNamespace(ParseError=ParseError, DROP_MISSING=True, parse_listing=listing, parse_job_page=job)
    return html_pages.fetch_source(site, source, out_root, fetch_fn=get, robots_fn=robots_fn, sleep=sleep, delay=delay, **kw)
