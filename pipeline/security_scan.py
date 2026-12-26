"""Job Finder's own security check. It looks for the ways this project could be attacked or leak something, and says
plainly what it found. Nothing here uses the network or changes a file.

    python -m pipeline.security_scan                    # report to the screen; exit code 1 if anything is wrong
    python -m pipeline.security_scan --summary out.md   # also write the report as Markdown (the Security watch workflow)

What it checks (each check is one function below, and tests/test_security.py runs them all before every merge):

    workflows   GitHub Actions: every workflow limits its token (permissions:), none runs strangers' code with
                write access (pull_request_target), actions are named by exact commit, typed-in text and other untrusted values reach scripts only as
                data (env:), secrets are only handed over in env:, and nothing downloads a script straight into a shell
    secrets     no tracked file holds a password, token or key, and nothing from private/, local/ or .env is tracked
    site        the published page runs only its own script file (no inline script), with a strict CSP
    links       every link the job board shows is a plain https/http address (no javascript: or data: links)

To make the system smarter after a new kind of problem is found: add a check here and a test for it in
tests/test_security.py. Every later change is then checked for it automatically, forever.
"""
import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Values anyone can type or control. In a run: script they must arrive through env:, never as ${{ ... }} pasted in.
UNTRUSTED = re.compile(r"\$\{\{[^}]*\b(github\.event\.(issue|pull_request|comment|review|review_comment|pages|commits|"
                       r"head_commit|discussion|workflow_run)|github\.head_ref|inputs\.|steps\.[\w-]+\.outputs\.)")
