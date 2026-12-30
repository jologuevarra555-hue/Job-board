"""Organizations whose careers page links to one document per job: a PDF or a Word file, with no page of text for it. One
reader for all of them; what differs is said in sources.json:

    {"id": "example", "company": "Example Society", "adapter": "pdf_list", "url": "https://example.org/careers/",
     "list_selector": ".entry-content", "enabled": true}

 * "list_selector" (CSS): the part of the page that holds the jobs. Without it: the page without its menus and footer.
 * "doc_path": a pattern for the address of a job's document. Without it: every link to a .pdf or .docx file.
 * "skip_links": a pattern for documents that are not jobs, found in their address or link text ("annual report").
 * "title_selector" (CSS, default: any heading): where the title stands when the link says only "Click here": the nearest
   such element above the link. When the link names the job, the link's own words are the title.
 * "title_from": "file" when the document's name says the job better than the page does ("2026-Warming-Centre-Cleaner.pdf" under a
   button "How to Apply"), or "document" when only the document itself names it ("Position: ...").
 * "title_pattern", with "title_from": "document": a pattern whose first group is the job's name in the document, when no "Position:"
   line gives it (Angel Foundation for Learning: "APPLICATIONS ARE INVITED FOR THE POSITION OF", the name on the next line).
 * "job_selector" (CSS): for a page of cards, where the title may stand below the link: each card is read by itself. A card
   can also be one big link with the title, town and hours in it (Water First).
 * "places": {"Balsillie Branch": "Peterborough, ON"}, for an organization with branches in several towns: the town of the branch
   (a pattern) that the start of the document names (YMCA of Central East Ontario).
 * "row_closing", with "job_selector": a pattern whose first group is the last day a card names ("Closing date: (.+)"). It goes before
   the document's own, which may also give an earlier day for the employer's staff (Sunshine Coast Regional District).
 * "pay_pattern": a pattern whose first group is the pay in the document, where other amounts stand near it; without a match, no pay.
 * "title_prefix" and "title_suffix": patterns cut from the start ("Competition 26-80 – ", "39-") and the end of titles.
 * "pages", "skip_titles", "empty_text": as in one_page.py and listed_jobs.py.
A page made with WordPress Download Manager (Town of Bonnyville) needs no setting: its "Download" buttons carry the document's address
in "data-downloadurl", and the title stands above the button.
The text is the document's own. A scan (a picture of text) is reported as unreadable, never guessed at, and so is the old
Word format (.doc). A document kept on another host (a website builder's file store) is read from there, but visitors are
sent to the careers page, on the organization's own site. Page and document are only read where robots.txt allows it.
No HTTP happens in the parse functions."""
import io
import re
import time
import zipfile
from urllib.parse import quote, unquote, urlsplit
from xml.etree import ElementTree

from bs4 import BeautifulSoup

from ..extract import extract_fields
from ..fetch import FetchError, fetch as default_fetch, robots_allows as default_robots
from ..locations import REGIONAL, resolve
from ..urls import absolute, page_base, same_site
from . import listed_jobs
from .listed_jobs import ParseError
from .own_pages import _file_title, _place, _said, _text, place_of_part, says
from .vpd_civilian import ExtractError, pdf_to_text

DOCUMENT = r"\.(?:pdf|docx?)$"
DOWNLOAD = re.compile(r"(?:^|&)wpdmdl=\d+")           # WordPress Download Manager: /download/<name>/?wpdmdl=<number>
MIN_TEXT = 200                       # shorter than this is a cover page or a scan with a stamp, not a posting
MAX_TITLE = 150                      # a longer text above a link describes the job, it does not name it
MAX_UNPACKED = 20_000_000            # a Word file is a zip: never unpack more than this
WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_ACTION = (r"(?:please )?(?:click|tap)?(?: ?here)?(?: ?(?:to|for))? ?(?:view|see|read|learn|find out|download|open|get)?"
           r"(?: ?(?:the|this|our|of|a|an|full|complete|more|further|about|(?:and|&|\+|to) apply|job|position|opportunity|posting|offer|description|(?:for )?details?|information|"
           r"info|role|\(?pdf\)?|\(?docx?\)?|word|version|here|file|in|english))*")
