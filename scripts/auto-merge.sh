#!/usr/bin/env bash
# Runs on GitHub (see .github/workflows/auto-merge.yml). Also safe to run by hand.
# Takes every branch named chat/* and merges it into main ONE AT A TIME:
#   - gives each one the next Build number (highest "Build N" on main + 1)
#   - runs the Python test suite on the merged result
#   - a branch that conflicts, or that makes a test fail which passes on main, is left alone (nothing is lost)
#     and the run turns red. Tests that main already fails (for example after new job data) don't block a branch;
#     the run lists them so they get fixed.
#   - merged branches are deleted
# Because it handles ALL waiting branches in one go, it doesn't matter if GitHub skips
# a queued run: the next run picks everything up.
#
# Security: a chat branch is untrusted code, and this job holds a token that can push to main. So:
#   - this script and check_overlap.py run from a copy taken from main before any branch is merged in,
#     so a branch cannot change them while they run;
#   - a branch's code (its tests and any packages it adds) only runs inside a throwaway Docker container that gets
#     a plain copy of the files in a new git repository: no history, no remote, no token, no secrets.
#     On GitHub, no Docker means no merge.
set -u
cd "$(git rev-parse --show-toplevel)" || exit 1
if [ -z "${AUTO_MERGE_COPY:-}" ]; then
  AUTO_MERGE_COPY=$(mktemp -d) || exit 1
  cp scripts/auto-merge.sh scripts/check_overlap.py "$AUTO_MERGE_COPY/" || exit 1
  AUTO_MERGE_COPY="$AUTO_MERGE_COPY" exec bash "$AUTO_MERGE_COPY/auto-merge.sh" "$@"
fi
git config user.name  "jologuevarra555-hue"
git config user.email "316733398+jologuevarra555-hue@users.noreply.github.com"

failing_tests() { grep -E '^(FAIL|ERROR): ' "$1" | sed -E 's/^(FAIL|ERROR): //' | sort -u; }

# Failing tests of main as it was before this run's merges (worked out once, only when needed).
BASE_FOR=""
main_failures() {
  [ "$BASE_FOR" = "$START" ] && return 0
  run_tests "$START" /tmp/base.out
  failing_tests /tmp/base.out >/tmp/base.fails
  BASE_FOR="$START"
}

# Runs the test suite of commit $1 and writes its output to $2. Exit code 0 means every test passed.
TEST_IMAGE="python:3.12"
run_tests() {
  local W rc; W=$(mktemp -d) || return 1
  git archive "$1" | tar -x -C "$W" || { rm -rf "$W"; return 1; }
  # A new, empty git repository with the same files (the secret check lists them with git): no history, no remote,
  # no token. -f keeps files .gitignore names, so a committed .env is still found.
  (cd "$W" && git init -q && git add -A -f .) || { rm -rf "$W"; return 1; }
  if command -v docker >/dev/null && docker info >/dev/null 2>&1; then
    # Fresh container: only the plain files, run as this user, no extra privileges, a time limit.
    timeout 20m docker run --rm -v "$W:/w" -w /w -e HOME=/tmp --user "$(id -u):$(id -g)" \
      --cap-drop ALL --security-opt no-new-privileges --pids-limit 1024 "$TEST_IMAGE" sh -c \
      'pip install -q --user --no-warn-script-location -r requirements.txt >/tmp/pip.out 2>&1 ||
         { echo "Could not install requirements.txt:"; tail -15 /tmp/pip.out; exit 1; }
       python3 -m unittest discover -s tests' >"$2" 2>&1
    rc=$?
  elif [ "${GITHUB_ACTIONS:-}" = "true" ]; then
    echo "Docker is not available, so the tests cannot run safely. Nothing is merged." >"$2"; rc=1
  else
    # By hand on your own computer: the tests run here, as before.
    (cd "$W" && python3 -m unittest discover -s tests) >"$2" 2>&1; rc=$?
  fi
  rm -rf "$W"
  return $rc
}

