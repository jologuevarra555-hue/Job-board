"""URL helpers. The canonical URL is the identity of a posting when the source has no job ID."""
from urllib.parse import parse_qsl, quote, urlencode, urljoin, urlsplit, urlunsplit

TRACKING_KEYS = {"fbclid", "gclid", "ref", "source"}


def absolute(base: str, href: str) -> str:
    return urljoin(base, href.strip())


def page_base(soup, url: str) -> str:
    """What the page's short links start from: its own address, unless the page names another one on the same site
    (<base href="https://www.cldn.ca/">), as a browser does."""
    tag = soup.find("base", href=True)
    base = absolute(url, tag["href"]) if tag else url
    return base if same_site(base, url) else url


def ascii_url(url: str) -> str:
    """'…/caissière/job/1' -> '…/caissi%C3%A8re/job/1': the form in which an address can be asked for. No other change."""
    return url if url.isascii() else "".join(c if c.isascii() else quote(c) for c in url)


def canonical(url: str) -> str:
    s = urlsplit(url.strip())
    query = [(k, v) for k, v in parse_qsl(s.query, keep_blank_values=True)
             if not k.lower().startswith("utm_") and k.lower() not in TRACKING_KEYS]
    return urlunsplit((s.scheme.lower(), s.netloc.lower(), s.path or "/", urlencode(query), ""))


def same_site(a: str, b: str) -> bool:
    host = lambda u: urlsplit(u).netloc.lower().removeprefix("www.")
    return host(a) == host(b)
