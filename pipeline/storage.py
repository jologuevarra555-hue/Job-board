"""Storage. Every write goes to a temp file first, then replaces the target in one step,
so a crash or a bad value can never leave a half-written file behind."""
import json
import os
import tempfile
from pathlib import Path

from . import injection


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


def _readable(path):
    try:
        doc = read_json(path, default=None)
    except (ValueError, OSError):
        return None
    return doc if isinstance(doc, dict) else None


def write_json_atomic(path, obj) -> None:
    # Every reader saves an employer's jobs here: the text of a page written to steer an AI never gets into the file.
    if Path(path).name == "postings.json" and isinstance(obj, dict):
        obj = injection.clean(obj, lambda: _readable(path))
    elif Path(path).name in ("list.json", "elsewhere.json"):
        obj = injection.clean_words(obj)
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


# A list of all jobs grows with the board, and GitHub refuses a file over 100 MB (104.8 million bytes): on 2026-12-23 that
# stopped two saves. So a list is written one record to a line, without indentation (a fifth less), and what does not fit in
# one file goes into the next: jobs.json, jobs-2.json, jobs-3.json ... by itself, as many as it takes. The first file has
# everything about the list and says how many there are ("parts", only when there is more than one).
PART = 90_000_000


def part_file(path, n: int) -> Path:
    return Path(path) if n == 1 else Path(path).with_name(f"{Path(path).stem}-{n}.json")


def write_list(path, doc: dict, *fields) -> None:
    """Writes doc, whose fields (such as "jobs") are the long lists. Always read it with read_list."""
    def body(about, lists):
        items = [f"{json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}" for k, v in about.items()]
        items += [f"{json.dumps(k)}: [\n" + ",\n".join(lists[k]) + "\n]" for k in fields]
        return ("{" + ", ".join(items) + "}\n").encode("utf-8")
    parts, size = [{k: [] for k in fields}], 0
    for field in fields:
        for record in doc[field]:
            line = json.dumps(record, ensure_ascii=False, separators=(",", ":"))
            length = len(line.encode("utf-8")) + 2
            if size and size + length > PART:
                parts.append({k: [] for k in fields})
                size = 0
            parts[-1][field].append(line)
            size += length
    n = len(parts)
    while part_file(path, n + 1).exists():         # the list was longer before: these are not read any more
        n += 1
        write_bytes_atomic(part_file(path, n), body({}, {k: [] for k in fields}))
    for n in range(len(parts), 1, -1):
        write_bytes_atomic(part_file(path, n), body({}, parts[n - 1]))
    about = {k: v for k, v in doc.items() if k not in fields}
    write_bytes_atomic(path, body({**about, "parts": len(parts)} if len(parts) > 1 else about, parts[0]))


def read_list(path, *fields, default=None, whole=True):
    """What write_list was given (or default without a file). A part that is missing is a ValueError; with whole=False, what
    is there is good enough."""
    doc = read_json(path, default=None)
    if not isinstance(doc, dict):
        return default if doc is None else doc
    for n in range(2, doc.pop("parts", 1) + 1):
        part = read_json(part_file(path, n), default=None)
        if not isinstance(part, dict):
            if whole:
                raise ValueError(f"{part_file(path, n).name} is missing, a part of the list")
            continue
        for field in fields:
            doc[field] = doc.get(field, []) + part.get(field, [])
    return doc


def write_jobs(path, doc: dict) -> None:
    write_list(path, doc, "jobs")


def read_jobs(path, default=None):
    """data/normalized/jobs.json, all of its parts, with the posting texts put back."""
    doc = read_list(path, "jobs")
    if not doc:
        return default if doc is None else doc
    return {**doc, "jobs": with_texts(doc.get("jobs", []), PostingTexts(Path(path).parent.parent))}
