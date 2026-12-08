"""Tests for profile-consistency/sync_projects.py (fake GitHub API, no network).

    python -m unittest discover -s tests/profile-consistency -v
"""

from __future__ import annotations

import dataclasses
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
TOOLS = REPO / "profile-consistency"


def _load(name: str):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, TOOLS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


sp = _load("sync_projects")
OWNER = "example"


def repo(name: str, **overrides) -> dict:
    data = {"name": name, "private": False, "visibility": "public", "fork": False, "archived": False,
            "is_template": False, "owner": {"login": OWNER}, "license": {"spdx_id": "MIT"},
            "language": "Go", "description": f"Description of {name}",
            "html_url": f"https://github.com/{OWNER}/{name}"}
    data.update(overrides)
    return data


REPOS = [
    repo("sbom-release-diff", language="Rust", license={"spdx_id": "Apache-2.0"}),
    repo("ai-repo-rules-generator", language="Python", description="Uses | pipes and [brackets]"),
    repo("secret-internal-tool", private=True, visibility="private"),
    repo("sneaky", private=False, visibility="private"),
    repo("forked-thing", fork=True),
    repo("old-thing", archived=True),
    repo("template-thing", is_template=True),
    repo("no-licence", license=None),
    repo("unknown-licence", license={"spdx_id": "NOASSERTION"}),
    repo("no-release"),
    repo("draft-only"),
    repo(OWNER),          # profile repository
    repo(".github"),
    repo("excluded-one"),
]
RELEASES = {"sbom-release-diff": {"tag_name": "v0.1.0"}, "ai-repo-rules-generator": {"tag_name": "v0.3.0"},
            "secret-internal-tool": {"tag_name": "v1"}, "sneaky": {"tag_name": "v1"},
            "forked-thing": {"tag_name": "v1"}, "old-thing": {"tag_name": "v1"},
            "template-thing": {"tag_name": "v1"}, "no-licence": {"tag_name": "v1"},
            "unknown-licence": {"tag_name": "v1"}, "draft-only": {"tag_name": "v1", "draft": True},
            OWNER: {"tag_name": "v1"}, ".github": {"tag_name": "v1"}, "excluded-one": {"tag_name": "v1"}}


def fake_api(repos=None, releases=None, account_type="User", fail_on: str | None = None):
    repos = REPOS if repos is None else repos
    releases = RELEASES if releases is None else releases
    calls: list[str] = []

    def api(path: str):
        calls.append(path)
        if fail_on and fail_on in path:
            raise sp.Unavailable(f"HTTP 503 for {path}")
        if path == f"/users/{OWNER}":
            return {"login": OWNER, "type": account_type}
        if "/repos?" in path:
            page = int(path.rsplit("page=", 1)[1])
            return repos[(page - 1) * 100: page * 100]
        if path.endswith("/releases/latest"):
            return releases.get(path.split("/")[3])
        return None

    api.calls = calls
    return api


PROFILE_LIST = f"""# Profile

### Projects

Intro.

{sp.MARK_START}
- old hand-written entry
{sp.MARK_END}

### Next section
"""


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.profile = self.tmp / "README.md"
        self.profile.write_text(PROFILE_LIST, encoding="utf-8")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def run_sync(self, *extra: str, api=None, fmt: str = "list") -> tuple[int, dict, str]:
        out = self.tmp / "out.txt"
        out.unlink(missing_ok=True)
        code = sp.main(["--profile", str(self.profile), "--owner", OWNER, "--format", fmt,
                        "--github-output", str(out), "--exclude", "excluded-one", *extra],
                       api=api or fake_api())
        outputs = dict(line.split("=", 1) for line in out.read_text(encoding="utf-8").splitlines())
        return code, outputs, self.profile.read_text(encoding="utf-8")


