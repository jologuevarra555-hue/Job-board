"""Leaves out dangerous job sites and tells the owner ("How pages may be read" in docs/HANDOFF.md). Two checks, for every way a page is read:

 * arrived(): a site that sends the reader on to an address that is not the employer's own site or hiring system is not read;
 * known_bad(): each site's name is looked up once a run with Cloudflare's malware-blocking name service (1.1.1.2, free, no account).
   It answers 0.0.0.0 for a site reported for viruses or phishing. Only the site's name is sent. When the service cannot be
   reached, reading goes on (the other checks still hold) and the run says so.

A refused employer keeps its saved jobs. The reason goes to data/unsafe_sites.json (note()), which the owner sees on the private
dashboard (Collection health) and in the Publish site run (to_review()). When the employer is read well again, the note goes by itself.
Which employer is being read is known per thread (reading()): several are read at a time. Outside a collection nothing is checked or
looked up, so tests stay off the internet. Broken certificates and private addresses: fetch.py and public_web.py."""
import contextvars
import json
import threading
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from urllib.parse import quote, urlsplit
from urllib.request import Request

from .public_web import urlopen
from .storage import read_json, write_json_atomic
from .trust import trusted_host

UNSAFE = "unsafe site"            # in every reason; scrapling_fetch.worth_backing_up() never tries such an address again
NOTES = Path("data") / "unsafe_sites.json"
LOOKUP = "https://security.cloudflare-dns.com/dns-query?type=A&name="
GIVE_UP = 5                       # failed lookups before the rest of the run goes without
# Where employers' own sites keep their files (Squarespace, Wix, Google Drive, ...): a document may come from there, a page may not.
FILE_HOSTS = ("squarespace.com", "squarespace-cdn.com", "amazonaws.com", "cloudfront.net", "windows.net", "azureedge.net",
              "googleusercontent.com", "docs.google.com", "drive.google.com", "sharepoint.com", "website-files.com", "wixstatic.com",
              "ctfassets.net", "cloudinary.com", "wsimg.com", "wasabisys.com", "filesusr.com")
DOCUMENT = (b"%PDF-", b"PK\x03\x04", b"\xd0\xcf\x11\xe0")        # PDF, Word (.docx), old Word (.doc: the readers never open it)
# Names that many different owners share, so the part before them counts too ("a.gov.on.ca" and "b.gov.on.ca")
SHARED = {"gc", "gov", "gouv", "co", "com", "org", "net", "edu", "ac",
          "ab", "bc", "mb", "nb", "nf", "nl", "ns", "nt", "nu", "on", "pe", "qc", "sk", "yk"}

_source = contextvars.ContextVar("source", default=None)
_lock = threading.Lock()
_state = {"on": False, "failed": 0}
_answers: dict = {}
_refused: dict = {}               # source id: why something of it was not read this run (one page, or the whole list)


def turn_on() -> None:
    """Called when collection runs as a program (as scrapling_fetch.turn_on_backup)."""
    _state.update(on=True, failed=0)


def reset() -> None:
    """For tests."""
    _state.update(on=False, failed=0)
    _answers.clear()
    _refused.clear()


@contextmanager
def reading(source):
    token = _source.set(source)
    try:
        yield
    finally:
        _source.reset(token)


def source_id() -> str:
    """The employer being read now ("" = none)."""
    return (_source.get() or {}).get("id", "")


def _host(url) -> str:
    try:
        return (urlsplit(url).hostname or "").rstrip(".").lower()
    except (ValueError, TypeError, AttributeError):
        return ""


def _under(host, domain) -> bool:
    return host == domain or host.endswith("." + domain)


def _family(host) -> str:
    """The part of a name one owner has: "careers.city.ca" -> "city.ca", "www.x.gov.on.ca" -> "x.gov.on.ca"."""
    parts = host.split(".")
    n = 2
    while n < len(parts) and parts[-n] in SHARED:
        n += 1
    return ".".join(parts[-n:])


