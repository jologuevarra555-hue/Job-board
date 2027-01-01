"""The workflow that carries out the owner's Approve and Reject of new employers. In a file of its own, because the workflow comes to main by the owner's hand."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class Workflow(unittest.TestCase):
    def test_it_is_signed_and_keeps_its_keys(self):
        text = re.sub(r"(?m)(^|\s)#.*$", "", (ROOT / ".github" / "workflows" / "employer-decision.yml").read_text(encoding="utf-8"))
        script = "\n".join(line for line in text.splitlines() if "run:" in line or line.startswith("          "))
        self.assertNotIn("inputs.", "\n".join(line for line in script.splitlines() if not re.match(r"\s+[A-Z_]+: \$\{\{", line)))
        self.assertIn("ref: main", text)
        self.assertRegex(text, r"(?m)^    environment: robot\s*$")
        self.assertLess(text.index("decide_employers.py check"), text.index("decide_employers.py save"))
        self.assertLess(text.index("decide_employers.py save"), text.index("gh workflow run new-employers.yml"))
        self.assertEqual(text.count("secrets.REVIEW_KEY"), 1)                      # only the step that checks the signature sees it
        self.assertNotIn("--force", text)
        self.assertIn("group: employer-decision-${{ inputs.signature }}", text)    # GitHub keeps one waiting run per group: one group would lose messages
        self.assertEqual(re.search(r"(?s)\npermissions:\n(.*?)\n\n", text)[1].split(), ["contents:", "write", "actions:", "write"])


if __name__ == "__main__":
    unittest.main()
