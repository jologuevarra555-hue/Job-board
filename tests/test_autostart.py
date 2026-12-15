"""Automatic start of the web page in the Codespace (.devcontainer/devcontainer.json + scripts/start_web.sh).

The start script is run for real, on a spare port, with a tiny stand-in server that answers like Job Finder (so no saved
jobs are needed). It must start one server, never a second, leave another program's port alone, start
nothing without saved jobs, and never change project files."""
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "start_web.sh"
DEVCONTAINER = ROOT / ".devcontainer" / "devcontainer.json"
STUB = ("import http.server as h, sys\n"
        "class H(h.BaseHTTPRequestHandler):\n"
        "    server_version = 'JobFinder'\n"
        "    def do_GET(self):\n"
        "        self.send_response(200); self.end_headers(); self.wfile.write(b'ok')\n"
        "    def log_message(self, *a): pass\n"
        "h.ThreadingHTTPServer(('127.0.0.1', int(sys.argv[1])), H).serve_forever()\n")


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def listeners(port):
    out = subprocess.run(["ps", "-eo", "pid,args"], capture_output=True, text=True).stdout
    return [int(l.split()[0]) for l in out.splitlines() if f"stub.py {port}" in l]


class StartScript(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "scripts").mkdir()
        shutil.copy(SCRIPT, self.tmp / "scripts" / "start_web.sh")
        (self.tmp / "stub.py").write_text(STUB)
        self.port = free_port()
        self.env = {**os.environ, "JF_PORT": str(self.port), "JF_LOG": str(self.tmp / "web.log"),
                    "JF_LOCK": str(self.tmp / "web.lock"), "JF_WAIT": "20",
                    "JF_CMD": f"python3 {self.tmp / 'stub.py'} {self.port}"}

    def tearDown(self):
        for pid in listeners(self.port):
            try:
                os.killpg(os.getpgid(pid), signal.SIGTERM)
            except ProcessLookupError:
                pass
        shutil.rmtree(self.tmp, ignore_errors=True)

    def start(self, **env):
        r = subprocess.run(["bash", str(self.tmp / "scripts" / "start_web.sh")], env={**self.env, **env},
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)      # never fails the Codespace start step
        return r.stdout

    def test_starts_once_and_never_a_second_server(self):
        self.assertIn("started on port", self.start())
        self.assertEqual(len(listeners(self.port)), 1)
        self.assertIn("already running", self.start())
        self.assertEqual(len(listeners(self.port)), 1)

    def test_two_runs_at_the_same_moment_start_one_server(self):
        cmd = ["bash", str(self.tmp / "scripts" / "start_web.sh")]
        procs = [subprocess.Popen(cmd, env=self.env, stdout=subprocess.PIPE, text=True) for _ in range(2)]
        outs = [p.communicate(timeout=60)[0] for p in procs]
        self.assertEqual(sum("started on port" in o for o in outs), 1, outs)
        self.assertEqual(len(listeners(self.port)), 1)

    def test_starts_again_after_the_server_stopped(self):
        self.start()
        for pid in listeners(self.port):
            os.killpg(os.getpgid(pid), signal.SIGTERM)
        time.sleep(1)
        self.assertIn("started on port", self.start())
        self.assertEqual(len(listeners(self.port)), 1)

    def test_the_server_outlives_the_script_and_does_not_hold_the_lock(self):
        self.start()
        pid = listeners(self.port)[0]
        self.assertEqual(os.getpgid(pid), pid)            # its own session: not stopped when the start step ends
        fds = os.listdir(f"/proc/{pid}/fd")
        self.assertFalse(any(os.readlink(f"/proc/{pid}/fd/{fd}").endswith("web.lock") for fd in fds))

    def test_another_program_on_the_port_is_left_alone(self):
        other = subprocess.Popen(["python3", "-m", "http.server", str(self.port), "--bind", "127.0.0.1"],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(50):
                with socket.socket() as s:
                    if s.connect_ex(("127.0.0.1", self.port)) == 0:
                        break
                time.sleep(0.1)
            out = self.start()
            self.assertIn("used by another program", out)
            self.assertEqual(listeners(self.port), [])
        finally:
            other.terminate()
            other.wait()

    def test_nothing_starts_without_saved_jobs(self):
        env = dict(self.env)
        env.pop("JF_CMD")
        r = subprocess.run(["bash", str(self.tmp / "scripts" / "start_web.sh")], env=env, capture_output=True, text=True,
                           timeout=60)
        self.assertIn("no saved jobs yet", r.stdout)
        self.assertFalse((self.tmp / "web.log").exists())

    def test_a_failed_start_is_reported_with_the_reason(self):
        out = self.start(JF_CMD="python3 -c \"print('boom'); raise SystemExit(1)\"", JF_WAIT="3")
        self.assertIn("did not start", out)
        self.assertIn("boom", out)


class Configuration(unittest.TestCase):
    def config(self):
        return json.loads(re.sub(r"^\s*//.*$", "", DEVCONTAINER.read_text(encoding="utf-8"), flags=re.M))

    def test_starts_on_every_start_resume_and_attach(self):
        c = self.config()
        self.assertEqual(c["postStartCommand"], "bash scripts/start_web.sh")
        self.assertEqual(c["postAttachCommand"], "bash scripts/start_web.sh")
        self.assertEqual(c["forwardPorts"], [8000])

    def test_the_port_is_never_made_public(self):
        text = DEVCONTAINER.read_text(encoding="utf-8").lower()
        self.assertNotIn('"visibility"', text)
        self.assertNotIn("public", re.sub(r"^\s*//.*$", "", text, flags=re.M))

    def test_nothing_pulls_resets_or_deletes(self):
        code = SCRIPT.read_text(encoding="utf-8") + json.dumps(self.config())
        code = "\n".join(l for l in code.splitlines() if not l.lstrip().startswith("#"))
        for word in (r"\bgit\b", r"\brm\b", r"\bpull\b", r"\breset\b", r"\bclean\b", r"\bcheckout\b"):
            self.assertIsNone(re.search(word, code), word)

    def test_the_server_listens_only_on_this_machine(self):
        self.assertIn('ap.add_argument("--host", default="127.0.0.1"',
                      (ROOT / "pipeline" / "web.py").read_text(encoding="utf-8"))
        self.assertNotIn("--host", SCRIPT.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