checks() {
  for f in ui/*.js scripts/*.js; do      # node --check only reads the file; it runs none of it
    [ -f "$f" ] || continue
    node --check "$f" 2>/tmp/js.err || { cat /tmp/js.err; return 1; }
  done
  run_tests HEAD /tmp/tests.out && return 0       # a chat may have added a package: installed in the container
  failing_tests /tmp/tests.out >/tmp/branch.fails
  [ -s /tmp/branch.fails ] || { tail -40 /tmp/tests.out; return 1; }     # the suite did not even run
  main_failures || { tail -40 /tmp/tests.out; return 1; }
  if comm -23 /tmp/branch.fails /tmp/base.fails | grep -q .; then
    echo "Tests that pass on main but fail with this branch:"; comm -23 /tmp/branch.fails /tmp/base.fails | sed 's/^/  /'
    tail -40 /tmp/tests.out; return 1
  fi
  echo "main already fails these tests (not caused by this branch, merging anyway; fix them in a chat):"
  sed 's/^/  /' /tmp/branch.fails
  MAIN_RED=1
  return 0
}

MAIN_RED=""
FAILED=""; DONE=""; MERGED=""
for attempt in 1 2 3; do
  git fetch -q --prune origin || exit 1
  git checkout -q -B main origin/main || exit 1
  START=$(git rev-parse HEAD)
  BRANCHES=$(git for-each-ref --format='%(refname:short)' refs/remotes/origin/chat/ | sed 's#^origin/##' | sort)
  [ -z "$BRANCHES" ] && { echo "Nothing waiting."; exit 0; }
  DONE=""; FAILED=""; MERGED=""
  for b in $BRANCHES; do
    if [ "$(git rev-list --count HEAD..origin/$b)" = "0" ]; then DONE="$DONE $b"; continue; fi  # already in main
    # the chat's own description: its newest commit that is not a merge (safe-push.sh merges main in after the wip commit)
    SUBJ=$(git log -1 --no-merges --format=%s origin/main..origin/$b | sed 's/^wip: *//; s/^Build [0-9]*: *//')
    [ -n "$SUBJ" ] || SUBJ=$(git log -1 --format=%s origin/$b | sed 's/^wip: *//; s/^Build [0-9]*: *//')
    PREV=$(git rev-parse HEAD)
    if ! python3 "$AUTO_MERGE_COPY/check_overlap.py" HEAD "origin/$b"; then
      echo "Concurrent changes in $b. Branch kept for review."
      FAILED="$FAILED $b"; continue
    fi
    if ! git merge --squash origin/$b >/tmp/merge.out 2>&1; then
      echo "CONFLICT in $b - left for its chat to fix"; git merge --abort 2>/dev/null; git reset -q --hard "$PREV"; FAILED="$FAILED $b"; continue
    fi
    if git diff --cached --quiet; then DONE="$DONE $b"; continue; fi   # nothing new
    # The Actions token is not allowed to change workflow files, so those need the owner.
    if git diff --cached --name-only | grep -q '^\.github/workflows/'; then
      echo "$b changes .github/workflows/ - GitHub only lets the owner merge that (open a pull request). Branch kept."
      git reset -q --hard "$PREV"; FAILED="$FAILED $b"; continue
    fi
    # The merge rules themselves run with that token, so a change to them needs the owner too.
    if git diff --cached --name-only | grep -qxE 'scripts/(auto-merge\.sh|check_overlap\.py)'; then
      echo "$b changes the merge rules (scripts/auto-merge.sh or scripts/check_overlap.py) - the owner merges that" \
           "by hand (open a pull request). Branch kept."
      git reset -q --hard "$PREV"; FAILED="$FAILED $b"; continue
    fi
    LAST=$(git log --format=%s | grep -io '^build [0-9]*' | grep -o '[0-9]*' | sort -n | tail -1)
    N=$(( ${LAST:-0} + 1 ))
    git commit -q -m "Build $N: $SUBJ" -m "From $b" || exit 1        # safe-push.sh looks for this line to know its work is in main
    if checks; then DONE="$DONE $b"; MERGED="$MERGED $b=$N"; echo "Merged $b as Build $N"
    else echo "TESTS FAILED for $b - not merged, branch kept"; git reset -q --hard "$PREV"; FAILED="$FAILED $b"; fi
  done
  if [ "$(git rev-list --count origin/main..HEAD)" = "0" ]; then break; fi
  if git push -q origin HEAD:main; then break; fi
  echo "main moved while merging (try $attempt) - redoing on top of it"
  [ "$attempt" = 3 ] && { echo "Could not push to main after 3 tries."; exit 1; }
done

# remove branches that are now inside main
for b in $DONE; do
  tested=$(git rev-parse "refs/remotes/origin/$b") || exit 1
  # Delete only the exact revision we tested. A newer save must stay queued.
  git push -q --force-with-lease="refs/heads/$b:$tested" origin ":refs/heads/$b" || {
    echo "$b changed or cleanup failed. Check the queue."
    FAILED="$FAILED $b"
  }
done

# Pushes made with the Actions token don't start other workflows, so ask "Publish site" to run
# when the merged work touches the published page.
if [ -n "$MERGED" ] && command -v gh >/dev/null \
   && git diff --name-only "$START" HEAD | grep -qE '^(pipeline/|ui/|scripts/build_site\.py|filters\.toml)'; then
  gh workflow run publish-site.yml --ref main >/dev/null 2>&1 && echo "Asked Publish site to run." || echo "Could not start Publish site (run it from the Actions tab)."
fi
# The browser checks (Chromium, Firefox, WebKit; checks.yml) take too long to hold up every chat, so they run after the
# merge instead: a red "Checks" run on main is a warning to fix in a chat, not a block.
if [ -n "$MERGED" ] && command -v gh >/dev/null \
   && git diff --name-only "$START" HEAD | grep -qE '^(pipeline/|ui/|tests/|e2e/|requirements\.txt)'; then
  gh workflow run checks.yml --ref main >/dev/null 2>&1 && echo "Asked Checks (browser checks) to run on main." || echo "Could not start Checks (run it from the Actions tab)."
fi
[ -n "$MAIN_RED" ] && echo "::warning::main has failing tests that were there before these merges (listed above). Fix them in a chat."
if [ -n "$FAILED" ]; then echo "NOT MERGED:$FAILED"; exit 1; fi
exit 0
