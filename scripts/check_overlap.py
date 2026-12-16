"""Stop a stale save before two sessions silently change the same file."""
import re
import subprocess
import sys


def git(*args):
    return subprocess.check_output(["git", *args])


def changed(base, tip):
    return set(git("diff", "--no-renames", "--name-only", "-z", base, tip).split(b"\0")) - {b""}


def check(left, right):
    base = git("merge-base", left, right).decode().strip()
    shared = changed(base, left) & changed(base, right) & changed(left, right)
    # The build counter changes even when a save did not touch the app.
    if b"index.html" in shared and all(git("ls-tree", ref, "--", "index.html") for ref in (base, left)):
        def page(ref):
            data = git("show", ref + ":index.html")
            return re.sub(rb"(const APP_BUILD=|>Build )[0-9]+(?=;|</div>)", rb"\1#", data)
        if page(base) == page(left):
            shared.remove(b"index.html")
    if shared:
        print("STOP. Review concurrent edits before merging:", file=sys.stderr)
        for path in sorted(shared):
            print(" ", repr(path.decode(errors="replace")), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(check(*sys.argv[1:]))
