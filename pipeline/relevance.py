"""Which part of a posting's text keyword rules should look at.

Postings carry a lot of text that is the same for every job: how to apply, benefits links, "Research Alberta
Public Service Careers tool", diversity statements, notes about the ministry. A keyword that appears only there
says nothing about the job. This module picks out the parts that describe the job itself: the opening summary,
the duties, the qualifications, skills and requirements.

 * The full original text is never changed or removed; this only chooses what the keyword rules read.
 * Section headings are recognised from a fixed list (below). A line that is not in the list belongs to the
   section above it, so "Required:" or "Assets:" under "Qualifications" stay with it.
 * Lines that are only links, or standard diversity / applicant-thanks statements, are dropped everywhere.
 * Nothing is guessed. If no heading is recognised at all (a plain text posting), the whole text is used. If
   headings are recognised but no job-specific section is found, the whole text is used and the result says so,
   so a match can be checked by hand."""
import re

KEEP = {
    "role responsibilities", "responsibilities", "job responsibilities", "key responsibilities", "duties", "key duties",
    "main duties", "what will you do", "what you will do", "what you'll do", "what you will be doing",
    "key accountabilities", "accountabilities", "position summary", "job summary", "role summary", "position overview",
    "role overview", "job overview", "overview", "about the role", "about the position", "about the job", "the role",
    "the position", "summary", "purpose of the role", "qualifications", "minimum qualifications",
    "required qualifications", "preferred qualifications", "requirements", "minimum requirements", "education",
    "education and experience", "experience", "skills", "skills and abilities", "knowledge skills and abilities",
    "what you bring", "what do you bring", "what we are looking for", "what we're looking for", "who you are",
    "skills required for success", "conditions of employment", "assets",
}
KEEP_START = ("high level overview", "position overview", "role overview")
DROP = {
    "job information", "notes", "additional information", "other information", "important information", "how to apply",
    "to apply", "application instructions", "closing statement", "aps competencies", "competencies",
    "links and information on what we have to offer", "what we offer", "benefits", "compensation and benefits",
    "why join us", "why choose us", "why work with us", "why work for us", "about us", "about the ministry",
    "about the department", "about the organization", "about the city", "about the city of edmonton", "our commitment",
    "equity diversity and inclusion", "diversity and inclusion", "accommodation", "work environment",
    "protection of privacy act collection notice", "privacy notice", "collection notice", "closing", "disclaimer",
    "applicant resources", "job application resources",
    "position and pay information", "workstyle",        # City of Calgary: pay, union, address, apply-by; work-from-home terms
}
BOILERPLATE_LINE = re.compile(
    r"https?://|www\.|\bbit\.ly\b|equity, diversity|diverse range of skills|equal opportunity|employment equity"
    r"|we thank all applicants|thank you for your interest|cultural commitments|minimum recruitment standards outline"
    r"|competition may be used to fill future vacancies|require an accommodation", re.I)


def _key(line: str) -> str:
    k = re.sub(r"[^\w' ]+", " ", line.lower()).strip()
    return re.sub(r"\s+", " ", k)


def _heading(line: str):
    """'keep', 'drop' or None."""
    if len(line) > 70:
        return None
    k = _key(line)
    if k in DROP:
        return "drop"
    if k in KEEP or k.startswith(KEEP_START):
        return "keep"
    return None


def _clean(lines) -> list:
    return [l for l in lines if not BOILERPLATE_LINE.search(l)]


def focus_text(text):
    """Returns (focused text or None, basis). basis is one of:
      'none'               no text at all
      'sections'           only the job-specific sections
      'full_text'          no section headings recognised: the whole text (links and standard statements removed)
      'full_text_fallback' headings recognised but no job-specific section found: the whole text, to be checked by hand"""
    if not text or not text.strip():
        return None, "none"
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    state, kept, found = "keep", [], False      # text before the first heading is the opening summary: kept
    for line in lines:
        h = _heading(line)
        if h:
            state, found = h, True
            if h == "keep":
                kept.append(line)
            continue
        if state == "keep":
            kept.append(line)
    if not found:
        return "\n".join(_clean(lines)) or None, "full_text"
    body = [l for l in _clean(kept) if _heading(l) is None]
    if body:
        return "\n".join(_clean(kept)), "sections"
    return "\n".join(_clean(lines)) or None, "full_text_fallback"
