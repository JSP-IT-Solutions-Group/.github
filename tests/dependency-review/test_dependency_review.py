"""Unit tests for dependency-review/dependency_review.py using synthetic API responses.

Standard library only: python3 -I -m unittest discover -s tests/dependency-review -v
"""

from __future__ import annotations

import importlib.util
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
FIXTURES = Path(__file__).resolve().parent / "fixtures"
_SPEC = importlib.util.spec_from_file_location("dependency_review", REPO / "dependency-review" / "dependency_review.py")
assert _SPEC and _SPEC.loader
dr = importlib.util.module_from_spec(_SPEC)
sys.modules["dependency_review"] = dr
_SPEC.loader.exec_module(dr)

BASE = "a" * 40
HEAD = "b" * 40


def env(**inputs: str) -> dict[str, str]:
    values = {
        "GITHUB_REPOSITORY": "example/synthetic",
        "GITHUB_API_URL": "https://api.github.com",
        "DR_BASE_REF": BASE,
        "DR_HEAD_REF": HEAD,
        "DR_TOKEN": "token-value-for-tests",
    }
    values.update({f"DR_{k.upper()}": v for k, v in inputs.items()})
    return values


def fixture(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


class FakeApi:
    def __init__(self, code: int, body: bytes, headers: dict[str, str] | None = None) -> None:
        self.code, self.body, self.headers = code, body, headers or {}
        self.calls: list[tuple[str, str]] = []

    def __call__(self, url: str, token: str) -> tuple[int, bytes, dict[str, str]]:
        self.calls.append((url, token))
        return self.code, self.body, self.headers


def review(name: str, **inputs: str):
    e = env(**inputs)
    policy = dr.build_policy(e)
    return dr.run_review(e, policy, FakeApi(200, fixture(name))), policy


class PolicyInputs(unittest.TestCase):
    def test_defaults(self) -> None:
        policy = dr.build_policy({})
        self.assertEqual(policy.fail_on_severity, "high")
        self.assertEqual(policy.fail_on_scopes, ("runtime",))
        self.assertTrue(policy.enforce)
        self.assertFalse(policy.fail_on_unavailable)

    def test_invalid_inputs_are_configuration_errors(self) -> None:
        for inputs, message in [
            ({"fail_on_severity": "severe"}, "fail-on-severity"),
            ({"fail_on_scopes": "runtime,test"}, "fail-on-scopes"),
            ({"allow_licenses": "MIT", "deny_licenses": "GPL-3.0-only"}, "not both"),
            ({"deny_licenses": "GPL 3"}, "not an SPDX"),
            ({"deny_packages": "left-pad"}, "not a package URL"),
            ({"fail_on_unknown_license": "yes"}, "must be true or false"),
        ]:
            with self.subTest(inputs=inputs), self.assertRaisesRegex(dr.ConfigError, message):
                dr.build_policy(env(**inputs))


class Licenses(unittest.TestCase):
    def verdict(self, expr: str | None, **inputs: str) -> str:
        return dr.license_verdict(expr, dr.build_policy(env(**inputs)))

    def test_without_lists_every_known_license_is_allowed(self) -> None:
        self.assertEqual(self.verdict("GPL-3.0-only"), "allowed")
        self.assertEqual(self.verdict("MIT AND (Apache-2.0 OR BSD-3-Clause)"), "allowed")

    def test_unknown_values(self) -> None:
        for expr in (None, "", "NOASSERTION", "LicenseRef-Proprietary", "MIT AND", "(MIT", "MIT MIT"):
            with self.subTest(expr=expr):
                self.assertEqual(self.verdict(expr), "unknown")

    def test_deny_list_and_expressions(self) -> None:
        deny = {"deny_licenses": "GPL-2.0-only,GPL-3.0-only"}
        self.assertEqual(self.verdict("GPL-3.0-only", **deny), "denied")
        self.assertEqual(self.verdict("MIT OR GPL-2.0-only", **deny), "allowed")
        self.assertEqual(self.verdict("MIT AND GPL-2.0-only", **deny), "denied")
        self.assertEqual(self.verdict("gpl-3.0-only", **deny), "denied")
        self.assertEqual(self.verdict("GPL-2.0-only WITH Classpath-exception-2.0", **deny), "denied")

    def test_allow_list(self) -> None:
        allow = {"allow_licenses": "MIT,Apache-2.0"}
        self.assertEqual(self.verdict("MIT", **allow), "allowed")
        self.assertEqual(self.verdict("BSD-3-Clause", **allow), "denied")
        self.assertEqual(self.verdict("BSD-3-Clause OR Apache-2.0", **allow), "allowed")
        self.assertEqual(self.verdict("LicenseRef-X OR MIT", **allow), "allowed")
        self.assertEqual(self.verdict("LicenseRef-X AND MIT", **allow), "unknown")


class Evaluation(unittest.TestCase):
    def test_clean_change_passes(self) -> None:
        result, policy = review("clean.json")
        self.assertEqual(result.status, "available")
        self.assertEqual(result.result(policy), "pass")
        self.assertEqual(len(result.added), 2)
        self.assertEqual(len(result.removed), 1)
        self.assertEqual(result.violations, [])

    def test_default_policy_on_risky_change(self) -> None:
        result, policy = review("risky.json")
        self.assertEqual(result.result(policy), "fail")
        # High runtime advisory fails; the critical one is a development dependency
        # and the low one is under the threshold.
        self.assertEqual(
            result.violations,
            ["synthetic-http@1.0.0 (runtime) has a high severity advisory GHSA-xxxx-xxxx-xxxx"],
        )
        self.assertEqual(len(result.vulnerable), 3)
        self.assertEqual(len(result.license_issues), 1)  # the dependency without a license
        self.assertIn("synthetic-unlicensed@0.0.1", result.license_issues[0])

    def test_configurable_policy(self) -> None:
        result, policy = review(
            "risky.json",
            fail_on_severity="low",
            fail_on_scopes="runtime,development",
            deny_licenses="GPL-3.0-only,GPL-2.0-only",
            fail_on_unknown_license="true",
            deny_packages="pkg:pypi/synthetic-copyleft",
        )
        joined = "\n".join(result.violations)
        self.assertIn("synthetic-lint@3.2.1 (development) has a critical", joined)
        self.assertIn("synthetic-low@1.0.0 (runtime) has a low", joined)
        self.assertIn("synthetic-copyleft@1.1.0 declares the license GPL-3.0-only", joined)
        self.assertIn("synthetic-copyleft@1.1.0 matches the denied package", joined)
        self.assertIn("synthetic-unlicensed@0.0.1 has no recognisable SPDX license", joined)
        self.assertNotIn("synthetic-dual", joined)  # MIT OR GPL-2.0-only has an allowed choice
        self.assertEqual(result.result(policy), "fail")

    def test_severity_none_disables_advisory_failures(self) -> None:
        result, policy = review("risky.json", fail_on_severity="none")
        self.assertEqual(result.violations, [])
        self.assertEqual(result.result(policy), "pass")

    def test_removed_dependencies_never_violate(self) -> None:
        result, _ = review("risky.json", deny_packages="pkg:npm/synthetic-old-http")
        self.assertNotIn("synthetic-old-http", "\n".join(result.violations))

    def test_empty_change(self) -> None:
        result, policy = review("empty.json")
        self.assertEqual(result.result(policy), "pass")
        self.assertIn("No dependencies were added.", dr.render_summary(result, policy))


class Availability(unittest.TestCase):
    def run_with(self, code: int, body: object, **inputs: str):
        e = env(**inputs)
        policy = dr.build_policy(e)
        payload = body if isinstance(body, bytes) else json.dumps(body).encode()
        return dr.run_review(e, policy, FakeApi(code, payload)), policy

    def test_forbidden_means_unavailable_and_skip(self) -> None:
        message = (
            "Dependency review is not supported on this repository. Please ensure that "
            "Dependency graph is enabled along with GitHub Advanced Security on private repositories"
        )
        result, policy = self.run_with(403, {"message": message})
        self.assertEqual((result.status, result.result(policy)), ("unavailable", "skip"))
        self.assertIn("Dependency graph is enabled", result.reason)
        summary = dr.render_summary(result, policy)
        self.assertIn("not available", summary)
        self.assertIn("Nothing was reviewed", summary)
        self.assertNotIn("No known vulnerability", summary)

    def test_unavailable_can_be_made_a_failure(self) -> None:
        result, policy = self.run_with(403, {"message": "Forbidden"}, fail_on_unavailable="true")
        self.assertEqual(result.result(policy), "fail")

    def test_errors(self) -> None:
        for code, body, reason in [
            (404, {"message": "Not Found"}, "not found"),
            (401, {"message": "Bad credentials"}, "not accepted"),
            (429, {"message": "slow down"}, "rate limit"),
            (403, {"message": "API rate limit exceeded for installation"}, "rate limit"),
            (500, b"", "HTTP 500"),
            (200, {"not": "a list"}, "unexpected response"),
            (200, b"{broken", "unexpected response"),
        ]:
            with self.subTest(code=code, reason=reason):
                result, policy = self.run_with(code, body)
                self.assertEqual(result.status, "error")
                self.assertIn(reason, result.reason)
                self.assertEqual(result.result(policy), "error")

    def test_network_failure(self) -> None:
        def broken(_url: str, _token: str):
            raise OSError("network down")

        e = env()
        result = dr.run_review(e, dr.build_policy(e), broken)
        self.assertEqual(result.status, "error")

    def test_not_a_pull_request(self) -> None:
        e = {"GITHUB_REPOSITORY": "example/synthetic"}
        with tempfile.TemporaryDirectory() as tmp:
            event = Path(tmp) / "event.json"
            event.write_text(json.dumps({"ref": "refs/heads/main"}), encoding="utf-8")
            e["GITHUB_EVENT_PATH"] = str(event)
            api = FakeApi(200, b"[]")
            result = dr.run_review(e, dr.build_policy(e), api)
        self.assertEqual(result.status, "not-applicable")
        self.assertEqual(api.calls, [])

    def test_refs_from_pull_request_and_merge_group_events(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            for event, expected in [
                ({"pull_request": {"base": {"sha": BASE}, "head": {"sha": HEAD}}}, (BASE, HEAD)),
                ({"merge_group": {"base_sha": BASE, "head_sha": HEAD}}, (BASE, HEAD)),
            ]:
                path = Path(tmp) / "event.json"
                path.write_text(json.dumps(event), encoding="utf-8")
                self.assertEqual(dr.comparison_refs({"GITHUB_EVENT_PATH": str(path)}), expected)

    def test_request_shape_and_token_handling(self) -> None:
        e = env()
        api = FakeApi(200, b"[]")
        dr.run_review(e, dr.build_policy(e), api)
        url, token = api.calls[0]
        self.assertEqual(
            url, f"https://api.github.com/repos/example/synthetic/dependency-graph/compare/{BASE}...{HEAD}"
        )
        self.assertEqual(token, "token-value-for-tests")

    def test_unsafe_refs_are_rejected(self) -> None:
        for base in ("main..evil", "a b", "x" * 300):
            with self.subTest(base=base):
                e = env(base_ref=base)
                api = FakeApi(200, b"[]")
                self.assertEqual(dr.run_review(e, dr.build_policy(e), api).status, "error")
                self.assertEqual(api.calls, [])

    def test_snapshot_warnings_are_reported(self) -> None:
        e = env()
        api = FakeApi(200, b"[]", {"x-github-dependency-graph-snapshot-warnings": "snapshot is stale"})
        result = dr.run_review(e, dr.build_policy(e), api)
        self.assertIn("may be incomplete", result.warnings[0])


class Rendering(unittest.TestCase):
    def test_summary_lists_dependencies_advisories_and_licenses(self) -> None:
        result, policy = review("risky.json")
        summary = dr.render_summary(result, policy)
        self.assertIn("**FAIL**", summary)
        self.assertIn("| `synthetic-http` | `1.0.0` | npm | runtime | `package-lock.json` | `MIT` |", summary)
        self.assertIn("[GHSA\\-xxxx\\-xxxx\\-xxxx](https://github.com/advisories/GHSA-xxxx-xxxx-xxxx)", summary)
        self.assertIn("not declared", summary)
        self.assertIn("Removed dependencies (1)", summary)
        self.assertIn("It is not proof", summary)

    def test_clean_summary_still_warns_that_no_advisory_is_not_proof(self) -> None:
        result, policy = review("clean.json")
        summary = dr.render_summary(result, policy)
        self.assertIn("none known", summary)
        self.assertIn("It is not proof that a dependency is safe", summary)

    def test_untrusted_values_are_escaped(self) -> None:
        result, policy = review("hostile.json")
        summary = dr.render_summary(result, policy)
        for raw in ("<img", "<script>", "@team", "[link](javascript"):
            with self.subTest(raw=raw):
                # Only the backslash-escaped form may appear.
                self.assertNotRegex(summary, r"(?<!\\)" + re.escape(raw))
        self.assertNotIn("\n::error::", summary)
        self.assertNotIn(chr(0x202E), summary)
        table_rows = [line for line in summary.splitlines() if line.startswith("| evil")]
        self.assertEqual(len(table_rows), 1)
        self.assertEqual(table_rows[0].count(" | "), 6)  # no injected table cells

    def test_outputs(self) -> None:
        result, policy = review("risky.json")
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            dr.write_outputs(str(out), result, policy)
            values = dict(line.split("=", 1) for line in out.read_text(encoding="utf-8").splitlines())
        self.assertEqual(
            values,
            {"status": "available", "result": "fail", "added": "6", "vulnerable": "3",
             "license-issues": "1", "violations": "1"},
        )


class CommandLine(unittest.TestCase):
    def test_changes_file_mode_and_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            summary, output = Path(tmp) / "summary.md", Path(tmp) / "output"
            args = ["--summary-file", str(summary), "--github-output", str(output)]
            self.assertEqual(dr.main([*args, "--changes-file", str(FIXTURES / "clean.json")], env={}), 0)
            self.assertEqual(dr.main([*args, "--changes-file", str(FIXTURES / "risky.json")], env={}), 1)
            self.assertIn("Dependency review", summary.read_text(encoding="utf-8"))
            bad = {"DR_FAIL_ON_SEVERITY": "severe"}
            self.assertEqual(dr.main([*args, "--changes-file", str(FIXTURES / "clean.json")], env=bad), 1)
            self.assertIn("result=error", output.read_text(encoding="utf-8"))

    def test_token_is_never_written(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            summary, output = Path(tmp) / "summary.md", Path(tmp) / "output"
            e = env()
            api = FakeApi(403, json.dumps({"message": "Forbidden"}).encode())
            dr.main(["--summary-file", str(summary), "--github-output", str(output)], env=e, fetch=api)
            for path in (summary, output):
                self.assertNotIn("token-value-for-tests", path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