YAML_VALUE = re.compile(r"^\s*-?\s*[\w-]+:\s*")      # "KEY: value" (env:, with:, if:): a value, not a script line
SECRET_PATTERNS = [
    ("GitHub token", re.compile(r"\b(gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{40,})\b")),
    ("Firecrawl key", re.compile(r"\bfc-[a-f0-9]{32}\b")),
    ("AWS key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("Slack token", re.compile(r"\bxox[abpors]-[0-9A-Za-z-]{10,}\b")),
    ("OpenAI/Anthropic key", re.compile(r"\bsk-(ant-)?[A-Za-z0-9_-]{32,}\b")),
    ("private key", re.compile(r"-----BEGIN (RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY-----")),
]
NEVER_TRACKED = re.compile(r"^(private/|local/)|(^|/)\.env(\.|$)|\.(pem|key|p12|pfx)$|(^|/)id_(rsa|ed25519)$")
SKIP_SCAN = re.compile(r"^data/|^tests/fixtures/|\.(png|jpe?g|gif|pdf|woff2?|ico|zip)$")


def _tracked(root: Path) -> list:
    try:
        out = subprocess.run(["git", "ls-files", "-z"], cwd=root, capture_output=True, check=True).stdout
        return [p for p in out.decode("utf-8", "replace").split("\0") if p]
    except (OSError, subprocess.CalledProcessError):
        return [str(p.relative_to(root)) for p in root.rglob("*") if p.is_file() and ".git" not in p.parts]


def _run_lines(text: str):
    """(line number, line) of every line inside a run: script of a workflow."""
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        m = re.match(r"^(\s*)(-\s+)?run:\s*(.*)$", lines[i])
        if not m:
            i += 1
            continue
        indent = len(m.group(1)) + len(m.group(2) or "")
        first = m.group(3).strip()
        if first and first[0] not in "|>":
            yield i + 1, first
            i += 1
            continue
        i += 1
        while i < len(lines) and (not lines[i].strip() or len(lines[i]) - len(lines[i].lstrip()) > indent):
            yield i + 1, lines[i]
            i += 1


def _safe_inputs(text: str) -> set:
    """Workflow inputs that can only be true/false or one of a fixed list (type: boolean / choice): not free text."""
    safe, name = set(), None
    for line in text.splitlines():
        m = re.match(r"^\s{6}([\w-]+):\s*$", line)
        if m:
            name = m.group(1)
        elif name and re.match(r"^\s{8}type:\s*(boolean|choice|number)\b", line):
            safe.add(name)
    return safe


def check_workflows(root: Path = ROOT) -> list:
    problems = []
    for wf in sorted((root / ".github" / "workflows").glob("*.y*ml")):
        name = f".github/workflows/{wf.name}"
        text = wf.read_text(encoding="utf-8")
        if not re.search(r"^permissions:", text, re.M):
            problems.append(f"{name}: no top-level permissions: (its token could get write access to everything)")
        if re.search(r"^\s*pull_request_target\s*:", text, re.M) or re.search(r"^\s*-\s*pull_request_target\s*$", text, re.M):
            problems.append(f"{name}: uses pull_request_target (runs strangers' pull requests with write access)")
        for n, line in enumerate(text.splitlines(), 1):
            m = re.match(r"\s*(?:-\s+)?uses:\s*([^\s#]+)", line)
            if m and not m[1].startswith("./") and not re.search(r"@[0-9a-f]{40}$", m[1]):
                problems.append(f"{name}:{n}: {m[1]} is not named by its exact commit (whoever takes it over could change what runs here)")
            if "${{" in line and "secrets." in line and not YAML_VALUE.match(line):
                problems.append(f"{name}:{n}: a secret is pasted into a script line; pass it in env: instead")
        safe = _safe_inputs(text)
        for n, line in _run_lines(text):
            hits = [m for m in UNTRUSTED.finditer(line)
                    if not re.fullmatch(r"\$\{\{[^}]*\binputs\.(%s)\b[^}]*" % "|".join(map(re.escape, safe or {"-"})),
                                        line[m.start():line.find("}}", m.start())])]
            if hits:
                problems.append(f"{name}:{n}: untrusted text is pasted into a script ({line.strip()[:80]}); pass it in env:")
            if re.search(r"\b(curl|wget)\b[^|\n]*\|\s*(sudo\s+)?(ba|z)?sh\b", line):
                problems.append(f"{name}:{n}: downloads a script straight into a shell")
    return problems


def check_secrets(root: Path = ROOT) -> list:
    problems = []
    for rel in _tracked(root):
        if NEVER_TRACKED.search(rel):
            problems.append(f"{rel}: this file must never be in the repository (private data or a key)")
            continue
        if SKIP_SCAN.search(rel):
            continue
        p = root / rel
        try:
            if p.stat().st_size > 2_000_000:
                continue
            text = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for kind, pat in SECRET_PATTERNS:
            for m in pat.finditer(text):
                line = text.count("\n", 0, m.start()) + 1
                problems.append(f"{rel}:{line}: looks like a {kind}. Revoke it now, then remove it from the file")
    return problems


def check_site(root: Path = ROOT) -> list:
    sys.path.insert(0, str(root))
    try:
        from scripts import build_site  # noqa: E402
    except Exception:  # noqa: BLE001
        import importlib.util
        spec = importlib.util.spec_from_file_location("build_site", root / "scripts" / "build_site.py")
        build_site = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(build_site)
    problems = []
    csp = build_site.CSP
    script_src = re.search(r"script-src ([^;\"]*)", csp)
    if not script_src or "'unsafe-inline'" in script_src.group(1) or "'unsafe-eval'" in script_src.group(1):
        problems.append("scripts/build_site.py: the CSP lets inline script run (remove 'unsafe-inline'/'unsafe-eval' from script-src)")
    for need in ("object-src 'none'", "base-uri 'none'", "form-action 'none'"):
        if need not in csp:
            problems.append(f"scripts/build_site.py: the CSP is missing {need}")
    for page in build_site.PAGES.values():
        html = page.read_text(encoding="utf-8")
        if re.search(r"<script(?![^>]*\bsrc=)[^>]*>\s*\S", html, re.I):
            problems.append(f"{page.relative_to(root)}: has inline script (the CSP blocks it; move it into ui/board.js)")
        if re.search(r"\son[a-z]+\s*=", html, re.I):
            problems.append(f"{page.relative_to(root)}: has an inline event handler (onclick=...); the CSP blocks it")
    js = (root / "ui" / "board.js").read_text(encoding="utf-8")
    for bad, why in ((r"\.innerHTML\s*=|\.outerHTML\s*=|insertAdjacentHTML", "writes HTML from text"),
                     (r"\beval\s*\(|new Function\s*\(|document\.write", "runs text as code")):
        if re.search(bad, js):
            problems.append(f"ui/board.js: {why}; job text must only be added as text (textContent/append)")
    return problems


def check_links(root: Path = ROOT) -> list:
    sys.path.insert(0, str(root))
    from pipeline.board import Refusal, build_board, safe_url
    try:
        board = build_board(root)
    except Refusal:
        return []                   # no saved jobs yet: nothing to check
    problems = []
    for j in board["jobs"]:
        for key in ("url", "apply_url"):
            if j.get(key) and safe_url(j[key]) != j[key]:
                problems.append(f"job {j['key']}: its {key} is not a plain web address")
    return problems


CHECKS = {"workflows": check_workflows, "secrets": check_secrets, "site": check_site, "links": check_links}


def run_all(root: Path = ROOT) -> dict:
    out = {}
    for name, fn in CHECKS.items():
        try:
            out[name] = fn(root)
        except Exception as e:  # noqa: BLE001  a crashed check is itself a finding
            out[name] = [f"the {name} check crashed: {type(e).__name__}: {e}"]
    return out


def report(results: dict) -> str:
    bad = sum(len(v) for v in results.values())
    lines = ["### Security check", "",
             "No problems found." if not bad else f"**{bad} problem{'s' if bad != 1 else ''} found.** Each line says what to do.", ""]
    for name, probs in results.items():
        lines.append(f"- **{name}**: " + ("ok" if not probs else f"{len(probs)} problem{'s' if len(probs) != 1 else ''}"))
        lines += [f"  - {p}" for p in probs[:50]]
    return "\n".join(lines) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m pipeline.security_scan", description=__doc__.split("\n\n")[0])
    ap.add_argument("--summary", help="also write the report (Markdown) to this file")
    args = ap.parse_args(argv)
    results = run_all()
    text = report(results)
    print(text)
    if args.summary:
        with open(args.summary, "a", encoding="utf-8") as f:
            f.write(text)
    return 1 if any(results.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
