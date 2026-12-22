"""Tests for scripts/save_data.py, using real (throwaway) git repositories on this machine, including a
pretend GitHub. They prove the saving rules: only real changes, only allowed files, no ZIPs, safe retries.
They say nothing about GitHub itself: only the first real workflow run shows that."""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "save_data.py"
spec = importlib.util.spec_from_file_location("save_data", SCRIPT)
sd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sd)

ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t",
       "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}


def run(cwd, *args):
    r = subprocess.run(["git", *args], cwd=cwd, text=True, capture_output=True, env={**os.environ, **ENV})
    assert r.returncode == 0, (args, r.stderr)
    return r.stdout


def write(repo, rel, obj):
    p = Path(repo) / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(obj if isinstance(obj, str) else json.dumps(obj, indent=2) + "\n")


RAW = "data/raw/vpd/postings.json"
NORM = "data/normalized/jobs.json"
MATCH = "data/matches.json"


def raw_doc(titles=("A",), ts="2026-10-14T01:00:00+00:00"):
    return {"retrieved_at": ts, "listing_sha256": ts,
            "postings": [{"title": t, "last_seen": ts, "document_fetched_at": ts, "document_sha256": "x" + t}
                         for t in titles]}


class SaveData(unittest.TestCase):
    def setUp(self):
        os.environ.update(ENV)
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.remote = base / "remote.git"
        run(base, "init", "--bare", "-b", "main", str(self.remote))
        self.a = base / "runner"
        run(base, "clone", str(self.remote), str(self.a))
        run(self.a, "checkout", "-b", "main")
        write(self.a, "pipeline/code.py", "print('hi')\n")
        write(self.a, RAW, raw_doc())
        write(self.a, NORM, {"generated_at": "t0", "jobs": []})
        write(self.a, MATCH, {"generated_at": "t0", "evaluated_on": "2026-10-14", "matches": []})
        run(self.a, "add", "-A")
        run(self.a, "commit", "-m", "start")
        run(self.a, "push", "-u", "origin", "main")
        os.environ["GITHUB_REF_NAME"] = "main"

    def tearDown(self):
        os.environ.pop("GITHUB_REF_NAME", None)
        self.tmp.cleanup()

    def remote_files(self):
        return set(run(self.remote, "ls-tree", "-r", "--name-only", "main").split())

    def commits(self, repo=None):
        return int(run(repo or self.a, "rev-list", "--count", "HEAD").strip())

    def test_timestamp_only_changes_make_no_commit(self):
        write(self.a, RAW, raw_doc(ts="2026-10-15T01:00:00+00:00"))
        write(self.a, NORM, {"generated_at": "t1", "jobs": []})
        write(self.a, MATCH, {"generated_at": "t1", "evaluated_on": "2026-10-15", "matches": []})
        before = self.commits()
        self.assertEqual(sd.save(self.a), 0)
        self.assertEqual(self.commits(), before)
        self.assertEqual(run(self.a, "status", "--porcelain").strip(), "")     # timestamp-only edits were put back

    def test_real_change_commits_only_that_file(self):
        write(self.a, RAW, raw_doc(titles=("A", "B"), ts="2026-10-15T01:00:00+00:00"))
        write(self.a, NORM, {"generated_at": "t1", "jobs": []})                  # timestamp only
        self.assertEqual(sd.save(self.a), 0)
        changed = run(self.a, "show", "--name-only", "--format=", "HEAD").split()
        self.assertEqual(changed, [RAW])
        self.assertIn("[skip ci]", run(self.a, "log", "-1", "--format=%s"))
        self.assertEqual(run(self.remote, "rev-parse", "main"), run(self.a, "rev-parse", "HEAD"))

    def test_zips_and_other_files_are_never_committed(self):
        write(self.a, "job-pipeline.zip", "PK fake")
        write(self.a, "notes.txt", "scratch")
        write(self.a, "pipeline/code.py", "print('edited')\n")
        write(self.a, MATCH, {"generated_at": "t1", "evaluated_on": "2026-10-15", "matches": [{"title": "New"}]})
        sd.save(self.a)
        self.assertEqual(run(self.a, "show", "--name-only", "--format=", "HEAD").split(), [MATCH])
        self.assertNotIn("job-pipeline.zip", self.remote_files())
        self.assertNotIn("notes.txt", self.remote_files())
        self.assertIn("job-pipeline.zip", run(self.a, "status", "--porcelain"))   # left untouched on disk

    def test_new_output_file_is_committed(self):
        write(self.a, "data/normalized/rejected.json", [{"job_key": "x"}])
        sd.save(self.a)
        self.assertIn("data/normalized/rejected.json", self.remote_files())

    def test_the_list_of_jobs_abroad_is_kept(self):             # else every run reads those pages again (Teck, RBC)
        write(self.a, "data/raw/teck/elsewhere.json", {"https://jobs.teck.com/job/1/": {"countries": ["Chile"]}})
        sd.save(self.a)
        self.assertIn("data/raw/teck/elsewhere.json", self.remote_files())

    def test_a_long_list_read_once_a_day_is_kept(self):        # McDonald's: nearly 500 pages (paradox_jobs)
        write(self.a, "data/raw/mcdonalds/list.json", {"read_at": "2026-12-22T05:00:00+00:00", "next_page": 212, "rows": []})
        sd.save(self.a)
        self.assertIn("data/raw/mcdonalds/list.json", self.remote_files())

    def test_staged_code_stays_out_of_commit(self):
        write(self.a, "notes.txt", "private")
        run(self.a, "add", "notes.txt")
        write(self.a, RAW, raw_doc(titles=("A", "B")))
        self.assertEqual(sd.save(self.a), 0)
        self.assertNotIn("notes.txt", self.remote_files())

    def test_dry_run_changes_nothing(self):
        write(self.a, RAW, raw_doc(titles=("A", "B")))
        before = self.commits()
        self.assertEqual(sd.save(self.a, dry_run=True), 0)
        self.assertEqual(self.commits(), before)
        self.assertIn(RAW, run(self.a, "status", "--porcelain"))
        self.assertEqual(run(self.a, "diff", "--cached", "--name-only").strip(), "")

    def test_push_rejected_because_someone_pushed_first(self):
        b = Path(self.tmp.name) / "other"
        run(self.tmp.name, "clone", str(self.remote), str(b))
        write(b, "pipeline/code.py", "print('their change')\n")
        write(b, "README.md", "hello\n")
        run(b, "add", "-A")
        run(b, "commit", "-m", "their work")
        run(b, "push", "origin", "main")
        write(self.a, RAW, raw_doc(titles=("A", "B")))
        self.assertEqual(sd.save(self.a, sleep=lambda s: None), 0)
        files = self.remote_files()
        self.assertIn("README.md", files)                                         # their work kept
        self.assertEqual(run(self.remote, "show", "main:pipeline/code.py"), "print('their change')\n")
        self.assertEqual([p["title"] for p in json.loads(run(self.remote, "show", f"main:{RAW}"))["postings"]], ["A", "B"])
        self.assertEqual(run(self.remote, "rev-parse", "main"), run(self.a, "rev-parse", "HEAD"))

    def test_clash_on_the_same_data_file_keeps_theirs_and_fails(self):
        b = Path(self.tmp.name) / "other"
        run(self.tmp.name, "clone", str(self.remote), str(b))
        write(b, RAW, raw_doc(titles=("A", "THEIRS")))
        write(b, "README.md", "hello\n")
        run(b, "add", "-A")
        run(b, "commit", "-m", "their data edit")
        run(b, "push", "origin", "main")
        write(self.a, RAW, raw_doc(titles=("A", "B")))
        write(self.a, MATCH, {"generated_at": "t1", "evaluated_on": "2026-10-15", "matches": [{"title": "Mine"}]})
        self.assertEqual(sd.save(self.a, sleep=lambda s: None), 1)               # reported, not hidden
        self.assertEqual([p["title"] for p in json.loads(run(self.remote, "show", f"main:{RAW}"))["postings"]],
                         ["A", "THEIRS"])                                         # their newer copy kept
        self.assertEqual(json.loads(run(self.remote, "show", f"main:{MATCH}"))["matches"], [])
        self.assertIn("README.md", self.remote_files())

    def test_retry_never_reverts_newer_data_files_this_run_did_not_change(self):
        # 2026-12-16 (catch-up job 153088729218): a retry copied every data file from the run's old checkout over
        # the newer remote and put data/normalized/jobs.json back to an older version.
        b = Path(self.tmp.name) / "other"
        run(self.tmp.name, "clone", str(self.remote), str(b))
        write(b, NORM, {"generated_at": "t9", "jobs": [{"title": "Newer"}]})
        write(b, MATCH, {"generated_at": "t9", "evaluated_on": "2026-10-20", "matches": [{"title": "Newer"}]})
        run(b, "add", "-A")
        run(b, "commit", "-m", "newer collection")
        run(b, "push", "origin", "main")
        write(self.a, "data/raw/cenovus/postings.json", raw_doc(titles=("C",)))   # all this run changed
        self.assertEqual(sd.save(self.a, sleep=lambda s: None), 0)
        self.assertEqual(json.loads(run(self.remote, "show", f"main:{NORM}"))["jobs"], [{"title": "Newer"}])
        self.assertEqual(json.loads(run(self.remote, "show", f"main:{MATCH}"))["matches"], [{"title": "Newer"}])
        self.assertIn("data/raw/cenovus/postings.json", self.remote_files())
        self.assertEqual(run(self.a, "show", "--name-only", "--format=", "HEAD").split(),
                         ["data/raw/cenovus/postings.json"])

    def test_unreachable_remote_is_reported_not_hidden(self):
        write(self.a, RAW, raw_doc(titles=("A", "B")))
        run(self.a, "remote", "set-url", "origin", str(Path(self.tmp.name) / "does-not-exist.git"))
        with self.assertRaises(subprocess.CalledProcessError):                    # fetch fails: surfaced, not hidden
            sd.save(self.a, sleep=lambda s: None)

    def test_remote_already_has_identical_data(self):
        b = Path(self.tmp.name) / "other"
        run(self.tmp.name, "clone", str(self.remote), str(b))
        write(b, RAW, raw_doc(titles=("A", "B")))
        run(b, "add", "-A")
        run(b, "commit", "-m", "same data")
        run(b, "push", "origin", "main")
        write(self.a, RAW, raw_doc(titles=("A", "B"), ts="2026-10-16T00:00:00+00:00"))
        before = run(self.remote, "rev-parse", "main")
        self.assertEqual(sd.save(self.a, sleep=lambda s: None), 0)
        self.assertEqual(run(self.remote, "rev-parse", "main"), before)           # no extra commit

    # --- the employer list or its data changes on GitHub while a run is reading (2026-12-21: a 30 minute run was lost)

    def their_push(self, *files):
        b = Path(self.tmp.name) / "other"
        run(self.tmp.name, "clone", str(self.remote), str(b))
        for rel, obj in files:
            write(b, rel, obj)
        run(b, "add", "-A")
        run(b, "commit", "-m", "theirs")
        run(b, "push", "origin", "main")

    def on_main(self, rel):
        return json.loads(run(self.remote, "show", f"main:{rel}"))

    @staticmethod
    def rebuild(repo):
        """Stands in for normalize and filter: the job list is every title in the employers' files, by employer."""
        raw = sorted(Path(repo).glob("data/raw/*/postings.json"))
        jobs = {p.parent.name: [x["title"] for x in json.loads(p.read_text())["postings"]] for p in raw}
        write(repo, NORM, {"generated_at": "t2", "jobs": jobs})
        write(repo, MATCH, {"generated_at": "t2", "evaluated_on": "2026-10-15", "matches": sorted(jobs)})

    def test_an_employer_added_during_the_run_does_not_lose_the_run(self):
        self.their_push(("sources.json", {"sources": [{"id": "new"}]}))
        write(self.a, RAW, raw_doc(titles=("A", "B")))
        self.rebuild(self.a)
        self.assertEqual(sd.save(self.a, sleep=lambda s: None, rebuild=self.rebuild), 0)
        self.assertEqual(self.on_main(NORM)["jobs"], {"vpd": ["A", "B"]})
        self.assertEqual(self.on_main("sources.json"), {"sources": [{"id": "new"}]})

    def test_another_runs_new_employer_ends_up_in_the_same_job_list(self):
        other = "data/raw/leduc/postings.json"
        self.their_push((other, raw_doc(titles=("L",))), (NORM, {"generated_at": "t9", "jobs": {"vpd": ["A"], "leduc": ["L"]}}))
        write(self.a, RAW, raw_doc(titles=("A", "B")))
        self.rebuild(self.a)
        self.assertEqual(sd.save(self.a, sleep=lambda s: None, rebuild=self.rebuild), 0)
        self.assertEqual(self.on_main(NORM)["jobs"], {"vpd": ["A", "B"], "leduc": ["L"]})

    def test_two_runs_reading_the_same_new_employer_keep_the_first_copy(self):
        new = "data/raw/leduc/postings.json"
        self.their_push((new, raw_doc(titles=("FIRST",))))
        write(self.a, new, raw_doc(titles=("SECOND",)))
        write(self.a, RAW, raw_doc(titles=("A", "B")))
        self.rebuild(self.a)
        self.assertEqual(sd.save(self.a, sleep=lambda s: None, rebuild=self.rebuild), 0)
        self.assertEqual(self.on_main(NORM)["jobs"], {"vpd": ["A", "B"], "leduc": ["FIRST"]})

    def test_a_failed_rebuild_saves_nothing(self):
        self.their_push(("sources.json", {"sources": []}))
        write(self.a, RAW, raw_doc(titles=("A", "B")))
        self.rebuild(self.a)
        before = run(self.remote, "rev-parse", "main")

        def broken(repo):
            raise RuntimeError("normalize failed")
        self.assertEqual(sd.save(self.a, sleep=lambda s: None, rebuild=broken), 1)
        self.assertEqual(run(self.remote, "rev-parse", "main"), before)

    # --- working out the job list takes over a minute and builds are published every two: only when it is needed
    #     (2026-12-22: the run of 18:48 UTC was lost in this race, the next one was saved on its last try)

    def counted(self, during=None):
        """rebuild(), counted; `during(n)` is what others do on GitHub while the n-th one is running."""
        calls = []

        def rebuild(repo):
            calls.append(1)
            self.rebuild(repo)
            if during:
                during(len(calls))
        return rebuild, calls

    def employers_on_main(self, *sources):
        write(self.a, "sources.json", {"sources": list(sources)})
        run(self.a, "add", "-A")
        run(self.a, "commit", "-m", "employers")
        run(self.a, "push", "origin", "main")

    def later_push(self, n, rel, obj):
        b = Path(self.tmp.name) / f"later{n}"
        run(self.tmp.name, "clone", str(self.remote), str(b))
        write(b, rel, obj)
        run(b, "add", "-A")
        run(b, "commit", "-m", f"build {n}")
        run(b, "push", "origin", "main")

    def test_an_employer_without_jobs_does_not_cost_a_new_job_list(self):
        self.employers_on_main({"id": "vpd"})
        self.their_push(("sources.json", {"sources": [{"id": "new"}, {"id": "vpd"}]}), ("pipeline/code.py", "print('new')\n"))
        write(self.a, RAW, raw_doc(titles=("A", "B")))
        self.rebuild(self.a)
        rebuild, calls = self.counted()
        self.assertEqual(sd.save(self.a, sleep=lambda s: None, rebuild=rebuild), 0)
        self.assertEqual((len(calls), self.on_main(NORM)["jobs"]), (0, {"vpd": ["A", "B"]}))
        self.assertEqual([s["id"] for s in self.on_main("sources.json")["sources"]], ["new", "vpd"])
        self.assertIn("new", run(self.remote, "show", "main:pipeline/code.py"))

    def test_a_change_to_an_employer_with_jobs_does(self):
        leduc = "data/raw/leduc/postings.json"
        for n, new in enumerate(([{"id": "vpd", "enabled": False}, {"id": "leduc"}], [{"id": "leduc"}, {"id": "vpd"}], [{"id": "vpd"}])):
            with self.subTest(new=new):
                self.tearDown()
                self.setUp()
                self.employers_on_main({"id": "vpd"}, {"id": "leduc"})
                self.later_push(n, "sources.json", {"sources": new})
                write(self.a, leduc, raw_doc(titles=("L",)))             # read for the first time by this run
                self.rebuild(self.a)
                rebuild, calls = self.counted()
                self.assertEqual(sd.save(self.a, sleep=lambda s: None, rebuild=rebuild), 0)
                self.assertEqual((len(calls), self.on_main(NORM)["jobs"]), (1, {"vpd": ["A"], "leduc": ["L"]}))

    def test_a_build_published_while_the_job_list_is_worked_out(self):
        self.employers_on_main({"id": "vpd"})
        other = "data/raw/leduc/postings.json"
        self.their_push((other, raw_doc(titles=("L",))), (NORM, {"generated_at": "t9", "jobs": {"vpd": ["A"], "leduc": ["L"]}}))
        write(self.a, RAW, raw_doc(titles=("A", "B")))
        self.rebuild(self.a)
        rebuild, calls = self.counted(lambda n: self.later_push(n, "sources.json", {"sources": [{"id": "vpd"}, {"id": f"new{n}"}]}))
        self.assertEqual(sd.save(self.a, sleep=lambda s: None, rebuild=rebuild), 0)
        self.assertEqual((len(calls), self.on_main(NORM)["jobs"]), (1, {"vpd": ["A", "B"], "leduc": ["L"]}))
        self.assertEqual(self.on_main("sources.json")["sources"][-1], {"id": "new1"})
        self.assertEqual(self.on_main(RAW)["postings"][1]["title"], "B")
        self.assertEqual(self.on_main(MATCH)["matches"], ["leduc", "vpd"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
