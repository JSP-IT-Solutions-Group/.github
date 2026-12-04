"""Static policy checks for the dependency-review workflows, examples and template.

These complement actionlint (run in CI) with organisation-specific rules and
need no third-party packages: they read the YAML files as text.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
WORKFLOWS = sorted(
    list((REPO / ".github" / "workflows").glob("dependency-review*.yml"))
    + list((REPO / "dependency-review" / "examples").glob("*.yml"))
    + list((REPO / "workflow-templates").glob("dependency-review*.yml"))
)
REUSABLE = REPO / ".github" / "workflows" / "dependency-review.yml"
USES_RE = re.compile(r"^\s*(?:-\s*)?uses:\s*([^\s#]+)\s*(#.*)?$")
SHA_RE = re.compile(r"^[0-9a-f]{40}$")
OWN_REUSABLE = "JSP-IT-Solutions-Group/.github/.github/workflows/dependency-review.yml@"


def run_blocks(text: str) -> list[str]:
    """Return the bodies of `run: |` blocks and single-line `run:` values."""
    blocks: list[str] = []
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        match = re.match(r"^(\s*)(?:-\s*)?run:\s*(.*)$", lines[i])
        if not match:
            i += 1
            continue
        indent, rest = len(match.group(1)), match.group(2)
        if rest.strip() in ("|", ">", "|-", ">-"):
            body = []
            i += 1
            while i < len(lines) and (not lines[i].strip() or len(lines[i]) - len(lines[i].lstrip()) > indent):
                body.append(lines[i])
                i += 1
            blocks.append("\n".join(body))
        else:
            blocks.append(rest)
            i += 1
    return blocks


class WorkflowPolicy(unittest.TestCase):
    def test_files_found(self) -> None:
        names = {p.name for p in WORKFLOWS}
        self.assertIn("dependency-review.yml", names)
        self.assertIn("dependency-review-selftest.yml", names)
        self.assertGreaterEqual(len(WORKFLOWS), 5)

    def test_actions_pinned_to_full_sha_with_version_comment(self) -> None:
        for path in WORKFLOWS:
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                match = USES_RE.match(line)
                if not match:
                    continue
                ref = match.group(1)
                with self.subTest(file=path.name, line=number):
                    if ref.startswith("./") or ref.startswith(OWN_REUSABLE):
                        continue
                    self.assertRegex(ref.split("@", 1)[1], SHA_RE, f"{ref} is not pinned to a SHA")
                    self.assertTrue(match.group(2) and re.search(r"v\d", match.group(2)),
                                    f"{ref} needs a '# vX.Y.Z' comment")

    def test_no_expressions_inside_run_scripts(self) -> None:
        for path in WORKFLOWS:
            for block in run_blocks(path.read_text(encoding="utf-8")):
                with self.subTest(file=path.name, block=block[:60]):
                    self.assertNotIn("${{", block)

    def test_least_privilege_and_no_untrusted_code(self) -> None:
        for path in WORKFLOWS:
            text = path.read_text(encoding="utf-8")
            with self.subTest(file=path.name):
                self.assertRegex(text, r"(?m)^permissions:\s*\n\s+contents:\s*read\s*$")
                for perm in re.findall(r"(?m)^\s+([a-z-]+):\s*write\s*$", text):
                    self.fail(f"write permission granted: {perm}")
                self.assertNotIn("secrets: inherit", text)
                self.assertNotRegex(text, r"\$\{\{\s*secrets\.")
                self.assertNotIn("pull_request_target", text)
                self.assertNotIn("workflow_run", text)

    def test_reusable_workflow_never_checks_out_the_pull_request(self) -> None:
        text = REUSABLE.read_text(encoding="utf-8")
        checkouts = re.findall(r"uses:\s*actions/checkout@[^\n]*\n((?:\s+.*\n)+?)\s+-\s", text)
        self.assertEqual(len(checkouts), 1)
        self.assertIn("repository: JSP-IT-Solutions-Group/.github", checkouts[0])
        self.assertIn("sparse-checkout: dependency-review", checkouts[0])
        self.assertNotIn("github.event.pull_request.head", text)

    def test_checkouts_do_not_persist_credentials(self) -> None:
        for path in WORKFLOWS:
            text = path.read_text(encoding="utf-8")
            checkouts = len(re.findall(r"uses:\s*actions/checkout@", text))
            with self.subTest(file=path.name):
                self.assertEqual(len(re.findall(r"persist-credentials:\s*false", text)), checkouts)

    def test_reusable_workflow_contract(self) -> None:
        text = REUSABLE.read_text(encoding="utf-8")
        self.assertRegex(text, r"(?m)^on:\s*\n\s+workflow_call:")
        self.assertNotRegex(text, r"(?m)^\s+(push|pull_request|schedule|workflow_dispatch):")
        inputs_block = text.split("    inputs:\n", 1)[1].split("    outputs:\n", 1)[0]
        inputs = re.findall(r"(?m)^      ([a-z-]+):\n        description:", inputs_block)
        expected = {"fail-on-severity", "fail-on-scopes", "allow-licenses", "deny-licenses",
                    "fail-on-unknown-license", "deny-packages", "fail-on-unavailable", "base-ref",
                    "head-ref", "enforce", "tooling-ref", "runs-on"}
        self.assertEqual(set(inputs), expected)
        docs = (REPO / "docs" / "dependency-review.md").read_text(encoding="utf-8")
        for name in expected:
            with self.subTest(input=name):
                self.assertIn(f"`{name}`", docs, f"input {name} is not documented")

    def test_every_input_reaches_the_reviewer(self) -> None:
        text = REUSABLE.read_text(encoding="utf-8")
        for name in ("fail-on-severity", "fail-on-scopes", "allow-licenses", "deny-licenses",
                     "fail-on-unknown-license", "deny-packages", "fail-on-unavailable", "base-ref",
                     "head-ref", "enforce"):
            env = "DR_" + name.upper().replace("-", "_")
            with self.subTest(input=name):
                self.assertIn(f"{env}: ${{{{ inputs.{name} }}}}", text)

    def test_default_tooling_ref_matches_major_version(self) -> None:
        version = (REPO / "dependency-review" / "VERSION").read_text(encoding="utf-8").strip()
        major = version.split(".")[0]
        self.assertRegex(REUSABLE.read_text(encoding="utf-8"), rf"default: dependency-review-v{major}\n")


if __name__ == "__main__":
    unittest.main()
