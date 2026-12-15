#!/usr/bin/env bash
# Start Job Finder's job board in the background, unless it is already running.
#
# Run automatically by .devcontainer/devcontainer.json when the Codespace starts or resumes (postStartCommand) and when a
# window connects to it (postAttachCommand). Safe to run any number of times, by hand too:   bash scripts/start_web.sh
#
#  * If something already answers on the port, nothing is started (no second server). If that something is not
#    Job Finder, it says so and leaves it alone.
#  * Two runs at the same moment cannot both start a server (a lock file in /tmp).
#  * Without saved jobs (data/normalized/jobs.json) it starts nothing and says why.
#  * It never pulls, resets, cleans, deletes or changes any file in the project. Its only output files are the log and
#    lock in /tmp.
#  * The server listens on 127.0.0.1 only; Codespaces forwards the port as Private unless you change that yourself.
#
# Settings for tests (normally left unset): JF_PORT, JF_LOG, JF_LOCK, JF_WAIT, JF_CMD.
set -u
cd "$(dirname "$0")/.." || exit 0
PORT="${JF_PORT:-8000}"
LOG="${JF_LOG:-/tmp/job-finder-web.log}"
LOCK="${JF_LOCK:-/tmp/job-finder-web.lock}"
WAIT="${JF_WAIT:-90}"
PY="$(command -v python || command -v python3)"

# who answers on the port: "jobfinder", "other" or "none"
who() {
  "$PY" - "$PORT" <<'PYCODE'
import http.client, socket, sys
port = int(sys.argv[1])
s = socket.socket()
s.settimeout(1)
if s.connect_ex(("127.0.0.1", port)) != 0:
    print("none"); sys.exit()
s.close()
try:
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    c.request("GET", "/")
    print("jobfinder" if (c.getresponse().getheader("Server") or "").startswith("JobFinder") else "other")
except Exception:
    print("other")
PYCODE
}

exec 9>"$LOCK"
if ! flock -n 9; then
  echo "Job Finder: another start is already in progress; not starting a second one."
  exit 0
fi

case "$(who)" in
  jobfinder) echo "Job Finder is already running on port $PORT; not starting a second one."; exit 0 ;;
  other) echo "Job Finder: port $PORT is already used by another program, so Job Finder was not started."
         echo "  Stop that program, then run:  bash scripts/start_web.sh"; exit 0 ;;
esac

if [ -z "${JF_CMD:-}" ] && [ ! -f data/normalized/jobs.json ]; then
  echo "Job Finder: no saved jobs yet (data/normalized/jobs.json), so the job board was not started. Pull the latest main."
  exit 0
fi

CMD="${JF_CMD:-"$PY" -m pipeline.web --port "$PORT"}"
# setsid + nohup: the server keeps running after this script and the Codespace start step finish.
# 9>&- : the server must not keep the lock, or later runs would think a start is still in progress.
nohup setsid bash -c "$CMD" >"$LOG" 2>&1 </dev/null 9>&- &

for _ in $(seq 1 "$WAIT"); do
  case "$(who)" in
    jobfinder) echo "Job Finder started on port $PORT (open it from the PORTS tab). Log: $LOG"; exit 0 ;;
    other) echo "Job Finder: port $PORT is now used by another program. Log: $LOG"; exit 0 ;;
  esac
  sleep 1
done
echo "Job Finder did not start within $WAIT seconds. The reason is in $LOG"
tail -n 5 "$LOG" 2>/dev/null
exit 0
