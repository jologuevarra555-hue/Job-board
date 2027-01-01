#!/usr/bin/env bash
# Runs on GitHub (see .github/workflows/auto-merge.yml). Also safe to run by hand.
# Takes every branch named chat/* and merges it into main ONE AT A TIME:
#   - gives each one the next Build number (highest "Build N" on main + 1)
#   - runs the Python test suite on the merged result
#   - a branch that conflicts, or that makes a test fail which passes on main, is left alone (nothing is lost)
#     and the run turns red. Tests that main already fails (for example after new job data) don't block a branch;
#     the run lists them so they get fixed.
#   - each merged branch is published and deleted at once, so a restart or a stopped run never loses finished work
#   - a branch whose work is all inside a newer waiting branch (a chat that saved again before the first save went in)
#     is not tested or merged by itself: it goes in, and is deleted, together with the newer one
# Because it handles ALL waiting branches in one go, it doesn't matter if GitHub skips
# a queued run: the next run picks everything up.
#
# Security: a chat branch is untrusted code, and this job holds a token that can push to main. So:
#   - this script, check_overlap.py and run_tests.py run from a copy taken from main before any branch is merged in,
#     so a branch cannot change them while they run;
#   - a branch's code (its tests and any packages it adds) only runs inside a throwaway Docker container that gets
#     a plain copy of the files in a new git repository: no history, no remote, no token, no secrets.
#     On GitHub, no Docker means no merge.
#   - safety checks (scripts/review_check.py) look at what each branch changes. A risky branch is held, not merged,
#     and every held branch is listed for the owner on the private dashboard (Code review) through a signed
#     queue.json on the review-queue branch. The owner's Accept starts this script again with APPROVED set to that
#     branch and exact commit (review-decision.yml checks the dashboard's signature first); tests still run.
#   - an Accept is also kept as refs/approvals/<commit>/<dashboard's signature>, so it still counts when this run is
#     out of time or was cancelled (2026-12-26: an accepted change was never published). The signature is checked again
#     here, so nobody else can make one. Accepted branches go first.
#   - the dashboard's list is made by look_over: before the first test, whenever something is saved or accepted while tests run,
#     and at the end. Until 2026-12-30 it was made only at the end, so a change could wait half an hour to be seen.
set -u
cd "$(git rev-parse --show-toplevel)" || exit 1
if [ -z "${AUTO_MERGE_COPY:-}" ]; then
  AUTO_MERGE_COPY=$(mktemp -d) || exit 1
  cp scripts/auto-merge.sh scripts/check_overlap.py scripts/review_check.py scripts/run_tests.py "$AUTO_MERGE_COPY/" || exit 1
  AUTO_MERGE_COPY="$AUTO_MERGE_COPY" exec bash "$AUTO_MERGE_COPY/auto-merge.sh" "$@"
fi
git config core.quotePath false        # names with accents as they are, so the checks on names below see them
git config user.name  "jologuevarra555-hue"
git config user.email "316733398+jologuevarra555-hue@users.noreply.github.com"

# sources.json (the employer list) is combined employer by employer, so chats adding different ones don't clash
git config merge.employers.driver "python3 '$AUTO_MERGE_COPY/check_overlap.py' merge %O %A %B"
echo "/sources.json merge=employers" >"$(git rev-parse --git-path info/attributes)" || exit 1

REVIEW="$AUTO_MERGE_COPY/review_check.py"
QLINES=$(mktemp)                       # the dashboard's list as look_over is making it
TESTED=$(mktemp)                       # its entries for branches whose tests failed: look_over runs no tests, so it can't know
WORK=$(mktemp -d)                      # small files that judge leaves for hold
# Where the branches and the owner's approvals are read from. look_over has copies of its own, because it fetches while a test
# is running: the merge itself must keep the exact revision it is testing (remove_branch).
REFS=refs/remotes/origin; YES=refs/approvals

