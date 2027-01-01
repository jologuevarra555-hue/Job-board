"""How saves of several chats are put together: scripts/check_overlap.py, safe-push.sh and auto-merge.sh."""
import hashlib
import hmac
import importlib.util
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("check_overlap", ROOT / "scripts" / "check_overlap.py")
co = importlib.util.module_from_spec(spec)
spec.loader.exec_module(co)


def text(*rows, **more):
    return json.dumps({**more, "sources": [{"id": i, "company": c, "enabled": on} for i, c, on in rows]},
                      indent=2, ensure_ascii=False) + "\n"


# New ones are added switched off: one that goes live waits for the owner (tests/test_review_check.py, 2027-01-01)
A, B, X, Y = ("a", "Aa", True), ("b", "Bé", True), ("x", "Xx", False), ("y", "Yy", False)
B_OFF = ("b", "Bé", False)


class EmployerList(unittest.TestCase):
    def test_different_employers_are_put_together(self):
        self.assertEqual(co.combine(text(A, B), text(A, B, X), text(A, B, Y)), text(A, B, Y, X))
        self.assertEqual(co.combine(text(A, B), text(A, B_OFF), text(A, Y, B)), text(A, Y, B_OFF))
        self.assertEqual(co.combine(text(A, B), text(B), text(A, B, X)), text(B, X))              # one took A off
        self.assertEqual(co.combine(text(A), text(A, X), text(A, X, Y)), text(A, X, Y))           # the same X on both sides
        self.assertEqual(co.combine(text(A), text(A), text(X, A)), text(A, X))

    def test_the_same_employer_is_left_for_a_chat(self):
        for ours, theirs in ((text(A, B_OFF), text(A, ("b", "Bee", False))),                       # both changed B
                             (text(A), text(A, B_OFF)),                                            # taken off / switched off
                             (text(A, B, X), text(A, B, ("x", "Other", False))),                   # both added id x
                             (text(A, B, X), text(A, B, ("x2", " XX", False))),                    # the same company twice
                             (text(A, B, X), text(A, B, Y, Y)), (text(A, B, X), "{"), (text(A, B, X), "[]"),
                             (text(A, B, note="1"), text(A, B, note="2"))):
            with self.assertRaises(co.Clash):
                co.combine(text(A, B), ours, theirs)

    def test_the_real_list_is_written_back_unchanged(self):
        now = (ROOT / "sources.json").read_text(encoding="utf-8")
        self.assertEqual(co.combine(now, now, now), now)


