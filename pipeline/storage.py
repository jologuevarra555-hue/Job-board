"""Storage. Every write goes to a temp file first, then replaces the target in one step,
so a crash or a bad value can never leave a half-written file behind."""
import json
import os
import tempfile
from pathlib import Path


def read_json(path, default=None):
    p = Path(path)
    if not p.exists():
        return default
    return json.loads(p.read_text(encoding="utf-8"))


def write_bytes_atomic(path, data: bytes) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=p.parent, prefix=p.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, p)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def write_json_atomic(path, obj) -> None:
    # Serialise first: if obj cannot be encoded, the existing file is never touched.
    text = json.dumps(obj, indent=2, ensure_ascii=False) + "\n"
    write_bytes_atomic(path, text.encode("utf-8"))


# The job list (data/normalized/jobs.json) does not repeat the posting texts: each one is already saved in its employer's
# own file, data/raw/<employer>/postings.json. With the texts the list was 89 MB on 2026-12-22, and GitHub refuses a file
# over 100 MB, which would have stopped every save. Always open the list with read_jobs(), which puts the texts back.

class PostingTexts:
    """The saved posting texts, looked up by employer and job address. Each employer's file is read once, when needed."""

    def __init__(self, data_root):
        self.raw, self.read = Path(data_root) / "raw", {}

    def get(self, source_id, job_key):
        if source_id not in self.read:
            try:
                postings = (read_json(self.raw / str(source_id) / "postings.json", default=None) or {}).get("postings", [])
                self.read[source_id] = {p.get("canonical_url"): p.get("document_text") or None for p in postings}
            except (ValueError, OSError, AttributeError):
                self.read[source_id] = {}            # unreadable: the text is missing until the file is repaired
        return self.read[source_id].get(job_key)


def with_texts(jobs: list, texts: PostingTexts) -> list:
    """The jobs, each with its "description". A job that carries its own text (kept from before) is left as it is."""
    return [j if "description" in j else
            {**j, "description": texts.get(j.get("source_id"), j.get("job_key")) if j.get("text_hash") else None} for j in jobs]


def without_texts(jobs: list, texts: PostingTexts) -> list:
    """The jobs as they are written to jobs.json. A text that is not in the employer's file stays, so none is ever lost."""
    return [j if j.get("description") and j["description"] != texts.get(j.get("source_id"), j.get("job_key")) else
            {k: v for k, v in j.items() if k != "description"} for j in jobs]


def write_jobs(path, doc: dict) -> None:
    """Writes jobs.json with one job to a line and no indentation, which was a fifth of the file: on 2026-12-23 it had reached
    104.0 of the 104.8 million bytes GitHub takes. Any JSON reader reads it as before."""
    head = json.dumps({k: v for k, v in doc.items() if k != "jobs"}, ensure_ascii=False)
    jobs = ",\n".join(json.dumps(j, ensure_ascii=False, separators=(",", ":")) for j in doc["jobs"])
    write_bytes_atomic(path, f'{head[:-1]}, "jobs": [\n{jobs}\n]}}\n'.encode("utf-8"))


def read_jobs(path, default=None):
    """data/normalized/jobs.json with the posting texts put back."""
    doc = read_json(path, default=None)
    if not doc:
        return default if doc is None else doc
    return {**doc, "jobs": with_texts(doc.get("jobs", []), PostingTexts(Path(path).parent.parent))}