_FRENCH = r"(?:cliquez ici|voir|lire|télécharge[rz]|consulte[rz]|en savoir plus)(?: (?:plus|ici|le|la|l['’](?:offre|annonce)|poste|offre|annonce|pdf|description|complète|du|d['’]emploi))*"
_SECTION = (r"(?:(?:our|current(?:ly)?|open|available|job|employment|career|staff|work|join|at|the|team|hiring) ?)*"
            r"(?:positions?|openings?|offers?|opportunit(?:y|ies)|listings?|careers?|jobs?|postings?|vacanc(?:y|ies))(?: available)?|about (?:this|the) (?:role|job|position)")
_WHEN = r"(?:closing|application|posting|posted|deadline)(?: (?:date|deadline|closes|on|by))*\s*:?.{0,30}"
_NUMBER = r"(?:(?:job )?(?:posting|id|competition|file|ref)\W*)?#?(?=[\w-]*\d)[A-Z0-9-]+"
# not a job's title: "Click here", a section's heading ("Open Positions"), a bare number ("Job Posting #2003")
VAGUE = re.compile(rf"\W*(?:{_ACTION}|{_FRENCH}|{_SECTION}|{_WHEN}|{_NUMBER})\W*", re.I)
NUMBERED = re.compile(r"^((?:20)?2\d-\d{2,4}[A-Z]?(?![a-z]))\s*[-–—:]*\s*(?=\D)")      # "2026-096 – Case Manager", "26-14 Cook": the competition's number
APPLY_BY = re.compile(r"[\s\-–—|:(]*\bapply (?:by|before) ([^)]*\d{4})\)?\s*$", re.I)
# words after the title that only say what the link does: "GIS Coordinator View PDF"
TAIL = re.compile(r"[\s\-–—|:]*(?:\(?\b(?:view|download|open|read)\b(?: the| full| job)*(?: posting| description| details)?(?: ?\(?pdf\)?)?|"
                  r"\((?:pdf|docx?)[^)]*\)|\bpdf|:? word document|\.pdf|\.docx?)\s*$", re.I)
# what a title carries besides the title: "Position: ...", "... | Deadline: December 15, 2026", "... (Office: 8210 Yellowhead Trail NW)"
LABEL = re.compile(r"^(?:\**new\**|job title|position title|position|job posting|careers?|offre d['’]emploi|now hiring|we(?:['’]re| are) hiring)\s*[:–—-]\s*", re.I)
EXTRA = re.compile(r"[\s|–—-]*(?:[–—-] ?\d+ (?:(?:full|part)[- ]time )?(?:positions?|openings?)(?: available)?|"
                   r"\((?:office|location)\s*:[^)]*\)|\([^()]*\d[^()]*\b(?:street|avenue|ave|road|trail|drive|blvd|boulevard)\b[^()]*\)|"
                   r"\((?:job description attached|internal ?(?:/|&|and) ?external|external|internal/external posting)\)|"
                   r"(?:\||[–—-]) ?(?:application )?(?:deadline|closing date|closes)\b.*|"
                   r"[–—-] ?(?:january|february|march|april|may|june|july|august|september|october|november|december|"
                   r"jan|feb|mar|apr|jun|jul|aug|sept?|oct|nov|dec)\.? 20\d\d)[\s.]*$", re.I)
# a second label on the same line of a document: "Status: Casual  Program: Legacy Manor  Start Date: ASAP"
NEXT_LABEL = re.compile(r"\s+(?:program|(?:hourly |pay )?rate|rate range|rate of pay|wages?|salary|start(?:ing)? date|status|location|department|reports to|"
                        r"supervisor|hours|closing date|posting (?:date|no\.?|number)|deadline(?: to apply)?|current vacancy|pay band|union|job title|position)\s*:.*$", re.I)


