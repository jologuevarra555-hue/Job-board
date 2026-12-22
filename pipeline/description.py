"""Turn saved postings (including external pages captured as Markdown) into board text.

Do this at publication time so cached and new jobs get the same treatment. Location
resolution and trust checks still see the original. The static build uses only stdlib.
"""
import re
from collections import Counter


_OUTSIDE = "This job is advertised on the department's own site: "
_ALERT = "Select how often (in days) to receive an alert:"
_LINK = re.compile(r"(!?)\[([^\[\]\n]*)\]\((?:[^()\n]|\([^()\n]*\))*\)")
_BUTTON = re.compile(
    r"(?:home|menu|skip to (?:the )?(?:main )?(?:content|menu|navigation)|back to (?:jobs(?: available)?|search results)"
    r"|search jobs|browse jobs|find talent|sign in|log in|register|my profile|create alert|join our talent community"
    r"|back to top|return to search|view profile|click here!?|click here to learn more|sign up|share job"
    r"|apply(?: now| online| here| today)?[! »]*|i'm interested|are you interested in this job\?"
    r"|share(?: this job| on social media|: copy link)?|copy (?:link|url)|save job|print / download as pdf"
    r"|expand all sections|collapse all sections|learn more about skill levels|privacy (?:notice|policy)"
    r"|cookie (?:settings|preferences)|terms (?:and conditions|of use)|#(?:LI|IN)-[\w-]+|#INDH|[_=*—-]{3,})", re.I)
_FOOTER = re.compile(
    r"(?:find similar jobs:?|similar jobs|related jobs|page details|date modified:.*|backapply"
    r"|scan this QR code and apply!|please sign in / register to apply\.|by clicking the link above or any third-party link.*"
    r"|©.*all rights reserved\.?)", re.I)
_URL = re.compile(r"https?://([^/\s?#()<>]+)([/?#](?:[^\s()<>]|\([^()\n]*\))*)?", re.I)


def _talent(text):
    """GC Digital Talent puts tasks below long skill lists and repeats headings in its menu."""
    parts = re.split(r"(?m)^## ", text)
    if "Employment details" not in [p.partition("\n")[0] for p in parts[1:]]:
        return text
    sections = []
    for part in parts[1:]:
        heading, _, body = part.partition("\n")
        if heading in ("On this page:", "Start an application"):
            continue
        if heading == "More information" and all(
                not l or l.startswith("### ") or l == "Expand all sections" for l in body.splitlines()):
            continue  # collapsed FAQ questions without answers
        if heading == "Skill requirements":
            part = re.sub(r"(?m)^### (.+?)Level: (.+)\n+(Required|Optional)$", r"- \1 (\3, \2)", part)
            part = part.replace("•Assessed", " • Assessed")
        if heading == "About this role":
            sections.insert(0, part)
        else:
            sections.append(part)
    return "\n".join(sections)


def _page_body(text):
    digital_talent = "talent.canada.ca/" in text or "GC Digital Talent" in text
    # GC Jobs adds a copy of the listing facts above an external employer's page.
    if _OUTSIDE in text:
        text = text.partition(_OUTSIDE)[2].partition("\n")[2].strip()
    if text.startswith("Candidate profile\nInformation alerts\n"):
        return ""
    if _ALERT in text and "Search by Keyword" in text:
        text = text.rpartition(_ALERT)[2].strip()
        if text.startswith(("Sorry, this position has been filled", "Sorry, this posting is no longer available",
                            "We wish to thank all applicants for their interest and effort")):
            return ""
    if digital_talent and "## Employment details" in text:
        return _talent(text)
    museum = "![Canadian Museum of Nature]" in text
    if museum:
        text = text.partition("\n![Canadian Museum of Nature]")[0]
    # Find a title only after evidence of a site header. Some postings start with prose.
    title = re.search(r"(?m)^# \S" if museum else r"(?m)^#{1,2} (?!of )\S", text)
    header = text[:title.start()].lower() if title else ""
    if any(marker in header for marker in
           ("skip to ", "cancelconfirm", "[search jobs](", "[home](", "[sign in](", "[browse jobs](")):
        text = text[title.start():]
    elif not title and "![Company Logo](data:" in text:
        if text.splitlines()[-1].startswith("[![Company Logo](data:"):  # truncated inside the logo
            return ""
    if "Law Clerk Program section" in text and "Jobs Open to Public Servants section" in text:
        text = text.partition("Law Clerk Program section")[2]
    if "\nAnnex A\nCandidates are invited to apply for the position" in text:
        text = text.partition("\nAnnex A\n")[2]
    return text


def _label(match):
    label = match[2]
    if match[1] or label.startswith("Learn more about ") or label.endswith("work streams (opens in new tab)"):
        return ""
    return label.removesuffix(" (opens in new tab)")