class Selection(unittest.TestCase):
    def test_only_published_public_projects(self) -> None:
        projects = sp.collect_projects(OWNER, fake_api(), {"excluded-one"})
        self.assertEqual([p.repo for p in projects], ["ai-repo-rules-generator", "sbom-release-diff"])

    def test_private_repositories_never_listed(self) -> None:
        projects = sp.collect_projects(OWNER, fake_api(), set())
        names = {p.repo for p in projects}
        self.assertNotIn("secret-internal-tool", names)
        self.assertNotIn("sneaky", names)  # visibility wins even if "private" is false

    def test_private_repositories_are_never_queried_for_releases(self) -> None:
        api = fake_api()
        sp.collect_projects(OWNER, api, set())
        self.assertFalse([c for c in api.calls if "secret-internal-tool" in c or "sneaky" in c])

    def test_organisation_endpoint_and_pagination(self) -> None:
        many = [repo(f"tool-{i:03d}") for i in range(150)]
        api = fake_api(repos=many, releases={r["name"]: {"tag_name": "v1"} for r in many},
                       account_type="Organization")
        projects = sp.collect_projects(OWNER, api, set())
        self.assertEqual(len(projects), 150)
        self.assertTrue(any(c.startswith(f"/orgs/{OWNER}/repos?type=public") and c.endswith("page=2")
                            for c in api.calls))

    def test_display_names(self) -> None:
        cases = {"sbom-release-diff": "SBOM Release Diff", "wp-security-doctor": "WP Security Doctor",
                 "github-contribution-doctor": "GitHub Contribution Doctor",
                 "ai-repo-rules-generator": "AI Repo Rules Generator",
                 "mcp-capability-registry": "MCP Capability Registry", "Handlet": "Handlet",
                 "configuration-baseline": "Configuration Baseline"}
        for repo_name, expected in cases.items():
            with self.subTest(repo=repo_name):
                self.assertEqual(sp.display_name(repo_name), expected)


class Rendering(unittest.TestCase):
    def setUp(self) -> None:
        self.projects = sp.collect_projects(OWNER, fake_api(), {"excluded-one"})

    def test_list_format(self) -> None:
        text = sp.render(self.projects, OWNER, "list")
        self.assertIn("- **[SBOM Release Diff](https://github.com/example/sbom-release-diff)** — "
                      "Description of sbom-release-diff.<br>", text)
        self.assertIn("  Rust · Apache-2.0 · [![Latest release](https://img.shields.io/github/v/release/example/"
                      "sbom-release-diff?label=release)](https://github.com/example/sbom-release-diff/releases/latest)",
                      text)
        self.assertLess(text.index("AI Repo Rules Generator"), text.index("SBOM Release Diff"))

    def test_table_format_escapes_cells(self) -> None:
        text = sp.render(self.projects, OWNER, "table")
        self.assertIn("| Project | Description | Details |\n", text)
        self.assertNotIn("Stars", text)
        self.assertIn("| [AI&nbsp;Repo&nbsp;Rules&nbsp;Generator](https://github.com/example/ai-repo-rules-generator) | "
                      "Uses \\| pipes and \\[brackets\\] | Python<br>"
                      "![Release](https://img.shields.io/github/v/release/example/ai-repo-rules-generator) |", text)
        rows = [line for line in text.splitlines() if line.startswith("| [")]
        self.assertTrue(all(line.count(" | ") == 2 for line in rows))

    def test_table_format_without_language(self) -> None:
        project = next(p for p in self.projects if p.repo == "sbom-release-diff")
        text = sp.render([dataclasses.replace(project, language="")], OWNER, "table")
        self.assertIn("| [SBOM&nbsp;Release&nbsp;Diff](https://github.com/example/sbom-release-diff) | "
                      "Description of sbom-release-diff | "
                      "![Release](https://img.shields.io/github/v/release/example/sbom-release-diff) |", text)


class Updating(Base):
    def test_replaces_block_and_reports(self) -> None:
        body = self.tmp / "body.md"
        code, outputs, text = self.run_sync("--write", "--pr-body", str(body))
        self.assertEqual(code, 0)
        self.assertEqual((outputs["changed"], outputs["projects"]), ("true", "2"))
        self.assertNotIn("old hand-written entry", text)
        self.assertIn("### Next section", text)
        self.assertIn("Intro.", text)
        pr = body.read_text(encoding="utf-8")
        self.assertIn("added: ai-repo-rules-generator, sbom-release-diff", pr)
        self.assertIn("Private repositories are never listed", pr)

    def test_second_run_changes_nothing(self) -> None:
        self.run_sync("--write")
        first = self.profile.read_text(encoding="utf-8")
        code, outputs, text = self.run_sync("--write")
        self.assertEqual((code, outputs["changed"], text), (0, "false", first))

    def test_removed_project_is_reported(self) -> None:
        self.run_sync("--write")
        body = self.tmp / "body.md"
        releases = dict(RELEASES)
        releases.pop("sbom-release-diff")
        code, outputs, text = self.run_sync("--write", "--pr-body", str(body), api=fake_api(releases=releases))
        self.assertEqual(outputs["projects"], "1")
        self.assertIn("removed: sbom-release-diff", body.read_text(encoding="utf-8"))

    def test_dry_run_does_not_write(self) -> None:
        code, outputs, text = self.run_sync()
        self.assertEqual((code, outputs["changed"], text), (0, "true", PROFILE_LIST))

    def test_missing_or_broken_markers(self) -> None:
        for content in ("# Profile without markers\n", f"{sp.MARK_END}\n{sp.MARK_START}\n",
                        f"{sp.MARK_START}\n{sp.MARK_START}\n{sp.MARK_END}\n"):
            with self.subTest(content=content[:30]):
                self.profile.write_text(content, encoding="utf-8")
                code, outputs, text = self.run_sync("--write")
                self.assertEqual((code, outputs["error"]), (2, "true"))
                self.assertEqual(text, content)

    def test_api_unavailable_writes_nothing(self) -> None:
        for fail_on in ("/repos?", "/releases/latest"):
            with self.subTest(fail_on=fail_on):
                code, outputs, text = self.run_sync("--write", api=fake_api(fail_on=fail_on))
                self.assertEqual((code, outputs["unavailable"]), (3, "true"))
                self.assertEqual(text, PROFILE_LIST)

    def test_unknown_account(self) -> None:
        code, outputs, _ = self.run_sync("--write", api=lambda path: None)
        self.assertEqual((code, outputs["error"]), (2, "true"))


