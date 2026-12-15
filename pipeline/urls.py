"""URL helpers. The canonical URL is the identity of a posting when the source has no job ID."""
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

TRACKING_KEYS = {"fbclid", "gclid", "ref", "source"}


def absolute(base: str, href: str) -> str:
    return urljoin(base, href.strip())


def canonical(url: str) -> str:
    s = urlsplit(url.strip())
    query = [(k, v) for k, v in parse_qsl(s.query, keep_blank_values=True)
             if not k.lower().startswith("utm_") and k.lower() not in TRACKING_KEYS]
    return urlunsplit((s.scheme.lower(), s.netloc.lower(), s.path or "/", urlencode(query), ""))


def same_site(a: str, b: str) -> bool:
    host = lambda u: urlsplit(u).netloc.lower().removeprefix("www.")
    return host(a) == host(b)