# Describe branch $1, held for reason $2 (see KINDS in review_check.py), for the dashboard: one line on the list $5, with an
# optional details file $3 and flags file $4. Nothing is lost.
describe() {
  python3 "$REVIEW" item "$1" "$(git rev-parse "$REFS/$1")" "$2" "$SUBJ" "${4:--}" "${3:--}" >>"$5" \
    || echo "Could not describe $1 for the dashboard."
}
# True when the owner accepted exactly this branch at exactly this commit.
approved() {
  local sha ref; sha=$(git rev-parse "$REFS/$1") || return 1
  case " $SPENT " in *" $sha "*) return 1 ;; esac
  [ "${APPROVED:-}" = "$1 $sha" ] && return 0
  for ref in $(git for-each-ref --format='%(refname)' "$YES/$sha/"); do
    python3 "$REVIEW" verify accept "$1" "$sha" "${ref##*/}" >/dev/null 2>&1 && return 0
  done
  return 1
}
# An approval counts for one test of that commit. After it is published, fails a test or is thrown away, it is removed.
SPENT=""
spend() {
  SPENT="$SPENT $1"
  local ref
  for ref in $(git for-each-ref --format='%(refname)' "refs/approvals/$1/"); do
    git push -q origin ":$ref" 2>/dev/null || echo "Could not remove the used approval of $1."
    git update-ref -d "$ref"
  done
}
# Approvals whose branch is gone (published, rejected, or saved again as something else).
old_approvals() {
  local sha
  for sha in $(git for-each-ref --format='%(refname)' refs/approvals/ | cut -d/ -f3 | sort -u); do
    git for-each-ref --format='%(objectname)' refs/remotes/origin/chat/ | grep -qxF "$sha" || spend "$sha"
  done
}

# Publish the list of held branches (signed with REVIEW_KEY) to the review-queue branch, if it changed or was signed
# with an older key.
publish_queue() {
  local file blob tree parent commit try; file=$(mktemp)
  for try in 1 2 3; do
    # A branch the owner rejected during this run is gone and must not come back on the list; a decision may also have
    # changed the list meanwhile (review_check.py refresh), so start from the newest one every time.
    git ls-remote origin 'refs/heads/chat/*' >"$file.refs" || { echo "Could not update the dashboard's review list."; return 0; }
    sed 's#^.*refs/heads/##' "$file.refs" >"$file.live"
    git fetch -q origin +refs/heads/review-queue:refs/remotes/origin/review-queue 2>/dev/null
    python3 "$REVIEW" queue "$QLINES" "$file.live" >"$file" || return 0
    if git show origin/review-queue:queue.json >"$file.old" 2>/dev/null && python3 "$REVIEW" up-to-date "$file.old" "$file"; then return 0; fi
    blob=$(git hash-object -w "$file") && tree=$(printf '100644 blob %s\tqueue.json\n' "$blob" | git mktree) || return 0
    parent=$(git rev-parse -q --verify origin/review-queue 2>/dev/null)
    commit=$(git commit-tree "$tree" ${parent:+-p "$parent"} -m "Review queue updated") || return 0
    git push -q origin "$commit:refs/heads/review-queue" && { echo "Updated the dashboard's review list."; return 0; }
  done
  echo "Could not update the dashboard's review list."
}

