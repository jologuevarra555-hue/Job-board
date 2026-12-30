"""A chat's branch can carry its own copy of a workflow, so nothing that starts from such a branch may hold a key or save to main."""
import re
import unittest
from pathlib import Path

FLOWS = Path(__file__).resolve().parent.parent / ".github" / "workflows"


def flow(name):
    return (FLOWS / name).read_text(encoding="utf-8")


def code(text):
    return "\n".join(re.sub(r"(^|\s)#.*", "", line) for line in text.splitlines())


class Keys(unittest.TestCase):
    def test_the_bell_has_no_rights(self):
        bell = code(flow("chat-saved.yml"))
        self.assertIn("permissions: {}", bell)
        for word in ("secrets", "uses:", "${{", "write", "environment"):
            self.assertNotIn(word, bell)

    def test_the_robot_is_only_started_from_main(self):
        start = code(flow("auto-merge.yml")).split("permissions:")[0]
        self.assertNotIn("push:", start)
        self.assertIn('workflows: ["Chat saved"]', start)
        self.assertIn("name: Chat saved\n", flow("chat-saved.yml"))
        self.assertIn("ref: main", flow("auto-merge.yml"))

    def test_no_other_workflow_starts_on_a_chat_branch(self):
        for path in FLOWS.glob("*.y*ml"):
            start = code(path.read_text(encoding="utf-8")).split("\npermissions:")[0]
            if path.name != "chat-saved.yml" and re.search(r"(?m)^  push:|^on:.*push", start):
                self.assertRegex(start, r"  push:\s+branches: \[main\]", path.name)

    def test_every_job_with_a_secret_uses_the_robot_environment(self):
        for path in FLOWS.glob("*.y*ml"):
            text = code(path.read_text(encoding="utf-8"))
            head, jobs = text.split("\njobs:", 1)
            self.assertNotIn("secrets.", head, path.name)
            for job in re.split(r"(?m)^(?=  [\w-]+:$)", jobs):
                if "secrets." in job:
                    self.assertRegex(job, r"(?m)^    environment: robot\s*$", path.name)

    def test_collecting_tests_the_code_without_a_key(self):
        jobs = code(flow("collect-jobs.yml")).split("\njobs:", 1)[1]
        tests, collect = jobs.split("\n  collect:", 1)
        for word in ("secrets", "write", "environment"):
            self.assertNotIn(word, tests)
        self.assertIn("persist-credentials: false", tests)
        self.assertIn("needs: tests", collect)

    def test_a_delivery_is_checked_and_its_code_tested_without_a_key(self):
        jobs = code(flow("take-in.yml")).split("\njobs:", 1)[1]
        before, take = jobs.split("\n  take:", 1)
        for word in ("secrets", "write", "environment"):
            self.assertNotIn(word, before)
        self.assertIn("needs: tests", take)
        self.assertLess(take.index("scripts/take_in.py"), take.index("scripts/save_data.py"))

    def test_quick_decisions_do_not_cancel_each_other(self):
        text = code(flow("review-decision.yml"))
        self.assertIn("group: review-decision-${{ inputs.branch }}", text)
        self.assertLess(text.index("review_check.py verify"), text.index("refs/approvals/"))
        self.assertLess(text.index("review_check.py verify"), text.index("review_check.py refresh"))
        self.assertLess(text.index("review_check.py refresh"), text.index("gh workflow run auto-merge.yml"))
        self.assertLess(text.index("refs/approvals/"), text.index("gh workflow run auto-merge.yml"))


if __name__ == "__main__":
    unittest.main()
