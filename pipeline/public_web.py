"""Keeps every reader on the public web. The addresses of job pages come from the job sites themselves, so a hostile or hacked
site chooses them. Without this check it could name a file on the computer that collects (file:///..., where the project's keys can be
read, and what is read is saved in the public repository), or an address inside GitHub's own network.

  web_address(url)     the address, or FetchError unless it is an http(s) address of a public site
  urlopen / opener()   like urllib's, but every redirect is checked too, and so is the computer the connection really reached,
                       before anything is sent to it
  read_body(...)       reads an answer up to a size and for a limited time: a site that sends one letter every few seconds
                       cannot keep a run busy

No network access happens at import."""
import ipaddress
import socket
import time
from http.client import HTTPConnection, HTTPSConnection, IncompleteRead
from urllib.parse import urlsplit
from urllib.request import HTTPHandler, HTTPRedirectHandler, HTTPSHandler, build_opener, getproxies

NOT_PUBLIC = "not a public web address"        # in the reason; scrapling_fetch.worth_backing_up() never tries such an address again
INTERNAL = (".localhost", ".local", ".internal", ".localdomain", ".home.arpa", ".lan", ".intranet", ".corp")
BODY_SECONDS = 300


def _refuse(url, why):
    from .fetch import FetchError
    raise FetchError(f"{url}: {NOT_PUBLIC} ({why}). Not read")


def web_address(url) -> str:
    """Only the shape of the address is checked here; the connection itself is checked when it is made."""
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").rstrip(".").lower()
    except (ValueError, TypeError, AttributeError):
        _refuse(url, "it cannot be understood")
    if parts.scheme.lower() not in ("http", "https"):
        _refuse(url, "it does not start with http or https")
    from .site_check import known_bad
    known_bad(url)                                  # reported for viruses or phishing (only during a collection)
    try:
        ip = ipaddress.ip_address(host.split("%")[0])
    except ValueError:
        if "." not in host or host.endswith(INTERNAL):
            _refuse(url, "a local name")
        return url
    if why := _blocked(ip):
        _refuse(url, why)
    return url


def _blocked(ip) -> str:
    from .safefetch import blocked_reason
    return blocked_reason(ip)


def _connect(address, *args, **kwargs):
    """socket.create_connection, but only to a public computer. The configured proxy, if there is one, is allowed."""
    sock = socket.create_connection(address, *args, **kwargs)
    try:
        if address[0] not in {urlsplit(p).hostname for p in getproxies().values()}:
            if why := _blocked(sock.getpeername()[0].split("%")[0]):
                _refuse(address[0], why)
    except BaseException:
        sock.close()
        raise
    return sock


class _HTTP(HTTPConnection):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._create_connection = _connect


class _HTTPS(HTTPSConnection):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._create_connection = _connect


class _OpenHTTP(HTTPHandler):
    def http_open(self, req):
        return self.do_open(_HTTP, req)


class _OpenHTTPS(HTTPSHandler):
    def https_open(self, req):
        return self.do_open(_HTTPS, req, context=self._context)


class _Redirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        web_address(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def opener(*handlers):
    return build_opener(_OpenHTTP, _OpenHTTPS, _Redirect, *handlers)


def urlopen(req, timeout):
    web_address(req if isinstance(req, str) else req.full_url)
    return opener().open(req, timeout=timeout)


def read_body(r, most: int, *, seconds=BODY_SECONDS, clock=time.monotonic) -> bytes:
    """At most `most` + 1 bytes, so the caller sees when there was more. TimeoutError when the site takes too long over it."""
    if not hasattr(r, "read1"):
        return r.read(most + 1)
    until, parts, size = clock() + seconds, [], 0
    while size <= most:
        part = r.read1(min(65536, most + 1 - size))        # what has arrived, not "wait until there is 64 KB"
        if not part:
            if left := getattr(r, "length", None):         # the site promised more: the page was cut off
                raise IncompleteRead(b"".join(parts), left)
            break
        parts.append(part)
        size += len(part)
        if clock() > until:
            raise TimeoutError(f"the site took more than {seconds} seconds to send its answer")
    return b"".join(parts)
