"""Why a page was not read, sorted by cause, so failures can be counted and the cause that stops the most employers comes first.

    cause("https://www.x.ca/: HTTP 404")   -> "page not there"

Only our own error texts are looked at (fetch.py, site_check.py, and the owner's scraper's jobs/door.py), never words of a page."""
import re

LOOKUP = "no answer from the name service"      # says nothing about the website: ask again soon
NO_NAME = "no such website"
MOVED = "moved to another website"
CERTIFICATE = "broken certificate"

CAUSES = [(name, re.compile(pattern, re.I)) for name, pattern in (      # the first that fits
    ("our own fault", r"safety gateway does not answer|request budget used up"),
    (LOOKUP, r"could not be looked up"),
    (NO_NAME, r"could not be found"),
    (MOVED, r"it sends the reader on to "),
    (CERTIFICATE, r"security certificate is not in order|CERTIFICATE_VERIFY_FAILED|ERR_CERT_"),
    ("not safe", r"stopped for safety|unsafe site|not a public web address|orders? for an AI|steer an AI"),
    ("robot check", r"robot check"),
    ("too many requests", r"HTTP 429"),
    ("page not there", r"HTTP 4(?:04|10)\b"),
    ("refused us", r"HTTP 4\d\d"),
    ("the site has a fault", r"HTTP 5\d\d"),
    ("somebody else's job list", r"the feed holds jobs of \d+ employers"),
    ("its job list has another form", r"(?:site|layout|format) may have changed|own careers site now|did not apply the filter|no place in the site's own filter|safety limit|"
                                      r"readable job data|not a plain feed|not valid XML|No jobs? (?:was|were|document)"),
    ("no connection", r"tunnel failed|TUNNEL_CONNECTION|timed? ?out|connection|SSL|refused|reset|unreachable|redirects"),
    ("not a web page", r"larger than|expected (?:HTML|a PDF)|cannot be read|could not be unpacked"),
)]
_MOVED_TO = re.compile(r"it sends the reader on to ([a-z0-9.-]+\.[a-z]{2,24}),", re.I)


def split(problem: str) -> tuple:
    """(address, reason) of "https://www.x.ca/: HTTP 404". The address is "" when the text begins with none."""
    m = re.match(r"(https?://\S*?):?\s+(.*)", problem or "", re.S)
    return (m[1], m[2]) if m else ("", problem or "")


def cause(problem: str) -> str:
    reason = re.sub(r"https?://\S+", "", split(problem)[1])       # an address may hold any word
    return next((name for name, pattern in CAUSES if pattern.search(reason)), "something else")


def moved_to(problem: str) -> str:
    """The site that the reader was sent on to, when that was the reason."""
    m = _MOVED_TO.search(split(problem)[1])
    return m[1].lower() if m else ""
