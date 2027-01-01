"""The website of an employer on our lists now sends its visitors to another one. Is that still the same employer?

    prove({"name": "Sandoz Canada", "location": "QC", ...}, "https://www.sandoz.ca/: unsafe site (it sends the reader on to www.sandoz.com, ...")
        -> {"from": "sandoz.ca", "to": "sandoz.com", "proof": "province"}

Employers change their name or address. But when an address runs out, a stranger can buy it: of the ones found on 2026-12-31 a museum's led to
a law firm and a shelter's to a pet shop. So the old address proves nothing by itself (owner's trust check, 2026-12-31: name plus address):

 * the new site's front page shows the employer's name (a name of one word must also be in the page's title and in the site's address);
 * the front page, the page we were sent to or the contact page shows the employer's address: its postal code when we know it ("postal"),
   else a postal code of its province ("province"). Our lists hold no more than the province for most employers;
 * it is https with a certificate in order, not on the list of dangerous sites, and no site that many organizations share.

Anything else is for the owner to decide ("why" says what is missing). A person looks at the proven ones too before their jobs go live."""
import html as htmllib
import re
from urllib.parse import urlsplit

from pipeline import failures, site_check
from pipeline.fetch import FetchError
from scripts import find_sites

LETTERS = {"NL": "A", "NS": "B", "PE": "C", "NB": "E", "QC": "GHJ", "ON": "KLMNP", "MB": "R", "SK": "S", "AB": "T", "BC": "V", "NT": "X", "NU": "X", "YT": "Y"}
POSTAL = re.compile(r"\b([ABCEGHJ-NPRSTVXY])\d[ABCEGHJ-NPRSTV-Z][ \xa0-]\d[ABCEGHJ-NPRSTV-Z]\d\b")
ENDINGS = {"inc", "ltd", "ltee", "limited", "limitee", "corp", "corporation", "llp", "lp", "canada"}
# what government lists write around a name and its own site leaves out: "The Peel Multicultural Council", "Penticton Christian School Society"
ARTICLES = {"the", "la", "le", "les"}
LEGAL = {*ENDINGS, "incorporated", "incorporee", "society", "association", "of"}             # not "foundation": a hospital's is not the hospital
# one page each for many organizations, or a place to sell addresses
SHARED = re.compile(r"(^|\.)(link\.me|linktr\.ee|beacons\.ai|canadahelps\.org|charityvillage\.com|eventbrite\.\w+|google\.com|sites\.google\.com|wixsite\.com|weebly\.com|"
                    r"wordpress\.com|blogspot\.com|godaddy\.com|hugedomains\.com|sedo\.com|dan\.com|afternic\.com|indeed\.com|jobbank\.gc\.ca|glassdoor\.\w+|"
                    r"netlify\.(?:app|com)|git(?:hub|lab)\.io|square\.site|business\.site|vercel\.app|pages\.dev|workers\.dev|web\.app|firebaseapp\.com|herokuapp\.com|onrender\.com|"
                    r"azurewebsites\.net|azurestaticapps\.net|cloudfront\.net|amazonaws\.com|webflow\.io|framer\.(?:app|website)|carrd\.co|(?:my)?strikingly\.com|jimdo(?:site|free)\.com|"
                    r"godaddysites\.com|myshopify\.com|wixstudio\.(?:io|com)|yolasite\.com|webs\.com|site123\.me|ueniweb\.com|canva\.site|notion\.site|tumblr\.com|medium\.com|"
                    r"substack\.com|blogspot\.\w+|glitch\.me|surge\.sh|replit\.app|000webhostapp\.com|bit\.ly|tinyurl\.com)$", re.I)