def tidy_title(title: str) -> str:
    """Only the job's name, without what the page puts around it."""
    title, before = title or "", None
    while title != before:                                    # one title can carry several of these
        before = title
        title = EXTRA.sub("", LABEL.sub("", title)).strip(" –—|:")
    return re.sub(r"\s+Job Posting(?=\s*(?:[–—-]|$))", "", title)


def _value(text):
    """The first value of a line that holds several: "Permanent Full -Time Program: Maintenance" says "Permanent Full-Time"."""
    return re.sub(r"\b(full|part) ?- ?time\b", r"\1-time", NEXT_LABEL.sub("", text), flags=re.I) if text else text


def _pay(found, text):
    """The pay without the labels after it ("$41.15 - $58.98 Posting Date: December 22"), or what a line like "Rate of Pay: $26.80" says."""
    pay = found or next((v for v in (_said(text, "Rate of Pay", "Pay Band", "Pay Rate", "Wage") or "",) if "$" in v), None)
    cut = _value(pay)
    return re.sub(r"^[A-Z]*\d+; ?(?=\$)", "", cut) if cut and "$" in cut else pay         # "NU09; $38.08 to $45.98"


def _town(text: str, employer: str = ""):
    """The place a "Location" line names, without the labels that follow it: "Location: Abbotsford Hourly Rate: $25.15". A town's
    name that several provinces have counts when the employer works in one of them ("home": "BC" in sources.json)."""
    text = re.sub(r"^[ \t]*((?:Work )?Location\s*:.*)$", lambda m: NEXT_LABEL.sub("", m[1]), text, flags=re.I | re.M)
    said, code = _said(text, "Location", "Work Location"), REGIONAL.get(employer)
    return _place(text) or (said if said and code and any(resolve("", f"{said}, {code}", "")[0].values()) else None)


def place_in_title(title: str):
    """"Cook - Relief - Rosewood, Surrey, BC (#26-RS-045)" names its town in the last part that is a place."""
    parts = re.split(r" [-–—|] ", re.sub(r"\s*\([^)]*\d[^)]*\)\s*$", "", title or ""))
    return next((p for p in reversed(parts[1:]) if place_of_part(p)), None)


def docx_to_text(body: bytes) -> str:
    """The paragraphs of a Word file."""
    try:
        with zipfile.ZipFile(io.BytesIO(body)) as z:
            if z.getinfo("word/document.xml").file_size > MAX_UNPACKED:
                raise ParseError("the Word file is too large to read")
            with z.open("word/document.xml") as f:
                xml = f.read(MAX_UNPACKED + 1)
        if len(xml) > MAX_UNPACKED or b"<!DOCTYPE" in xml or b"<!ENTITY" in xml:
            raise ParseError("the Word file could not be read safely")
        root = ElementTree.fromstring(xml)
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError, RuntimeError, NotImplementedError, EOFError) as e:
        raise ParseError(f"could not read the Word file: {e}") from e
    lines = []
    for p in root.iter(WORD + "p"):
        words = "".join(t.text or "" if t.tag == WORD + "t" else " " for t in p.iter() if t.tag in (WORD + "t", WORD + "tab", WORD + "br"))
        bullet = p.find(f"{WORD}pPr/{WORD}numPr") is not None
        lines.append(("- " if bullet and words.strip() else "") + " ".join(words.split()))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def document_text(body: bytes) -> str:
    """A job document's text, whichever kind it is. The file itself says so, not its name."""
    if body.startswith(b"%PDF-"):
        try:
            text = pdf_to_text(body)[0]
        except ExtractError as e:
            raise ParseError(str(e)) from e
    elif body.startswith(b"PK\x03\x04"):
        text = docx_to_text(body)
    elif body.startswith(b"\xd0\xcf\x11\xe0"):
        raise ParseError("the posting is in the old Word format (.doc), which is not read")
    else:
        raise ParseError("the link leads to something that is not a PDF or Word file")
    if len(text or "") < MIN_TEXT:
        raise ParseError("the document has no readable text (a scan?)")
    return text