def _plain(text):
    """Retain inline link labels and table content. Never render employer HTML."""
    text = re.sub(r"(?mi)^\d+\. \[(home|browse jobs|careers)\]\(.*$", "", text)
    text = re.sub(r"(?m)^(?:Language|Langue)\n+(?=- \[English\])", "", text)
    text = re.sub(r"(?mi)^- \[(English|Français \(CA\)|Facebook Share|LinkedIn Share|Share by email)\]\(.*$", "", text)
    text = _LINK.sub(_label, text)
    text = re.sub(r"(?i)<br\s*/?>", "\n", text)
    text = re.sub(r"(?m)^( *\| *)?#{1,6} (?!of )", r"\1", text)
    text = re.sub(r"(?m)^\|[ :|-]*\|$|^\* \* \*$", "", text)
    text = re.sub(r"(?m)^[ |]*\| *| *\| *$", "", text)
    text = re.sub(r" \|[ |]*", " — ", text)
    text = re.sub(r"\\([*_.\-()])", r"\1", text)
    text = text.replace("**", "").replace("__", "")
    return re.sub(r"(?<!\w)([_*])([^\s_*\n][^_*\n]*?)\1(?!\w)", r"\2", text)


def _without_index(lines):
    """Discard tables of contents only when the headings actually recur in the body."""
    for i, line in enumerate(lines):
        if line.lower().rstrip(":") != "on this page":
            continue
        end = i + 1
        counts = Counter(label.lstrip("-• ") for label in lines[end:])
        while end < len(lines) and counts[lines[end].lstrip("-• ")] > 1:
            counts[lines[end].lstrip("-• ")] -= 1
            end += 1
        return lines[:i] + lines[end:]
    return lines


# Some PDF files join letters into one character ("bene\ufb01t"), and some fonts name the joined ones after other letters
# ("posi\u019fon", "a\u01a9endance", "Micros\u014c"), so words looked broken and a search for them found nothing.
_JOINED = str.maketrans({"\ufb00": "ff", "\ufb01": "fi", "\ufb02": "fl", "\ufb03": "ffi", "\ufb04": "ffl", "\ufb05": "st", "\ufb06": "st"})
_MISNAMED = {"\u019f": "ti", "\u01a9": "tt", "\u01ab": "tti", "\u019e": "tf", "\u014c": "ft"}
_MISNAMED_IN_A_WORD = re.compile("(?<=[a-z\u00df-\u00ff])[\u019f\u01a9\u01ab\u019e\u014c]|\u019f(?=[a-z\u00df-\u00ff])|"
                                 "(?<=[A-Z])[\u01a9\u01ab\u019e\u014c](?=[a-z\u00df-\u00ff])")


def _letters_apart(text: str) -> str:
    return _MISNAMED_IN_A_WORD.sub(lambda m: _MISNAMED[m[0]], text.translate(_JOINED))


def posting_text(text: str) -> str:
    """Keep job content, dropping page controls only when they occupy a whole line."""
    if not text:
        return ""
    text = _page_body(_letters_apart(text).replace("\r\n", "\n"))
    markdown = any(mark in text for mark in ("](", "## ", "**", "<br", r"\*", "\n| ---")) or text.startswith("# ")
    if markdown:
        text = _plain(text)
    lines = [line.strip(" \t|") for line in text.splitlines() if line.strip(" \t|")]
    lines = _without_index(lines)
    if len(lines) > 1 and lines[0] == "Home" and lines[1].startswith("Job Opportunities"):
        lines = lines[2:]
    out = []
    for i, line in enumerate(lines):
        if _FOOTER.fullmatch(line) or lines[i:i+2] == ["Job Opportunities", "Career Alert"]:
            break
        if _BUTTON.fullmatch(line.lstrip("-• ")) or line in ("-", "×", "."):
            continue
        if line.lower().startswith(("we use cookies to ", "we use technology, such as cookies", "accept all cookies")):
            continue
        if line.startswith(("Organization information: For further information on the organization, please visit",
                            "Learn more about ", "Follow us on X @", "Follow us on Instagram @",
                            "To view our Land Acknowledgment, please click here.",
                            "Click here to know how to measure your vehicle's cargo capacity")):
            continue
        if "http" in line.lower():
            if _URL.fullmatch(line.lstrip("-• ")):
                continue
            # Preserve the meaning of "register at ..." without a long URL in the prose.
            line = re.sub(r" *\(https?://[^\s()]+\)", "", line)
            line = _URL.sub(lambda m: m[1] + (m[2][-1] if m[2] and m[2][-1] in ".,;!" else ""), line).strip()
            if not line:
                continue
        if out and line == out[-1] and len(line) > 8:
            continue
        out.append(line)
    return "\n".join(out)