def names(name: str) -> list:
    """The ways a site may write the name: each half of a name in two languages, without what is in brackets, without "Canada" or "Inc.",
    and without "The" and "Society" when enough is left to tell it from others. The address must be there too before anything is believed."""
    out = []
    for part in (name, *re.split(r"\s*[/|]\s*", name)):
        words = find_sites.plain_words(re.sub(r"\([^)]*\)", " ", part)).split()
        while len(words) > 1 and words[-1] in ENDINGS:
            words.pop()
        if len("".join(words)) >= 4:
            out.append(" ".join(words))
        if len(words) > 2 and words[0] in ARTICLES:
            out.append(" ".join(words := words[1:]))
        short = list(words)
        while len(short) > 2 and short[-1] in LEGAL:
            short.pop()
        if len(short) > 2 or len("".join(short)) >= 12:         # "Blue Sea" alone could be anybody
            out.append(" ".join(short))
    return list(dict.fromkeys(out))


def _host(url) -> str:
    return (urlsplit(url).hostname or "").lower().removeprefix("www.")


def _shows_name(html: str, host: str, known: list) -> bool:
    title = " ".join(re.findall(r"(?is)<title[^>]*>(.*?)</title>", html)[:1])
    said = f" {find_sites.plain_words(htmllib.unescape(title))} "
    for name in known:
        if not find_sites.shows_who(html, {"names": [name]}):
            continue
        if " " in name or (f" {name} " in said and name in re.sub(r"[^a-z0-9]", "", host)):
            return True
    return False


def _shows_address(html: str, lead: dict) -> str:
    text = htmllib.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"(?is)<(script|style)\b.*?</\1\s*>", " ", html)))
    codes = {re.sub(r"[\s\xa0-]", "", m[0]) for m in POSTAL.finditer(text)}
    if postal := re.sub(r"[\s-]", "", lead.get("postal") or "").upper():
        return "postal" if postal in codes or re.search(rf"\b{re.escape(postal)}\b", text, re.I) else ""
    province = (lead.get("location") or "").split(", ")[-1]
    letters = "".join(LETTERS.values()) if province == "CA" else LETTERS.get(province, "")
    return "province" if any(c[0] in letters for c in codes) else ""


def prove(lead: dict, problem: str) -> dict:
    """problem: the words of site_check.py for the home page. "proof" or "why" is in the answer, never both."""
    row = {"from": lead["domain"], "to": failures.moved_to(problem).removeprefix("www.")}

    def read(url):
        return find_sites.read_page(url, timeout=15, retries=1, max_bytes=4_000_000)

    if SHARED.search(row["to"]) or find_sites.SOCIAL.search(row["to"]):
        return {**row, "why": "that is a site many organizations share"}
    try:
        with site_check.reading(None):                 # it is somebody else's until its pages prove whose it is
            sent = read(failures.split(problem)[0])
            host = _host(sent.final_url)
            front = sent if urlsplit(sent.final_url).path in ("", "/") else read(f"https://{host}/")
            if not host or not all(p.final_url.startswith("https://") and find_sites.official(_host(p.final_url), host) for p in (sent, front)):
                return {**row, "why": "it sends us on once more"}
            row["to"] = host
            html = front.body.decode("utf-8", errors="replace")
            if not _shows_name(html, host, names(lead["name"])):
                return {**row, "why": "that site's front page does not show the employer's name"}
            pages = [html, sent.body.decode("utf-8", errors="replace")]
            contact = [u for u in find_sites.about_links(html, front.final_url, host) if re.search(r"conta[ck]t|joindre|about|propos", u, re.I)]
            for page in (*pages, *sorted(contact, key=lambda u: not re.search(r"contact|joindre", u, re.I))[:2]):
                if page in contact:
                    try:
                        page = read(page).body.decode("utf-8", errors="replace")
                    except FetchError:
                        continue
                if proof := _shows_address(page, lead):
                    return {**row, "proof": proof}
    except FetchError as e:
        return {**row, "why": f"that site could not be read ({failures.cause(str(e))})"}
    return {**row, "why": "that site shows the employer's name, but not its address"}