@unittest.skipUnless(shutil.which("git") and shutil.which("bash"), "needs git and bash")
class SavingAndMerging(unittest.TestCase):
    """The real scripts on a small practice project, with a folder standing in for GitHub."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.bin = self.dir / "bin"
        self.bin.mkdir()
        self.tool("docker", "exit 1")                                   # the practice project's one test runs right here
        self.tool("gh", f'echo "$@" >>"{self.dir}/gh.log"')
        self.env = {**{k: v for k, v in os.environ.items() if k not in ("GITHUB_ACTIONS", "REVIEW_KEY", "APPROVED")
                       and not k.startswith("GIT_")}, "PATH": f"{self.bin}:{os.environ['PATH']}", "HOME": str(self.dir),
                    "GIT_CONFIG_NOSYSTEM": "1", "AUTO_MERGE_COPY": ""}
        self.run_in(self.dir, "git", "init", "-q", "--bare", "-b", "main", "hub")
        self.owner = self.clone("owner")
        for name in ("auto-merge.sh", "safe-push.sh", "check_overlap.py", "review_check.py", "run_tests.py"):
            (self.owner / "scripts").mkdir(exist_ok=True)
            shutil.copy(ROOT / "scripts" / name, self.owner / "scripts")
        for path, body in (("pipeline/__init__.py", ""), ("notes.md", "one\n"), ("sources.json", text(A, B)),
                           ("tests/test_ok.py", "import unittest\n\n\nclass T(unittest.TestCase):\n    def test_ok(self):\n"
                                                "        self.assertIn('sources', open('sources.json').read())\n")):
            (self.owner / path).parent.mkdir(exist_ok=True)
            (self.owner / path).write_text(body, encoding="utf-8")
        self.run_in(self.owner, "git", "add", "-A")
        self.run_in(self.owner, "git", "commit", "-qm", "Build 1: start")
        self.run_in(self.owner, "git", "push", "-q", "origin", "HEAD:main")

    def tool(self, name, body):
        (self.bin / name).write_text(f"#!/bin/bash\n{body}\n")
        (self.bin / name).chmod(0o755)

    def run_in(self, where, *cmd, ok=True, **env):
        r = subprocess.run(cmd, cwd=where, env={**self.env, **env}, capture_output=True, text=True, timeout=120)
        if ok:
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout + r.stderr

    def clone(self, name):
        self.run_in(self.dir, "git", "clone", "-q", "hub", name)
        for k, v in (("user.name", "t"), ("user.email", "t@example.org")):
            self.run_in(self.dir / name, "git", "config", k, v)
        return self.dir / name

    def branch(self, name, rows, **files):
        chat = self.clone(name)
        (chat / "sources.json").write_text(text(*rows), encoding="utf-8")
        for path, body in files.items():
            (chat / path.replace("_", ".")).write_text(body)
        self.run_in(chat, "git", "commit", "-qam", f"wip: {name}")
        return chat

    def push(self, *names):
        for n in names:
            self.run_in(self.dir / n, "git", "push", "-q", "origin", f"HEAD:refs/heads/chat/{n}")

    def robot(self, **env):
        shutil.rmtree(self.dir / "robot", ignore_errors=True)
        return self.run_in(self.clone("robot"), "bash", "scripts/auto-merge.sh", ok=False, **env)

    def hub(self, *cmd):
        return self.run_in(self.dir / "hub", "git", *cmd).strip()

    def waiting(self):
        return self.hub("for-each-ref", "--format=%(refname:lstrip=3)", "refs/heads/chat/").split()

    def test_dispatch_after_each_tested_interface_merge(self):
        self.tool("gh", f'echo "$@ $(git log -1 --format=%s origin/main)" >>"{self.dir}/gh.log"')
        for name in ("one", "two"):
            chat = self.clone(name)
            (chat / "ui").mkdir()
            (chat / "ui" / (name + ".css")).write_text("body {color: green;}")
            self.run_in(chat, "git", "add", "ui")
            self.run_in(chat, "git", "commit", "-qm", name)
            self.push(name)
        log = self.robot()
        self.assertTrue((self.dir / "gh.log").exists(), log)
        calls = [line.split("Build ")[-1] for line in (self.dir / "gh.log").read_text().splitlines()
                 if line.startswith("workflow run publish-site.yml --ref main ")]
        self.assertEqual(calls, ["2: one", "3: two"], log)

    def test_waiting_saves_with_different_employers_all_go_in(self):
        self.branch("one", (A, B_OFF, X))
        self.branch("two", (A, B, Y))
        self.branch("three", (A, ("b", "Bee", False)))                                             # the same employer as "one"
        self.branch("two-files", (A, B, ("z", "Zz", False)), notes_md="mine\n")
        self.push("one", "three", "two", "two-files")
        # main moves while the first save is tested: that save alone is tested again, nothing else is lost
        hook = self.dir / "hub/hooks/update"
        hook.write_text(f'#!/bin/bash\n[ "$1" = refs/heads/main ] && [ ! -e "{self.dir}/moved" ] || exit 0\n'
                        f'touch "{self.dir}/moved"; exit 1\n')
        hook.chmod(0o755)
        said = self.robot()
        self.assertEqual(said.count("main moved while testing"), 1, said)
        self.assertEqual(self.waiting(), ["three"], said)
        self.assertIn("(both changed b)", said)
        rows = json.loads(self.hub("show", "main:sources.json"))["sources"]
        self.assertEqual({r["id"]: r["enabled"] for r in rows}, {"a": True, "b": False, "x": False, "y": False, "z": False})
        self.assertEqual(self.hub("show", "main:notes.md"), "mine")
        self.assertEqual(self.hub("log", "--format=%s", "main").splitlines(),
                         ["Build 4: two-files", "Build 3: two", "Build 2: one", "Build 1: start"])

    def lands_while_testing(self, path, body):
        """Someone else's save of that file reaches main during the first test, so the robot's push is refused."""
        other = self.clone("other")
        (other / path).parent.mkdir(parents=True, exist_ok=True)
        (other / path).write_text(body)
        self.run_in(other, "git", "add", "-A")
        self.run_in(other, "git", "commit", "-qm", "Update job data [skip ci]")
        self.run_in(other, "git", "push", "-q", "origin", "HEAD:refs/heads/later")
        hook = self.dir / "hub/hooks/pre-receive"
        hook.write_text("#!/bin/bash\nread old new ref\n"
                        f'[ "$ref" = refs/heads/main ] && [ ! -e "{self.dir}/landed" ] || exit 0\ntouch "{self.dir}/landed"\n'
                        "for v in $(git rev-parse --local-env-vars) GIT_QUARANTINE_PATH; do unset $v; done\n"
                        f'git -C "{self.dir}/hub" update-ref refs/heads/main refs/heads/later; exit 1\n')
        hook.chmod(0o755)

    def test_job_data_saved_meanwhile_does_not_cost_a_second_test(self):
        self.branch("one", (A, B, X))
        self.push("one")
        self.lands_while_testing("data/raw/a/postings.json", "{}\n")
        said = self.robot()
        self.assertIn("Only job data was saved on main meanwhile", said)
        self.assertNotIn("main moved while testing", said)
        self.assertEqual(self.waiting(), [], said)
        self.assertEqual(self.hub("log", "--format=%s", "main").splitlines(),
                         ["Build 2: one", "Update job data [skip ci]", "Build 1: start"])
        self.assertEqual(self.hub("log", "-1", "--format=%b", "main").strip(), "From chat/one")
        self.assertEqual(self.hub("show", "main:data/raw/a/postings.json"), "{}")

    def test_anything_else_saved_meanwhile_is_tested_again(self):
        self.branch("one", (A, B, X))
        self.push("one")
        self.lands_while_testing("pipeline/new.py", "x = 1\n")
        said = self.robot()
        self.assertEqual(said.count("main moved while testing"), 1, said)
        self.assertNotIn("Only job data", said)
        self.assertEqual(self.waiting(), [], said)

    def test_another_file_changed_by_two_chats_still_waits(self):
        self.branch("one", (A, B, X), notes_md="one\ntwo\n")
        self.branch("two", (A, B, Y), notes_md="zero\none\n")
        self.push("one", "two")
        self.assertIn("'notes.md'", self.robot())
        self.assertEqual(self.waiting(), ["two"])

    def save_again(self, name, rows, new_name, **files):
        """The same chat goes on working on top of its waiting save, and saves again."""
        chat = self.dir / name
        (chat / "sources.json").write_text(text(*rows), encoding="utf-8")
        for path, body in files.items():
            (chat / path.replace("_", ".")).write_text(body)
        self.run_in(chat, "git", "commit", "-qam", f"wip: {new_name}")
        self.run_in(chat, "git", "push", "-q", "origin", f"HEAD:refs/heads/chat/{new_name}")

    def test_an_older_copy_goes_in_with_the_newer_one(self):
        self.branch("one", (A, B, X), notes_md="first\n")
        self.push("one")
        self.save_again("one", (A, B, X, Y), "one-b", notes_md="second\n")
        self.save_again("one", (A, B_OFF, X, Y), "one-c", notes_md="third\n")
        said = self.robot()
        self.assertEqual(self.waiting(), [], said)
        self.assertIn("chat/one: everything in it is also in chat/one-c", said)
        self.assertEqual(self.hub("log", "--format=%s", "main").splitlines(), ["Build 2: one-c", "Build 1: start"])
        self.assertEqual(self.hub("show", "main:notes.md"), "third")
        # safe-push.sh of the chat that saved first finds its own name, so it reports the save as merged
        body = self.hub("log", "-1", "--format=%b", "main").splitlines()
        self.assertEqual(sorted(body), ["From chat/one", "From chat/one-b", "From chat/one-c"])

    def test_an_older_copy_waits_while_the_newer_one_is_held(self):
        self.branch("one", (A, B, X))
        self.push("one")
        self.save_again("one", (A, B, X, Y), "one-b")
        chat = self.dir / "one"
        (chat / "tests/test_ok.py").write_text("import unittest\n\n\nclass T(unittest.TestCase):\n    def test_ok(self):\n"
                                               "        self.fail('broken')\n")
        self.run_in(chat, "git", "commit", "-qam", "wip: breaks a test")
        self.run_in(chat, "git", "push", "-q", "origin", "HEAD:refs/heads/chat/one-b")
        said = self.robot()
        self.assertIn("test_ok (test_ok.T.test_ok)", said)
        self.assertIn("NOT MERGED: chat/one-b\n", said)
        self.assertEqual(self.waiting(), ["one", "one-b"])
        self.assertEqual(self.hub("log", "--format=%s", "main"), "Build 1: start")
        self.hub("update-ref", "-d", "refs/heads/chat/one-b")                                      # the owner rejects it
        said = self.robot()
        self.assertEqual(self.waiting(), [], said)
        self.assertEqual(self.hub("log", "-1", "--format=%s", "main"), "Build 2: one")

    def test_the_same_save_under_two_names_goes_in_once(self):
        self.branch("one", (A, B, X))
        self.push("one")
        self.run_in(self.dir / "one", "git", "push", "-q", "origin", "HEAD:refs/heads/chat/two")
        said = self.robot()
        self.assertEqual(self.waiting(), [], said)
        self.assertEqual(self.hub("log", "--format=%s", "main").splitlines(), ["Build 2: one", "Build 1: start"])

    def test_out_of_time_leaves_the_rest_waiting(self):
        self.branch("one", (A, B, X))
        self.push("one")
        self.assertIn("No time left for: one".replace("one", "chat/one"), self.robot(TIME_LIMIT="-1"))
        self.assertEqual(self.waiting(), ["one"])
        self.assertFalse((self.dir / "gh.log").exists())                                           # no endless new runs

    KEY = "k" * 40

    def held(self, name):
        """A branch that changes instructions, so it waits for the owner. Returns its commit."""
        chat = self.clone(name)
        (chat / "CLAUDE.md").write_text(name)
        self.run_in(chat, "git", "add", "-A")
        self.run_in(chat, "git", "commit", "-qm", f"wip: {name}")
        self.push(name)
        return self.run_in(chat, "git", "rev-parse", "HEAD").strip()

    def approve(self, name, sha, key=KEY):
        """What review-decision.yml keeps after an Accept."""
        signature = hmac.new(key.encode(), f"decision|accept|chat/{name}|{sha}".encode(), hashlib.sha256).hexdigest()
        self.run_in(self.dir / name, "git", "push", "-q", "origin", f"origin/main:refs/approvals/{sha}/{signature}")

    def approvals(self):
        return self.hub("for-each-ref", "--format=%(refname)", "refs/approvals/").split()

    def test_a_new_key_signs_the_same_list_again(self):
        """2026-12-27: the owner made a new key and the dashboard refused the list, because the robot saw no change in it."""
        self.held("one")
        commits = []
        for key in (self.KEY, self.KEY, "n" * 40):
            said = self.robot(REVIEW_KEY=key)
            saved = json.loads(self.hub("show", "review-queue:queue.json"))
            good = hmac.new(key.encode(), b"queue|" + saved["payload"].encode(), hashlib.sha256).hexdigest()
            self.assertEqual(saved["signature"], good, said)
            commits.append(self.hub("rev-parse", "review-queue"))
        self.assertEqual(commits[0], commits[1])                             # nothing new: not published again
        self.assertNotEqual(commits[1], commits[2])

    def listed(self):
        saved = json.loads(self.hub("show", "review-queue:queue.json"))
        good = hmac.new(self.KEY.encode(), b"queue|" + saved["payload"].encode(), hashlib.sha256).hexdigest()
        return [i["branch"] for i in json.loads(saved["payload"])["items"]] if saved["signature"] == good else "not signed"

    def refresh(self, key=KEY):
        return subprocess.run(["python3", str(ROOT / "scripts/review_check.py"), "refresh"], cwd=self.owner, check=True,
                              env={**self.env, "REVIEW_KEY": key}, capture_output=True, text=True).stdout

    def test_a_rejected_change_leaves_the_list_at_once(self):
        """2026-12-29: the owner rejected 13 changes and all stayed on the dashboard, because the robot was busy."""
        for name in ("one", "two"):
            self.held(name)
        self.robot(REVIEW_KEY=self.KEY)
        self.assertEqual(self.listed(), ["chat/one", "chat/two"])
        self.assertIn("up to date", self.refresh())
        self.hub("update-ref", "-d", "refs/heads/chat/one")
        before = self.hub("rev-parse", "review-queue")
        self.assertIn("left alone", self.refresh(key="z" * 40))             # a list signed by someone else is never signed again
        self.assertIn("left alone", self.refresh(key=""))
        self.assertEqual(self.hub("rev-parse", "review-queue"), before)
        self.assertIn("Took 1 off", self.refresh())
        self.assertEqual(self.listed(), ["chat/two"])

    def test_a_change_rejected_while_the_robot_works_does_not_come_back(self):
        for name in ("one", "two"):
            self.held(name)
        self.robot(REVIEW_KEY=self.KEY)
        self.branch("three", (A, B, X))
        self.push("three")
        test = self.owner / "tests/test_ok.py"                              # the reject happens during the robot's tests
        test.write_text(test.read_text() + f"        import subprocess\n        subprocess.run(['git', '--git-dir', {str(self.dir / 'hub')!r}, "
                                           "'update-ref', '-d', 'refs/heads/chat/one'])\n")
        self.run_in(self.owner, "git", "commit", "-qam", "Build 1: slow test")
        self.run_in(self.owner, "git", "push", "-q", "origin", "HEAD:main")
        said = self.robot(REVIEW_KEY=self.KEY)
        self.assertEqual(self.waiting(), ["two"], said)
        self.assertEqual(self.listed(), ["chat/two"], said)

    def during_the_tests(self, lines):
        """Python lines that main's one test runs, so they happen while the robot is testing. list_now() is what the dashboard shows."""
        test = self.owner / "tests/test_ok.py"
        test.write_text(test.read_text() + "        import json, subprocess, time\n"
                        f"        hub = lambda *a: subprocess.run(['git', '--git-dir', {str(self.dir / 'hub')!r}, *a], capture_output=True, text=True).stdout\n"
                        "        list_now = lambda: [i['branch'] for i in json.loads(json.loads(hub('show', 'review-queue:queue.json'))['payload'])['items']]\n"
                        + "".join(f"        {line}\n" for line in lines))
        self.run_in(self.owner, "git", "commit", "-qam", "Build 1: slow test")
        self.run_in(self.owner, "git", "push", "-q", "origin", "HEAD:main")

    def test_the_list_is_there_before_the_tests_are_done(self):
        """2026-12-30: a change waited half an hour to be seen, because the list was made after the tests of all the others."""
        self.held("one")
        self.branch("two", (A, B, X))
        self.push("two")
        self.during_the_tests(["self.assertEqual(list_now(), ['chat/one'])"])
        said = self.robot(REVIEW_KEY=self.KEY)
        self.assertEqual((self.waiting(), self.listed()), (["one"], ["chat/one"]), said)

    def test_a_change_saved_during_the_tests_is_listed_at_once(self):
        self.held("late")
        self.hub("update-ref", "refs/later", "refs/heads/chat/late")
        self.hub("update-ref", "-d", "refs/heads/chat/late")
        self.branch("two", (A, B, X))
        self.push("two")
        self.during_the_tests(["hub('update-ref', 'refs/heads/chat/late', 'refs/later')", "end = time.time() + 20",
                               "while time.time() < end and not (hub('rev-parse', '-q', '--verify', 'review-queue') and list_now()): time.sleep(.2)",
                               "self.assertEqual(list_now(), ['chat/late'])"])
        said = self.robot(REVIEW_KEY=self.KEY, LOOK_EVERY="1")
        self.assertEqual((self.waiting(), self.listed()), (["late"], ["chat/late"]), said)

    def test_a_newer_save_during_the_tests_is_not_lost(self):
        """Looking fetches while a test runs. The branch that is removed afterwards must still be the exact commit that was tested."""
        chat = self.branch("one", (A, B, X))
        self.push("one")
        (chat / "notes.md").write_text("more\n")
        self.run_in(chat, "git", "commit", "-qam", "wip: more")
        self.run_in(chat, "git", "push", "-q", "origin", "HEAD:refs/heads/later")
        self.during_the_tests(["hub('update-ref', 'refs/heads/chat/one', 'refs/heads/later')", "time.sleep(4)"])
        said = self.robot(REVIEW_KEY=self.KEY, LOOK_EVERY="1")
        self.assertIn("chat/one changed or cleanup failed", said)
        self.assertEqual(self.waiting(), ["one"], said)
        self.robot(REVIEW_KEY=self.KEY)
        self.assertEqual((self.waiting(), self.hub("show", "main:notes.md")), ([], "more"))

    def test_a_failed_test_stays_on_the_list_until_it_is_tested_again(self):
        chat = self.branch("one", (A, B, X))
        (chat / "sources.json").unlink()
        self.run_in(chat, "git", "commit", "-qam", "wip: one")
        self.push("one")
        self.assertIn("TESTS FAILED", self.robot(REVIEW_KEY=self.KEY))
        self.assertEqual(self.listed(), ["chat/one"])
        self.held("two")
        self.robot(REVIEW_KEY=self.KEY, TIME_LIMIT="-1")
        self.assertEqual(self.listed(), ["chat/one", "chat/two"])
        self.robot(REVIEW_KEY="y" * 40, TIME_LIMIT="-1")                        # a list signed by someone else is not believed
        shown = json.loads(json.loads(self.hub("show", "review-queue:queue.json"))["payload"])["items"]
        self.assertEqual([i["branch"] for i in shown], ["chat/two"])

    def test_an_accept_outlives_a_run_without_time(self):
        """2026-12-26: the owner's Accept was lost because the run was out of time."""
        self.approve("one", self.held("one"))
        self.robot(REVIEW_KEY=self.KEY, TIME_LIMIT="-1")
        self.assertEqual((self.waiting(), len(self.approvals())), (["one"], 1))
        said = self.robot(REVIEW_KEY=self.KEY)
        self.assertEqual((self.waiting(), self.approvals()), ([], []), said)
        self.assertEqual(self.hub("log", "-1", "--format=%s", "main"), "Build 2: one")

    def test_what_the_owner_accepted_goes_first(self):
        self.branch("one", (A, B, X))
        self.push("one")
        self.approve("two", self.held("two"))
        said = self.robot(REVIEW_KEY=self.KEY)
        self.assertEqual(self.hub("log", "--format=%s", "main").splitlines(), ["Build 3: one", "Build 2: two", "Build 1: start"], said)

    def test_only_the_dashboards_accept_of_that_exact_commit_counts(self):
        old = self.held("one")
        self.approve("one", old, key="z" * 40)                              # made up by someone without the key
        said = self.robot(REVIEW_KEY=self.KEY)
        self.assertEqual(self.waiting(), ["one"], said)
        self.approve("one", old)
        (self.dir / "one" / "CLAUDE.md").write_text("something else")        # changed after the owner looked
        self.run_in(self.dir / "one", "git", "commit", "-qam", "wip: more")
        self.push("one")
        said = self.robot(REVIEW_KEY=self.KEY)
        self.assertEqual((self.waiting(), self.approvals()), (["one"], []), said)      # and the old accept is thrown away

    def test_an_accept_is_used_up_by_a_failed_test(self):
        chat = self.clone("one")
        (chat / "CLAUDE.md").write_text("x")
        (chat / "sources.json").unlink()
        self.run_in(chat, "git", "add", "-A")
        self.run_in(chat, "git", "commit", "-qm", "wip: one")
        self.push("one")
        self.approve("one", self.run_in(chat, "git", "rev-parse", "HEAD").strip())
        said = self.robot(REVIEW_KEY=self.KEY)
        self.assertIn("TESTS FAILED", said)
        self.assertEqual((self.waiting(), self.approvals()), (["one"], []), said)

    def test_safe_push_takes_in_what_another_chat_saved(self):
        mine = self.branch("mine", (A, B, X))
        self.branch("other", (A, B, Y))
        self.push("other")
        self.robot()
        self.tool("sleep", f'rm "$0"; cd "{self.dir}" && rm -rf robot && git clone -q hub robot && cd robot && bash scripts/auto-merge.sh')
        said = self.run_in(mine, "bash", "scripts/safe-push.sh", "Add X")
        self.assertIn("MERGED into main (latest is Build 3)", said)
        self.assertEqual(self.hub("show", "main:sources.json") + "\n", text(A, B, Y, X))
        self.assertEqual(self.waiting(), [])


if __name__ == "__main__":
    unittest.main()