# Look at branch $1 without running anything of it: put it on top of the commit checked out here (staged, not committed) and
# decide whether it may go on to the tests. 0 = yes; 2 = there is nothing new in it; 1 = it is held, for reason WHY, with
# $WORK/details and $WORK/flags about it, and everything is put back as it was. SUBJ is the chat's own description.
judge() {
  local at; at=$(git rev-parse HEAD); WHY=""
  rm -f "$WORK/details" "$WORK/flags"
  # its newest commit that is not a merge (safe-push.sh merges main in after the wip commit)
  SUBJ=$(git log -1 --no-merges --format=%s "$REFS/main..$REFS/$1" | sed 's/^wip: *//; s/^Build [0-9]*: *//')
  [ -n "$SUBJ" ] || SUBJ=$(git log -1 --format=%s "$REFS/$1" | sed 's/^wip: *//; s/^Build [0-9]*: *//')
  if ! python3 "$AUTO_MERGE_COPY/check_overlap.py" HEAD "$REFS/$1" >"$WORK/details" 2>&1; then
    cat "$WORK/details"
    echo "Concurrent changes in $1. Branch kept for review."
    WHY=overlap; return 1
  fi
  if ! git merge --squash "$REFS/$1" >/tmp/merge.out 2>&1; then
    echo "CONFLICT in $1 - left for its chat to fix"
    { echo "Files changed by both:"; git diff --name-only --diff-filter=U; } >"$WORK/details" 2>/dev/null
    git merge --abort 2>/dev/null; git reset -q --hard "$at"; WHY=conflict; return 1
  fi
  git diff --cached --quiet && return 2
  # The Actions token is not allowed to change workflow files, so those need the owner.
  if git diff --cached --name-only | grep -q '^\.github/workflows/'; then
    echo "$1 changes .github/workflows/ - GitHub only lets the owner merge that (open a pull request). Branch kept."
    git diff --cached --name-only | grep '^\.github/workflows/' >"$WORK/details"
    git reset -q --hard "$at"; WHY=workflow; return 1
  fi
  # The merge rules themselves run with that token, so a change to them needs the owner too.
  local rules='scripts/(auto-merge\.sh|check_overlap\.py|review_check\.py|run_tests\.py)'
  if git diff --cached --name-only | grep -qxE "$rules" && ! approved "$1"; then
    echo "$1 changes the merge rules - waiting for the owner's review on the dashboard. Branch kept."
    git diff --cached --name-only | grep -xE "$rules" >"$WORK/details"
    python3 "$REVIEW" flags "$at" "$REFS/$1" >"$WORK/flags" 2>/dev/null || echo "[]" >"$WORK/flags"
    git reset -q --hard "$at"; WHY=rules; return 1
  fi
  # The safety checks. A risky change waits for the owner, unless the owner accepted this exact commit. They get the branch too,
  # because the name tells what the weekly improver made (chat/improve-...), and that always waits.
  if ! python3 "$REVIEW" flags "$at" "$REFS/$1" >"$WORK/flags" 2>"$WORK/details"; then
    cat "$WORK/details"; git reset -q --hard "$at"; WHY=other; return 1
  fi
  rm -f "$WORK/details"
  if [ "$(cat "$WORK/flags")" != "[]" ]; then
    if approved "$1"; then echo "$1 was accepted by the owner on the dashboard."
    else
      echo "$1 needs the owner's review (dashboard > Code review):"
      python3 -c 'import json,sys; [print("  -", f["title"]) for f in json.load(open(sys.argv[1]))]' "$WORK/flags"
      git reset -q --hard "$at"; WHY=flagged; return 1
    fi
  fi
  return 0
}