GROUPS = {
    "version": 1,
    "groups": [
        {"title": "🧩 Software delivery", "summary": "Release review and CI gates.",
         "repositories": ["sbom-release-diff", "no-release", "not-published-anywhere"]},
        {"title": "Empty group", "summary": "", "repositories": ["forked-thing"]},
    ],
}


class Grouped(Base):
    def write_groups(self, data) -> str:
        path = self.tmp / "groups.json"
        path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
        return str(path)

    def test_grouped_format(self) -> None:
        summary = self.tmp / "summary.md"
        code, outputs, text = self.run_sync("--write", "--groups", self.write_groups(GROUPS),
                                            "--summary-file", str(summary), fmt="grouped")
        self.assertEqual((code, outputs["projects"]), (0, "2"))
        block = text[text.index(sp.MARK_START):text.index(sp.MARK_END)]
        # A group heading with its summary, and the same layout as the `table` format.
        self.assertIn("#### 🧩 Software delivery\n\nRelease review and CI gates.\n\n"
                      "| Project | Description | Details |\n|---------|-------------|---------|\n", block)
        self.assertIn("| [SBOM&nbsp;Release&nbsp;Diff](https://github.com/example/sbom-release-diff) | "
                      "Description of sbom-release-diff | "
                      "Rust<br>![Release](https://img.shields.io/github/v/release/example/sbom-release-diff) |", block)
        self.assertNotIn("Purpose", block)
        # Released projects without a group are not dropped.
        self.assertIn("#### Other published projects", block)
        self.assertIn("![Release](https://img.shields.io/github/v/release/example/ai-repo-rules-generator)", block)
        # Unreleased work is separate from released projects, even when a group names it.
        planned = block[block.index("#### In development"):]
        self.assertIn("- [No Release](https://github.com/example/no-release): Description of no-release", planned)
        self.assertIn("- [Draft Only](https://github.com/example/draft-only)", planned)
        self.assertNotIn("no-release/releases", block)
        # Groups with no listed members, forks, archived, private and unlicensed repositories never appear.
        for absent in ("Empty group", "forked-thing", "old-thing", "secret-internal-tool", "sneaky",
                       "no-licence", "unknown-licence", "template-thing"):
            self.assertNotIn(absent, block)
        self.assertIn("Forks and archived repositories are not listed.", block)
        report = summary.read_text(encoding="utf-8")
        self.assertIn("**2 in development** (no published release yet): draft-only, no-release", report)
        self.assertIn("not-published-anywhere, forked-thing", report)

    def test_grouped_is_stable(self) -> None:
        groups = self.write_groups(GROUPS)
        self.run_sync("--write", "--groups", groups, fmt="grouped")
        first = self.profile.read_text(encoding="utf-8")
        code, outputs, text = self.run_sync("--write", "--groups", groups, fmt="grouped")
        self.assertEqual((code, outputs["changed"], text), (0, "false", first))

    def test_list_and_table_formats_never_show_unreleased_work(self) -> None:
        for fmt in ("list", "table"):
            with self.subTest(fmt=fmt):
                _, _, text = self.run_sync(fmt=fmt)
                self.assertNotIn("no-release", text)

    def test_groups_option_rules(self) -> None:
        code, outputs, text = self.run_sync("--write", fmt="grouped")
        self.assertEqual((code, outputs["error"], text), (2, "true", PROFILE_LIST))
        code, outputs, _ = self.run_sync("--groups", self.write_groups(GROUPS), fmt="table")
        self.assertEqual((code, outputs["error"]), (2, "true"))

    def test_invalid_groups_files(self) -> None:
        cases = [
            "{not json",
            {"version": 2, "groups": GROUPS["groups"]},
            {"version": 1, "groups": []},
            {"version": 1, "groups": [{"title": "", "repositories": ["a"]}]},
            {"version": 1, "groups": [{"title": "A", "repositories": []}]},
            {"version": 1, "groups": [{"title": "A", "repositories": ["../evil"]}]},
            {"version": 1, "groups": [{"title": "A", "repositories": ["x"]}, {"title": "a", "repositories": ["y"]}]},
            {"version": 1, "groups": [{"title": "A", "repositories": ["x"]}, {"title": "B", "repositories": ["X"]}]},
            {"version": 1, "groups": [{"title": "A", "repositories": ["x"], "url": "https://evil"}]},
            {"version": 1, "groups": [{"title": "A", "summary": "s" * 1001, "repositories": ["x"]}]},
            {"version": 1, "groups": [{"title": "A" * 301, "repositories": ["x"]}]},
        ]
        for data in cases:
            with self.subTest(data=str(data)[:60]):
                code, outputs, text = self.run_sync("--write", "--groups", self.write_groups(data), fmt="grouped")
                self.assertEqual((code, outputs["error"], text), (2, "true", PROFILE_LIST))
        code, _, _ = self.run_sync("--groups", str(self.tmp / "missing.json"), fmt="grouped")
        self.assertEqual(code, 2)

    def test_topic_groups(self) -> None:
        repos = [repo("office-booking", topics=["jsp-it-software", "booking"]),
                 repo("stock-counter", topics=["JSP-IT-Software"]),
                 repo("sbom-release-diff", topics=["jsp-it-software", "sbom"]),
                 repo("webhook-kit", topics=["webhooks"]),
                 repo("unrelated", topics=None),
                 repo("unreleased-app", topics=["jsp-it-software"])]
        releases = {r["name"]: {"tag_name": "v0.1.0"} for r in repos if r["name"] != "unreleased-app"}
        groups = {"version": 1, "groups": [
            {"title": "💼 Software solutions", "summary": "Apps.", "topics": ["jsp-it-software"]},
            {"title": "🚚 Software delivery", "repositories": ["sbom-release-diff"]},
            {"title": "🔌 Integration", "repositories": ["webhook-kit"], "topics": ["webhooks"]},
        ]}
        code, _, text = self.run_sync("--write", "--groups", self.write_groups(groups), fmt="grouped",
                                      api=fake_api(repos=repos, releases=releases))
        self.assertEqual(code, 0)
        block = text[text.index(sp.MARK_START):text.index(sp.MARK_END)]

        def section(title: str) -> str:
            start = block.index(f"#### {title}")
            end = block.find("#### ", start + 5)
            return block[start:end if end >= 0 else len(block)]

        apps = section("💼 Software solutions")
        # Topics are matched without regard to case; projects are sorted by name.
        self.assertLess(apps.index("office-booking"), apps.index("stock-counter"))
        # A repository named in another group stays there, even when it has the topic.
        self.assertNotIn("sbom-release-diff", apps)
        self.assertIn("sbom-release-diff", section("🚚 Software delivery"))
        # A project is listed once, however many groups match it.
        self.assertEqual(block.count("](https://github.com/example/webhook-kit)"), 1)
        self.assertIn("unrelated", section("Other published projects"))
        self.assertNotIn("unreleased-app", apps)
        self.assertIn("unreleased-app", section("In development"))
        # The order of the groups file is kept.
        self.assertLess(block.index("💼 Software solutions"), block.index("🚚 Software delivery"))

    def test_invalid_topic_groups(self) -> None:
        cases = [
            {"version": 1, "groups": [{"title": "A"}]},
            {"version": 1, "groups": [{"title": "A", "repositories": [], "topics": []}]},
            {"version": 1, "groups": [{"title": "A", "topics": ["Upper-Case"]}]},
            {"version": 1, "groups": [{"title": "A", "topics": ["has space"]}]},
            {"version": 1, "groups": [{"title": "A", "topics": "jsp-it-software"}]},
            {"version": 1, "groups": [{"title": "A", "topics": ["x"]}, {"title": "B", "topics": ["x"]}]},
        ]
        for data in cases:
            with self.subTest(data=str(data)[:60]):
                code, outputs, text = self.run_sync("--write", "--groups", self.write_groups(data), fmt="grouped")
                self.assertEqual((code, outputs["error"], text), (2, "true", PROFILE_LIST))

    def test_display_names(self) -> None:
        repos = [repo("jsp-business-suite"), repo("business-checklists"), repo("unreleased-app")]
        releases = {"jsp-business-suite": {"tag_name": "v0.2.0"}, "business-checklists": {"tag_name": "v0.4.0"}}
        groups = {"version": 1,
                  "names": {"JSP-Business-Suite": "JSP-IT  Business Suite", "unreleased-app": "Next <App>"},
                  "groups": [{"title": "🧩 Suite", "repositories": ["jsp-business-suite", "business-checklists"]}]}
        code, _, text = self.run_sync("--write", "--groups", self.write_groups(groups), fmt="grouped",
                                      api=fake_api(repos=repos, releases=releases))
        self.assertEqual(code, 0)
        block = text[text.index(sp.MARK_START):text.index(sp.MARK_END)]
        # The name from the file replaces the derived one (case of the key ignored, spaces normalized) ...
        # A hyphen in the name does not break the line either.
        self.assertIn("[JSP&#8209;IT&nbsp;Business&nbsp;Suite](https://github.com/example/jsp-business-suite)", block)
        self.assertNotIn("Jsp", block)
        # ... sorts by the new name, applies to projects in development too, and is escaped.
        self.assertLess(block.index("Business&nbsp;Checklists"), block.index("JSP&#8209;IT&nbsp;Business"))
        self.assertIn("[Next &lt;App&gt;](https://github.com/example/unreleased-app)", block)
        # A longer introduction fits in a group's summary.
        groups["groups"][0]["summary"] = "word " * 199 + "end."
        code, _, _ = self.run_sync("--groups", self.write_groups(groups), fmt="grouped",
                                   api=fake_api(repos=repos, releases=releases))
        self.assertEqual(code, 0)
        # A blank line in the summary starts a new paragraph; single line breaks and spaces are normalized.
        groups["groups"][0]["summary"] = "First  paragraph\nstill first.\n \n\n\nSecond <one>."
        code, _, text = self.run_sync("--write", "--groups", self.write_groups(groups), fmt="grouped",
                                      api=fake_api(repos=repos, releases=releases))
        self.assertEqual(code, 0)
        self.assertIn("#### 🧩 Suite\n\nFirst paragraph still first.\n\nSecond &lt;one&gt;.\n\n| Project", text)
        # Without names the derived names come back.
        del groups["names"]
        code, _, plain = self.run_sync("--write", "--groups", self.write_groups(groups), fmt="grouped",
                                       api=fake_api(repos=repos, releases=releases))
        self.assertEqual(code, 0)
        self.assertNotIn("JSP-IT", plain)
        self.assertIn("[Jsp&nbsp;Business&nbsp;Suite]", plain)

    def test_invalid_display_names(self) -> None:
        base = [{"title": "A", "repositories": ["x"]}]
        cases = [
            {"version": 1, "names": ["x"], "groups": base},
            {"version": 1, "names": {"../evil": "Evil"}, "groups": base},
            {"version": 1, "names": {"x": ""}, "groups": base},
            {"version": 1, "names": {"x": "two\nlines"}, "groups": base},
            {"version": 1, "names": {"x": 5}, "groups": base},
            {"version": 1, "names": {"x": "A" * 101}, "groups": base},
            {"version": 1, "names": {"x": "A", "X": "B"}, "groups": base},
        ]
        for data in cases:
            with self.subTest(data=str(data)[:60]):
                code, outputs, text = self.run_sync("--write", "--groups", self.write_groups(data), fmt="grouped")
                self.assertEqual((code, outputs["error"], text), (2, "true", PROFILE_LIST))

    def test_group_text_is_escaped(self) -> None:
        groups = {"version": 1, "groups": [{"title": "<img src=x> [link](javascript:x)",
                                            "summary": "a | b", "repositories": ["sbom-release-diff"]}]}
        _, _, text = self.run_sync("--write", "--groups", self.write_groups(groups), fmt="grouped")
        self.assertIn(r"#### &lt;img src=x&gt; \[link\](javascript:x)", text)
        self.assertIn(r"a \| b", text)


if __name__ == "__main__":
    unittest.main()