def _name_of(link) -> str:
    """".../2026-Overnight-Warming-Centre-Cleaner.pdf" -> "Overnight Warming Centre Cleaner"."""
    words = _file_title(re.sub(r"(?i)\.docx?(?=(?:\.pdf)?$)", "", link))
    words = re.sub(r"(?i)^(?:job )?posting[\s-]+", "", words)
    words = re.sub(r"(?i)[\s-]*\b(?:job )?(?:description|posting|ad)s?$", "", words).strip()
    return words[:1].upper() + words[1:]


def parse_listing(html: str, url: str, source) -> list:
    soup = BeautifulSoup(html, "html.parser")
    base = page_base(soup, url)
    for x in soup.find_all(["script", "style", "nav", "header", "footer", "noscript"]):
        if not (x.name == "header" and x.find_parent("article")):
            x.decompose()
    for button in soup.select('a[data-downloadurl], a[href*="wpdmdl="]'):      # its "refresh" number is a new one at every visit
        button["href"] = re.sub(r"[?&]refresh=[^&#]*", "", button.get("data-downloadurl") or button["href"])
    parts = soup.select(source["list_selector"]) if source.get("list_selector") else [soup]
    path = re.compile(source.get("doc_path") or DOCUMENT, re.I)
    skip = re.compile(source.get("skip_links") or r"(?!)", re.I)
    heads = source.get("title_selector") or "h1, h2, h3, h4, h5, h6"
    rows, order, last_day = {}, {}, {}

    def is_document(link):
        s = urlsplit(link)
        return bool(path.search(s.path) or DOWNLOAD.search(s.query))
    if source.get("job_selector"):
        for card in soup.select(source["job_selector"]):
            title = next((t for t in map(_text, card.select(heads)) if t and not VAGUE.fullmatch(t)), "")
            day = source.get("row_closing") and re.search(source["row_closing"], _text(card))
            for el in [card] if card.name == "a" and card.get("href") else card.find_all("a", href=True):
                link = absolute(base, el["href"].strip()).partition("#")[0]
                if link.startswith("http://") and same_site(link, url):      # TravelBrands: old links to its own, now secure, site
                    link = "https" + link[4:]
                if link.startswith("https://") and is_document(link) and not skip.search(unquote(link)):
                    link = quote(link, safe="%/:?&=~+,;@!$'()*")
                    if link not in rows:                  # a second job that links to the first one's document by mistake
                        rows[link], order[link] = title, ""
                        last_day[link] = day[1].strip() if day else None
                    break
        parts = []
    for part in parts:
        marks = {id(el) for el in part.select(heads)}
        above = ""
        for el in part.find_all(True):
            if id(el) in marks:
                words = _text(el)
                if words and len(words) <= MAX_TITLE and not VAGUE.fullmatch(words):
                    above = words
            if el.name != "a" or not el.get("href"):
                continue
            link = absolute(base, el["href"].strip()).partition("#")[0]
            if link.startswith("http://") and same_site(link, url):      # an old link to its own, now secure, website
                link = "https" + link[4:]
            link, words = quote(link, safe="%/:?&=~+,;@!$'()*"), _text(el)       # some file names hold spaces
            if not link.startswith("https://") or not is_document(link) or skip.search(unquote(link)) or skip.search(words):
                continue
            title = "" if VAGUE.fullmatch(words) else TAIL.sub("", words).strip(" -–—|:")
            if link in rows:                                  # one job linked twice: by its name and by a button
                rows[link] = rows[link] or title
                continue
            rows[link], order[link] = title, above
    out, seen = [], set()
    for link, title in rows.items():
        same = (title, re.sub(r"\.\w+$", "", link))
        if same in seen:                                      # one posting as a PDF and as a Word file
            continue
        seen.add(same)
        title = {"file": _name_of(link), "document": ""}.get(source.get("title_from"), title or order[link])
        if source.get("title_prefix"):
            title = re.sub(rf"^(?:{source['title_prefix']})", "", title or "").strip()
            title = title[:1].upper() + title[1:]
        if source.get("title_suffix"):
            title = re.sub(rf"(?:{source['title_suffix']})$", "", title or "").strip()
        number, by = NUMBERED.match(title), APPLY_BY.search(title)
        title = tidy_title(APPLY_BY.sub("", NUMBERED.sub("", title)).strip(" +–—|:"))
        out.append({"url": link, "posting_url": link if same_site(link, url) else url, "title": title or None,
                    "job_id": number[1] if number else None, "closing_text": last_day.get(link) or (by[1] if by else None), "card_closing": bool(last_day.get(link))})
    return out