# Make and publish the dashboard's list: judge every waiting branch in a copy of the project of its own, so that this can be
# done while a test is running. A branch that may go on to its tests is not on the list, unless this commit already failed them.
LOOK=""; SEEN=""
look_over() {
  local now; now=$(git ls-remote origin 'refs/heads/chat/*' refs/heads/main 'refs/approvals/*') || return 0
  [ "$now" = "$SEEN" ] && return 0
  if [ -z "$LOOK" ]; then
    LOOK=$(mktemp -d)/look
    git worktree prune
    git worktree add -q --detach "$LOOK" HEAD || { LOOK=""; echo "Could not look over the waiting changes."; return 0; }
  fi
  SEEN="$now"
  (
    REFS=refs/look/heads; YES=refs/look/approvals; WORK=$(mktemp -d)
    cd "$LOOK" || exit 0
    # --refmap="": without it git also moves refs/remotes/origin/*, and a save made during the test would be removed as if tested
    git fetch -q --prune --refmap="" origin '+refs/heads/*:refs/look/heads/*' '+refs/approvals/*:refs/look/approvals/*' || exit 0
    git reset -q --hard refs/look/heads/main || exit 0
    : >"$QLINES"
    for b in $(git for-each-ref --format='%(refname)' refs/look/heads/chat/ | sed 's#^refs/look/heads/##' | sort); do
      if newer_copy "$b" >/dev/null && ! approved "$b"; then continue; fi          # it goes in with the newer one
      judge "$b" >/dev/null; case $? in
        1) describe "$b" "$WHY" "$WORK/details" "$WORK/flags" "$QLINES" ;;
        0) sha=$(git rev-parse "$REFS/$b")
           approved "$b" || grep -F "\"branch\": \"$b\", \"sha\": \"$sha\"" "$TESTED" | tail -1 >>"$QLINES" ;;
      esac
      git reset -q --hard refs/look/heads/main
    done
    publish_queue
    rm -rf "$WORK"
  )
}
# Wait for the tests running as process $1, and keep the dashboard's list up to date meanwhile.
LOOK_EVERY=${LOOK_EVERY:-15}           # seconds
wait_for() {
  local n=0
  while kill -0 "$1" 2>/dev/null; do
    sleep 1; n=$((n + 1))
    [ $((n % LOOK_EVERY)) = 0 ] && look_over
  done
  wait "$1"
}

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
    # run_tests.py (several test files at once) is main's copy, read-only: a branch cannot swap in its own.
    timeout 20m docker run --rm -v "$W:/w" -v "$AUTO_MERGE_COPY/run_tests.py:/run_tests.py:ro" -w /w -e HOME=/tmp --user "$(id -u):$(id -g)" \
      --cap-drop ALL --security-opt no-new-privileges --pids-limit 1024 "$TEST_IMAGE" sh -c \
      'pip install -q --user --no-warn-script-location -r requirements.txt >/tmp/pip.out 2>&1 ||
         { echo "Could not install requirements.txt:"; tail -15 /tmp/pip.out; exit 1; }
       python3 /run_tests.py' >"$2" 2>&1 &
    wait_for $!; rc=$?
  elif [ "${GITHUB_ACTIONS:-}" = "true" ]; then
    echo "Docker is not available, so the tests cannot run safely. Nothing is merged." >"$2"; rc=1
  else
    # By hand on your own computer: the tests run here, as before.
    (cd "$W" && python3 "$AUTO_MERGE_COPY/run_tests.py") >"$2" 2>&1 &
    wait_for $!; rc=$?
  fi
  rm -rf "$W"
  return $rc
}

