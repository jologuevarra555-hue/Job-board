"""Validation of normalized job records. Returns a list of problems; an empty list means valid.
Missing optional information is fine (it is None). Wrong shapes are not."""
import hashlib
import re
from datetime import date

REQUIRED_TEXT = ("job_key", "source_id", "title", "company", "posting_url", "source_url", "first_seen", "last_seen")
OPTIONAL_TEXT = ("source_job_id", "location", "location_basis", "employment_status", "division", "unit",
                 "salary_text", "closing_date_text", "application_email", "application_url", "description",
                 "text_hash", "retrieved_at", "listing_section")


def validate_job(j) -> list:
    errors = []
    if not isinstance(j, dict):
        return ["record is not an object"]
    for k in REQUIRED_TEXT:
        if not isinstance(j.get(k), str) or not j[k].strip():
            errors.append(f"{k} must be non-empty text")
    for k in OPTIONAL_TEXT:
        v = j.get(k)
        if v is not None and (not isinstance(v, str) or not v.strip()):
            errors.append(f"{k} must be text or null, not empty")
    for k in ("posting_url", "source_url"):
        if isinstance(j.get(k), str) and not re.match(r"https?://\S+$", j[k]):
            errors.append(f"{k} is not a web address")
    cd = j.get("closing_date")
    if cd is not None:
        try:
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(cd)):
                raise ValueError
            date.fromisoformat(cd)
        except ValueError:
            errors.append("closing_date must be a real YYYY-MM-DD date or null")
    em = j.get("application_email")
    if em is not None and isinstance(em, str) and "@" not in em:
        errors.append("application_email does not look like an email address")
    if not isinstance(j.get("listed_now"), bool):
        errors.append("listed_now must be true or false")
    for k in ("gaps", "warnings"):
        if not isinstance(j.get(k), list):
            errors.append(f"{k} must be a list")
    d, h = j.get("description"), j.get("text_hash")
    if isinstance(d, str) and h != hashlib.sha256(d.encode("utf-8")).hexdigest():
        errors.append("text_hash does not match description")
    if d is None and h is not None:
        errors.append("text_hash present without description")
    return errors