def parse_document(body: bytes, row: dict, places=None, employer="", title_pattern=None, pay_pattern=None) -> dict:
    text = document_text(body)
    branch = next((place for name, place in (places or {}).items() if re.search(name, text[:400], re.I)), None)
    found, _ = extract_fields(text)
    named = title_pattern and re.search(title_pattern, text[:2000], re.S)
    title = row.get("title") or (re.sub(r"\s+", " ", named[1]).strip() if named else "") or \
        tidy_title(_value(_said(text, "Position Title", "Job Title", "Position", "Title")))
    pay = pay_pattern and re.search(pay_pattern, text)
    if row.get("closing_text") and (row.get("card_closing") or not found.get("closing_date")):
        found.update({k: v for k, v in extract_fields(f"Closing date: {row['closing_text']}")[0].items() if k.startswith("closing_date")})
    if not title or VAGUE.fullmatch(title):
        raise ParseError("neither the careers page nor the document names the job")
    return {"title": title, "text": text, "location": branch or _value(_town(text, employer)) or place_in_title(title), "department": _said(text, "Department"),
            "employment_status": _value(found.get("employment_status") or _said(text, "Employment Type", "Job Type", "Position Type", "Status")),
            "salary_text": (re.sub(r"(?<=\$) | (?=\d,\d{3}\b)(?<=\d )", "", " ".join(pay[1].split())) if pay else None) if pay_pattern else _pay(found.get("salary_text"), text), "closing_date": found.get("closing_date"),
            "closing_date_text": found.get("closing_date_text")}


def fetch_source(source, out_root, *, fetch_fn=default_fetch, robots_fn=default_robots, sleep=time.sleep, limit=None,
                 delay=1.0):
    from ..run import RunResult      # imported here to avoid a circular import
    get = listed_jobs.polite(fetch_fn, robots_fn, sleep, max(delay, float(source.get("crawl_delay", 1))))
    rows, sha, unread = {}, None, []
    try:
        for url in [source["url"], *source.get("pages", [])]:
            got = get(url, expect="html")
            sha = sha or got.sha256
            page = got.body.decode("utf-8", errors="replace")
            found = parse_listing(page, got.final_url or url, source)
            rows.update({r["url"]: r for r in found if r["url"] not in rows})
            if not found and not (source.get("empty_text") and re.search(source["empty_text"], page, re.I)):
                soup = BeautifulSoup(page, "html.parser")
                unread.append(f"no job document was found on {url}: the site layout may have changed" if len(_text(soup)) >= 200 else
                              f"the careers page {url} has no text ({says(soup)}): a robot check, or the site changed")
    except FetchError as e:
        kind = "blocked_by_robots" if "robots.txt" in str(e) else "fetch_failed"
        return RunResult(kind, f"{e}. Saved postings were kept unchanged.")
    if not rows and unread:
        return RunResult("parse_failed", f"{unread[0]}. Saved postings were kept unchanged.")
    if not rows:
        return RunResult("no_postings_found", "The page says there are no openings. Not treating that as 'all closed'. "
                                              "Saved postings were kept unchanged.")

    def read(row):
        # said to be a PDF: a robot check in its place is then read again by the backup (Sunshine Coast, Saint-Lambert)
        kind = {"expect": "pdf"} if source.get("read_anyway") and urlsplit(row["url"]).path.lower().endswith(".pdf") else {}
        return parse_document(get(row["url"], **kind).body, row, source.get("places"), source["id"], source.get("title_pattern"), source.get("pay_pattern"))

    return listed_jobs.save(source, out_root, list(rows.values()), read=read,
                            listing_sha=sha, complete=not unread, limit=limit, note="".join(f" {e}." for e in unread))