checks() {
  for f in ui/*.js scripts/*.js; do      # node --check only reads the file; it runs none of it
    [ -f "$f" ] || continue
    node --check "$f" 2>/tmp/js.err || { cat /tmp/js.err; cp /tmp/js.err "$WORK/details"; return 1; }
  done
  run_tests HEAD /tmp/tests.out && return 0       # a chat may have added a package: installed in the container
  failing_tests /tmp/tests.out >/tmp/branch.fails
  tail -30 /tmp/tests.out >"$WORK/details"
  [ -s /tmp/branch.fails ] || { tail -40 /tmp/tests.out; return 1; }     # the suite did not even run
  main_failures || { tail -40 /tmp/tests.out; return 1; }
  if comm -23 /tmp/branch.fails /tmp/base.fails | grep -q .; then
    echo "Tests that pass on main but fail with this branch:"; comm -23 /tmp/branch.fails /tmp/base.fails | sed 's/^/  /'
    comm -23 /tmp/branch.fails /tmp/base.fails >"$WORK/details"
    tail -40 /tmp/tests.out; return 1
  fi
  echo "main already fails these tests (not caused by this branch, merging anyway; fix them in a chat):"
  sed 's/^/  /' /tmp/branch.fails
  MAIN_RED=1
  return 0
}

# Remove branch $1, which is now inside main. Only the exact revision we tested: a newer save must stay queued.
remove_branch() {
  local tested; tested=$(git rev-parse "refs/remotes/origin/$1") || return 1
  git push -q --force-with-lease="refs/heads/$1:$tested" origin ":refs/heads/$1" || {
    echo "$1 changed or cleanup failed. Check the queue."
    KEPT="$KEPT $1"
  }
}

# A newer waiting branch that holds everything in branch $1, if there is one. Of two branches at the same commit, the
# last by name counts as the newer.
newer_copy() {
  local c
  for c in $(git for-each-ref --format='%(refname)' --contains "$REFS/$1" "$REFS/chat/" | sort -r); do
    c=${c#"$REFS/"}
    [ "$c" = "$1" ] && continue
    if [ "$(git rev-parse "$REFS/$c")" = "$(git rev-parse "$REFS/$1")" ] && [[ "$c" < "$1" ]]
    then continue; fi
    echo "$c"; return 0
  done
  return 1
}
# The other waiting branches whose work is all inside branch $1: they go in together with it.
older_copies() {
  git for-each-ref --format='%(refname)' --merged "refs/remotes/origin/$1" refs/remotes/origin/chat/ \
    | sed 's#^refs/remotes/origin/##' | grep -vxF "$1"
}

# Publish the merge that was just tested (HEAD, on top of $PREV). When the collection robots saved job data meanwhile, it goes
# on top of that without a new test: they save every ten minutes, and testing again each time held every waiting save up.
# Those saves touch only data/ and are never tested themselves. Anything else on main, or a file this merge changes too: no.
publish_merge() {
  local tested new t
  tested=$(git rev-parse HEAD)
  for t in 1 2 3 4 5 6; do
    git push -q origin HEAD:main && return 0
    git fetch -q origin main || return 1
    new=$(git diff --name-only "$PREV" origin/main | sort)
    [ -n "$new" ] || return 1                                  # main did not move: it is something else
    grep -qv '^data/' <<<"$new" && return 1
    [ -z "$(comm -12 <(echo "$new") <(git diff --name-only "$PREV" "$tested" | sort))" ] || return 1
    echo "Only job data was saved on main meanwhile. Putting the tested merge on top of it."
    git checkout -q -B main origin/main && git cherry-pick "$tested" >/dev/null 2>&1 \
      || { git cherry-pick --abort 2>/dev/null; return 1; }
  done
  return 1
}

# Token pushes don't trigger Pages. Dispatch after the tested commit reaches main,
# while the remaining branches are still waiting. Pages serializes deployments.
request_site() {
  if gh workflow run publish-site.yml --ref main; then
    NEED_SITE=""
    echo "Asked Publish site to run."
  else
    NEED_SITE=1
    echo "::warning::Could not start Publish site."
  fi
}
NEED_SITE=""
# Tests that failed in an earlier run: that commit stays on the list until it is tested again.
if git fetch -q origin +refs/heads/review-queue:refs/remotes/origin/review-queue 2>/dev/null; then
  git show origin/review-queue:queue.json 2>/dev/null | python3 "$REVIEW" failed-tests >"$TESTED" || : >"$TESTED"
fi
look_over
MAIN_RED=""; MERGED=""; KEPT=""; FIRST=""; GAVE_UP=""; tries=0
TIME_LIMIT=${TIME_LIMIT:-720}      # seconds; GitHub stops this job after 20 minutes, so no new test run starts after 12
while :; do
  git fetch -q --prune origin '+refs/heads/*:refs/remotes/origin/*' '+refs/approvals/*:refs/approvals/*' || exit 1
  git checkout -q -B main origin/main || exit 1
  old_approvals
  START=$(git rev-parse HEAD); FIRST=${FIRST:-$START}
  BRANCHES=$(git for-each-ref --format='%(refname:short)' refs/remotes/origin/chat/ | sed 's#^origin/##' | sort)
  [ -z "$BRANCHES" ] && echo "Nothing waiting."
  FIRST_UP=""; REST=""                       # what the owner accepted goes first, while there is time to test it
  for b in $BRANCHES; do if approved "$b"; then FIRST_UP="$FIRST_UP $b"; else REST="$REST $b"; fi; done
  BRANCHES="$FIRST_UP $REST"
  FAILED=""; LATER=""; MOVED=""
  for b in $BRANCHES; do
    git rev-parse -q --verify "refs/remotes/origin/$b" >/dev/null || continue        # went in with a newer copy just now
    if [ "$(git rev-list --count HEAD..origin/$b)" = "0" ]; then remove_branch "$b"; continue; fi  # already in main
    if NEWER=$(newer_copy "$b") && ! approved "$b"; then
      echo "$b: everything in it is also in $NEWER, which is waiting too. It goes in with that one."; continue
    fi
    OLDER=$(older_copies "$b")
    PREV=$(git rev-parse HEAD)
    judge "$b"; case $? in
      1) FAILED="$FAILED $b"; continue ;;
      2) for o in $b $OLDER; do remove_branch "$o"; done; continue ;;      # nothing new
    esac
    if [ "$SECONDS" -gt "$TIME_LIMIT" ]; then git reset -q --hard "$PREV"; LATER="$LATER $b"; continue; fi
    LAST=$(git log --format=%s | grep -io '^build [0-9]*' | grep -o '[0-9]*' | sort -n | tail -1)
    N=$(( ${LAST:-0} + 1 ))
    # safe-push.sh looks for its "From" line to know its work is in main
    git commit -q -m "Build $N: $SUBJ" -m "$(printf 'From %s\n' $b $OLDER)" || exit 1
    if ! checks; then
      echo "TESTS FAILED for $b - not merged, branch kept"; git reset -q --hard "$PREV"
      FAILED="$FAILED $b"; describe "$b" tests "$WORK/details" - "$TESTED"
      spend "$(git rev-parse "refs/remotes/origin/$b")"; continue
    fi
    publish_merge || { MOVED=1; break; }
    MERGED="$MERGED $b=$N"; tries=0; echo "Merged $b as Build $N"
    if command -v gh >/dev/null && ! git diff --quiet "$PREV" HEAD -- pipeline/ ui/ scripts/build_site.py scripts/site_cache.py scripts/site_changed.py filters.toml; then
      request_site
    fi
    spend "$(git rev-parse "refs/remotes/origin/$b")"
    for o in $b $OLDER; do remove_branch "$o"; done
  done
  [ -n "$MOVED" ] || break
  tries=$((tries + 1)); echo "main moved while testing $b (try $tries) - testing it again on top of it"
  git reset -q --hard "$PREV"
  [ "$tries" = 3 ] && { echo "Could not push to main after 3 tries."; GAVE_UP=1; break; }
done
FAILED="$FAILED$KEPT"
SEEN=""; look_over
[ -n "$LOOK" ] && git worktree remove --force "$LOOK" 2>/dev/null
# Out of time with saves still waiting: a new run takes them. Only after a merge, so it can't go round for nothing.
if [ -n "$LATER" ]; then
  echo "No time left for:$LATER"
  if [ -n "$MERGED" ] && command -v gh >/dev/null; then
    gh workflow run auto-merge.yml --ref main >/dev/null 2>&1 && echo "Asked for another run." || echo "Could not ask for another run (run Auto merge from the Actions tab)."
  fi
fi

# Retry a failed dispatch once. A later successful dispatch already covers earlier builds.
if [ -n "$NEED_SITE" ]; then request_site; fi
# The browser checks (Chromium, Firefox, WebKit; checks.yml) take too long to hold up every chat, so they run after the
# merge instead: a red "Checks" run on main is a warning to fix in a chat, not a block.
if [ -n "$MERGED" ] && command -v gh >/dev/null \
   && git diff --name-only "$FIRST" HEAD | grep -qE '^(pipeline/|ui/|tests/|e2e/|requirements\.txt)'; then
  gh workflow run checks.yml --ref main >/dev/null 2>&1 && echo "Asked Checks (browser checks) to run on main." || echo "Could not start Checks (run it from the Actions tab)."
fi
[ -n "$MAIN_RED" ] && echo "::warning::main has failing tests that were there before these merges (listed above). Fix them in a chat."
[ -n "$FAILED" ] && echo "NOT MERGED:$FAILED"
[ -z "$FAILED$GAVE_UP" ]
