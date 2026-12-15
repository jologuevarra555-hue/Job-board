"""Extraction for https://vpd.ca/join-us/civilian-careers/

The page has no structured job data and no API. Under a heading "Current Job Opportunities",
sub-headings ("Temporary / Casual", "Permanent") are followed by links to one PDF per posting.
So: read the listing for (title, section, PDF link), then read each PDF for its text.
No HTTP happens here: this module only turns bytes/HTML into data."""
import io
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from bs4 import BeautifulSoup
from pypdf import PdfReader

from ..urls import absolute, canonical, same_site

SECTION_HEADING = "current job opportunities"
HEADING = re.compile(r"^h[1-6]$")
MAX_PAGES = 20
MAX_CHARS = 60_000


class ParseError(Exception):
    pass


class ExtractError(Exception):
    pass


@dataclass
class PostingRef:
    title: str
    url: str
    section: "str | None"


def _clean(text: str) -> str:
    return " ".join(text.split())


def _is_pdf_link(a) -> bool:
    return urlsplit(a.get("href", "")).path.lower().endswith(".pdf")


def parse_listing(html: str, base_url: str) -> list:
    soup = BeautifulSoup(html, "html.parser")
    start = next((h for h in soup.find_all(HEADING)
                  if SECTION_HEADING in _clean(h.get_text(" ")).lower()), None)
    if start is None:
        raise ParseError("heading 'Current Job Opportunities' not found: the page layout may have changed")
    level = int(start.name[1])
    section, seen, refs = None, set(), []
    for el in start.find_all_next(["h1", "h2", "h3", "h4", "h5", "h6", "a"]):
        if HEADING.match(el.name):
            if int(el.name[1]) <= level:      # next top-level heading: the job section is over
                break
            if not any(_is_pdf_link(a) for a in el.find_all("a", href=True)):
                section = _clean(el.get_text(" ")) or section
            continue
        if not el.get("href") or not _is_pdf_link(el):
            continue
        title = _clean(el.get_text(" "))
        url = canonical(absolute(base_url, el["href"]))
        if not title or url in seen or not same_site(url, base_url):
            continue
        seen.add(url)
        refs.append(PostingRef(title=title, url=url, section=section))
    return refs


def pdf_to_text(body: bytes):
    """Returns (text or None, page count). None means the PDF has no extractable text
    (for example a scan); that is reported, never guessed around."""
    try:
        reader = PdfReader(io.BytesIO(body))
        if reader.is_encrypted and not reader.decrypt(""):
            raise ExtractError("PDF is password protected")
        pages = len(reader.pages)
        parts = [(p.extract_text() or "") for p in reader.pages[:MAX_PAGES]]
    except ExtractError:
        raise
    except Exception as e:  # pypdf raises many different errors on damaged files
        raise ExtractError(f"could not read PDF: {e}") from e
    text = re.sub(r"[ \t]+", " ", "\n".join(parts))
    text = re.sub(r"\n\s*\n+", "\n\n", text).strip()
    return (text[:MAX_CHARS] or None), pages
