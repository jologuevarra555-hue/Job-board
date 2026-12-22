"""Sobeys (Sobeys, Safeway, FreshCo, IGA, Farm Boy, Lawtons, ...): https://jobs.sobeyscareers.com. Checked against the real
page of 2026-12-22.

The site's own search asks for its jobs as a form sent to /wp-admin/admin-ajax.php, the one address of /wp-admin/ that its
robots.txt allows by name (with a pause of 10 seconds between requests, which is kept):
 * the list: action=Sobeys_Search_Filter, with the "nonce" every visitor's page carries, 100 jobs at a time;
 * one job: action=Sobeys_Job_Details&id=<number>: title, text, city, province, category.
Visitors open a job at https://jobs.sobeyscareers.com/?jobid=<number>. No HTTP happens in the parse functions."""
import hashlib
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from ..fetch import UA, FetchError, Fetched, utcnow

SITE = "https://jobs.sobeyscareers.com"
MAX_BYTES = 15_000_000


def post_form(url: str, form: str, *, timeout=60, opener=urlopen) -> Fetched:
    req = Request(url, data=form.encode(), method="POST",
                  headers={"User-Agent": UA, "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8", "Accept": "application/json"})
    try:
        with opener(req, timeout=timeout) as r:
            data = r.read(MAX_BYTES + 1)
            if len(data) > MAX_BYTES:
                raise FetchError(f"{url}: the answer is too large")
            return Fetched(url, r.geturl(), r.status, r.headers.get_content_type(), data, hashlib.sha256(data).hexdigest(), utcnow())
    except HTTPError as e:
        raise FetchError(f"{url}: HTTP {e.code}", status=e.code) from e
    except (URLError, TimeoutError, ConnectionError) as e:
        raise FetchError(f"{url}: {e}") from e