def _named(source) -> set:
    """Every site that the employer's entry in sources.json names itself (the owner's list, not the page's word)."""
    found, todo = set(), [source]
    while todo:
        v = todo.pop()
        if isinstance(v, dict):
            todo += v.values()
        elif isinstance(v, (list, tuple)):
            todo += v
        elif isinstance(v, str) and "." in v and " " not in v:
            found.add(_host(v if "://" in v else "https://" + v))
    return found - {""}


def refuse(url, why):
    from .fetch import FetchError
    if source := _source.get():
        _refused.setdefault(source.get("id"), why)
    raise FetchError(f"{url}: {UNSAFE} ({why}). Not read")


def arrived(url, final, body=b"") -> None:
    """FetchError when `url` ended at `final`, somewhere that is not the employer's. Nothing is asked of a robots.txt: it is only rules."""
    source, asked, got = _source.get(), _host(url), _host(final)
    if source is None or not got or got == asked or urlsplit(url).path == "/robots.txt" or source.get("links_vetted_by_source"):
        return
    if _family(got) == _family(asked) or trusted_host(got, source) or any(_under(got, h) for h in _named(source)):
        return
    if body.startswith(DOCUMENT) and any(_under(got, h) for h in FILE_HOSTS):
        return
    refuse(url, f"it sends the reader on to {got}, which is not the employer's own site or a known hiring system")


def _ask(host, opener=urlopen) -> bool:
    req = Request(LOOKUP + quote(host), headers={"Accept": "application/dns-json", "User-Agent": "job-pipeline/0.1"})
    with opener(req, timeout=10) as r:
        doc = json.loads(r.read(100_000))
    return any(a.get("type") == 1 and a.get("data") == "0.0.0.0" for a in doc.get("Answer") or [])


def known_bad(url, *, ask=None) -> None:
    """FetchError when the site is on the list of sites reported for viruses or phishing."""
    host = _host(url)
    if not _state["on"] or not host or host == _host(LOOKUP):
        return
    if host not in _answers:
        if _state["failed"] >= GIVE_UP:
            return
        try:
            bad = (ask or _ask)(host)
        except Exception as e:  # noqa: BLE001 - whatever went wrong with the lookup, it says nothing about the site
            with _lock:
                _state["failed"] += 1
                if _state["failed"] == GIVE_UP:
                    print("::warning title=Dangerous-site list not reachable::Sites were read without looking them up in "
                          f"Cloudflare's list for the rest of this run ({type(e).__name__}).", flush=True)
            return
        _answers[host] = bad
    if _answers[host]:
        refuse(url, f"{host} is reported for viruses or phishing")


# ------------------------------------------------------------------ telling the owner
def dangerous(message) -> str | None:
    """What to tell the owner about a failed reading, or None when it was an ordinary failure."""
    message = str(message or "")
    if UNSAFE in message:
        return message.split(UNSAFE + " (", 1)[-1].split("). Not read")[0][:300]
    if "CERTIFICATE_VERIFY_FAILED" in message or "ERR_CERT_" in message:
        return "its security certificate is broken"
    if "not a public web address" in message:
        return "it points to a private address"
    return None


def note(root, results) -> None:
    """results: (source id, whether it was read well, message) of this run. An employer that was not read this time keeps its note."""
    path = Path(root) / NOTES
    old = read_json(path, default=None) or {}
    new = dict(old)
    for sid, ok, message in results:
        if why := _refused.get(sid) or (None if ok else dangerous(message)):
            new[sid] = {"why": why, "since": (old.get(sid) or {}).get("since") or date.today().isoformat()}
        elif ok:
            new.pop(sid, None)
    if new != old:
        write_json_atomic(path, dict(sorted(new.items())))


def to_review(root) -> list:
    """The note for the owner, in the form of site_data.advice."""
    try:
        found = read_json(Path(root) / NOTES, default=None) or {}
        lines = [f"{sid}: {row['why']} (since {row['since']})" for sid, row in found.items()]
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return []
    if not lines:
        return []
    return [{"title": "Job sites or pages not read because they may be unsafe",
             "why": f"{len(lines)}: {'; '.join(lines[:8])}{'; and more' if len(lines) > 8 else ''}. Their saved jobs are kept but may be "
                    "out of date. If an address is really the employer's, ask a chat to check it and add it to \"also_official\" for that employer."}]
