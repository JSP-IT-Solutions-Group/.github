#!/usr/bin/env python3
"""Update a profile README's list of published open-source projects from GitHub.

The list is generated between these markers, which must already exist in the
README (add them once by hand around the list or table):

    <!-- github-projects:start -->
    ...
    <!-- github-projects:end -->

A repository is listed when it is **public**, not a fork, not archived and not
a template, has a licence that GitHub recognises and has at least one published
release. The account's profile repository (named like the account) and
`.github` are never listed. Private repositories are never read into the list:
they are filtered out twice (by `private` and by `visibility`).

Names come from the repository name ("sbom-release-diff" → "SBOM Release Diff"),
descriptions from the repository's "About" text. Projects are sorted by name.

Formats:
  list     "- **[Name](url)** — Description.<br>" + "Language · Licence · release badge"
  table    | Project | Description | Details |
           Project names do not wrap; Details is "Language<br>release badge".
  grouped  One table per use-case group from a groups file (--groups), in the
           same layout as `table`. A group lists the repositories it names
           and, optionally, the repositories with one of its GitHub topics
           (for example every repository with the topic `jsp-it-software`).
           A repository named in a group stays in that group; otherwise the
           first group with a matching topic gets it. Released projects in no
           group are listed under "Other published projects". Public, licensed
           repositories without a published release are listed separately as
           "In development", so released and planned work are never mixed.

It only edits the local file; committing and opening a pull request is left to
the calling workflow. If the GitHub API is unavailable, nothing is written.

Exit codes: 0 done (changed or not), 2 usage/profile error, 3 data unavailable.
Python 3.11+, standard library only.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_profile_consistency as pc  # noqa: E402

__version__ = pc.__version__

MARK_START = "<!-- github-projects:start -->"
MARK_END = "<!-- github-projects:end -->"
API_ROOT = "https://api.github.com"
ACRONYMS = {"ai", "api", "cd", "ci", "cli", "csv", "http", "iot", "json", "llm", "mcp", "oss", "pdf",
            "sbom", "sdk", "sql", "ui", "url", "ux", "wp", "yaml"}
SPECIAL_WORDS = {"github": "GitHub", "javascript": "JavaScript", "typescript": "TypeScript",
                 "dotnet": ".NET", "gitlab": "GitLab", "openapi": "OpenAPI", "wordpress": "WordPress"}

ApiGet = Callable[[str], Any]


class SyncError(Exception):
    """The profile cannot be updated safely (exit code 2)."""


class Unavailable(Exception):
    """GitHub data could not be read (exit code 3, nothing written)."""


@dataclass
class Project:
    repo: str
    name: str
    url: str
    description: str
    language: str
    license: str
    release: str  # tag of the latest published release; "" when there is none
    topics: tuple[str, ...] = ()  # the repository's GitHub topics, lower case


@dataclass
class Group:
    title: str
    summary: str
    repositories: list[str]
    topics: list[str] = dataclasses.field(default_factory=list)


GROUPS_SCHEMA_VERSION = 1
MAX_GROUPS = 20
MAX_GROUP_TEXT = 300
MAX_GROUP_SUMMARY = 1000
MAX_NAMES = 100
MAX_NAME = 100


# --------------------------------------------------------------------------
# GitHub API
# --------------------------------------------------------------------------


def make_api_get(token: str | None, timeout: float, retries: int) -> ApiGet:
    """GET a GitHub REST API path. Returns parsed JSON, or None for 404."""

    def get(path: str) -> Any:
        url = path if path.startswith("https://") else API_ROOT + path
        headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28",
                   "User-Agent": f"jsp-profile-projects-sync/{__version__}"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        last_error = "unknown error"
        for attempt in range(retries + 1):
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=timeout) as resp:
                    return json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as exc:
                if exc.code == 404:
                    return None
                last_error = f"HTTP {exc.code} for {path}"
                if exc.code < 500 and exc.code not in (403, 429):
                    break
            except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
                last_error = f"{type(exc).__name__} for {path}: {getattr(exc, 'reason', exc)}"
            if attempt < retries:
                time.sleep(min(2 ** attempt, 8))
        raise Unavailable(last_error)

    return get


def list_repositories(owner: str, api: ApiGet) -> list[dict[str, Any]]:
    account = api(f"/users/{urllib.parse.quote(owner)}")
    if not isinstance(account, dict):
        raise SyncError(f"GitHub account {owner!r} not found")
    base = (f"/orgs/{urllib.parse.quote(owner)}/repos?type=public"
            if account.get("type") == "Organization" else f"/users/{urllib.parse.quote(owner)}/repos?type=owner")
    repos: list[dict[str, Any]] = []
    for page in range(1, 51):
        batch = api(f"{base}&per_page=100&page={page}")
        if not isinstance(batch, list):
            raise Unavailable(f"unexpected repository list for {owner}")
        repos.extend(r for r in batch if isinstance(r, dict))
        if len(batch) < 100:
            break
    return repos


def display_name(repo: str) -> str:
    words = []
    for part in [p for p in re.split(r"[-_.]+", repo) if p]:
        low = part.lower()
        words.append(SPECIAL_WORDS.get(low) or (part.upper() if low in ACRONYMS else part[:1].upper() + part[1:]))
    return " ".join(words) or repo


def is_candidate(repo: dict[str, Any], owner: str, exclude: set[str]) -> bool:
    name = str(repo.get("name") or "")
    return (repo.get("private") is False
            and repo.get("visibility", "public") == "public"
            and not repo.get("fork") and not repo.get("archived") and not repo.get("is_template")
            and str((repo.get("owner") or {}).get("login", owner)).lower() == owner.lower()
            and name.lower() not in {owner.lower(), ".github"} | {e.lower() for e in exclude})


def collect_projects(owner: str, api: ApiGet, exclude: set[str],
                     include_unreleased: bool = False) -> list[Project]:
    """Licensed public projects. Without a published release they are skipped,
    or kept with ``release == ""`` when ``include_unreleased`` is set."""
    projects = []
    for repo in list_repositories(owner, api):
        if not is_candidate(repo, owner, exclude):
            continue
        licence = (repo.get("license") or {}).get("spdx_id")
        if not licence or licence == "NOASSERTION":
            continue
        release = api(f"/repos/{urllib.parse.quote(owner)}/{urllib.parse.quote(repo['name'])}/releases/latest")
        published = isinstance(release, dict) and bool(release.get("tag_name")) and not release.get("draft")
        if not published and not include_unreleased:
            continue
        projects.append(Project(
            repo=repo["name"], name=display_name(repo["name"]), url=str(repo.get("html_url") or
                                                                         f"https://github.com/{owner}/{repo['name']}"),
            description=" ".join(str(repo.get("description") or "").split()),
            language=str(repo.get("language") or ""), license=licence,
            release=str(release["tag_name"]) if published else "",
            topics=tuple(sorted({t.lower() for t in repo.get("topics") or [] if isinstance(t, str)}))))
    return sorted(projects, key=lambda p: p.name.lower())


# --------------------------------------------------------------------------
# Rendering and README update
# --------------------------------------------------------------------------


def _md(text: str) -> str:
    text = text.replace("\\", "\\\\").replace("[", "\\[").replace("]", "\\]")
    return text.replace("<", "&lt;").replace(">", "&gt;").replace("|", "\\|")


def load_groups(path: str) -> list[Group]:
    """Read and validate a use-case groups file (JSON, schema version 1)."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise SyncError(f"groups file {path!r} not found") from None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SyncError(f"groups file {path!r} is not valid JSON: {exc}") from None
    if not isinstance(data, dict) or data.get("version") != GROUPS_SCHEMA_VERSION:
        raise SyncError(f"groups file must be an object with \"version\": {GROUPS_SCHEMA_VERSION}")
    raw = data.get("groups")
    if not isinstance(raw, list) or not raw or len(raw) > MAX_GROUPS:
        raise SyncError(f"groups file needs 1 to {MAX_GROUPS} groups")
    groups: list[Group] = []
    seen_titles: set[str] = set()
    seen_repos: dict[str, str] = {}
    seen_topics: dict[str, str] = {}
    for index, item in enumerate(raw):
        where = f"groups[{index}]"
        if not isinstance(item, dict) or set(item) - {"title", "summary", "repositories", "topics"}:
            raise SyncError(f"{where} must be an object with title, summary, repositories and topics")
        title, summary = item.get("title"), item.get("summary", "")
        repos, topics = item.get("repositories", []), item.get("topics", [])
        if not isinstance(title, str) or not title.strip() or len(title) > MAX_GROUP_TEXT:
            raise SyncError(f"{where}.title must be a non-empty string")
        if not isinstance(summary, str) or len(summary) > MAX_GROUP_SUMMARY:
            raise SyncError(f"{where}.summary must be a string of at most {MAX_GROUP_SUMMARY} characters")
        if title.strip().lower() in seen_titles:
            raise SyncError(f"{where}.title {title!r} is used twice")
        seen_titles.add(title.strip().lower())
        if (not isinstance(repos, list)
                or not all(isinstance(r, str) and re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", r) for r in repos)):
            raise SyncError(f"{where}.repositories must be a list of repository names")
        if (not isinstance(topics, list)
                or not all(isinstance(t, str) and re.fullmatch(r"[a-z0-9][a-z0-9-]{0,49}", t) for t in topics)):
            raise SyncError(f"{where}.topics must be a list of GitHub topics (lower case letters, digits, hyphens)")
        if not repos and not topics:
            raise SyncError(f"{where} needs repositories or topics")
        for name in repos:
            if name.lower() in seen_repos:
                raise SyncError(f"repository {name!r} is in both {seen_repos[name.lower()]!r} and {title!r}")
            seen_repos[name.lower()] = title
        for topic in topics:
            if topic in seen_topics:
                raise SyncError(f"topic {topic!r} is in both {seen_topics[topic]!r} and {title!r}")
            seen_topics[topic] = title
        # A blank line in the summary starts a new paragraph; other white space is normalized.
        paragraphs = (" ".join(part.split()) for part in re.split(r"\n[ \t]*\n", summary))
        summary = "\n\n".join(part for part in paragraphs if part)
        groups.append(Group(" ".join(title.split()), summary, list(repos), list(topics)))
    return groups


def load_names(path: str) -> dict[str, str]:
    """The optional "names" of a groups file: display names for repositories whose name cannot be derived from the
    repository name (for example a brand written with a hyphen), keyed by repository name (case ignored)."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))  # load_groups has validated the file already
    raw = data.get("names", {}) if isinstance(data, dict) else {}
    if not isinstance(raw, dict) or len(raw) > MAX_NAMES:
        raise SyncError(f"groups file \"names\" must be an object with at most {MAX_NAMES} entries")
    names: dict[str, str] = {}
    for repo, name in raw.items():
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", repo):
            raise SyncError(f"names: {repo!r} is not a repository name")
        if not isinstance(name, str) or not name.strip() or len(name) > MAX_NAME or not name.isprintable():
            raise SyncError(f"names.{repo} must be a one-line name of 1 to {MAX_NAME} characters")
        if repo.lower() in names:
            raise SyncError(f"names: {repo!r} is given twice")
        names[repo.lower()] = " ".join(name.split())
    return names


def apply_names(projects: list[Project], names: dict[str, str]) -> None:
    for p in projects:
        if p.repo.lower() in names:
            p.name = names[p.repo.lower()]


def assign_groups(projects: list[Project], groups: list[Group]) -> dict[str, list[Project]]:
    """Members of each group, by title. A project named in a group's repositories belongs to that group;
    otherwise it belongs to the first group (in file order) that names one of its topics. A project is in at
    most one group."""
    by_repo = {p.repo.lower(): p for p in projects}
    members: dict[str, list[Project]] = {g.title: [] for g in groups}
    used: set[str] = set()
    for group in groups:
        for name in group.repositories:
            p = by_repo.get(name.lower())
            if p and p.repo.lower() not in used:
                members[group.title].append(p)
                used.add(p.repo.lower())
    for group in groups:
        wanted = set(group.topics)
        for p in projects:
            if wanted and p.repo.lower() not in used and wanted & set(p.topics):
                members[group.title].append(p)
                used.add(p.repo.lower())
    return members


def _project_table(projects: list[Project], owner: str) -> list[str]:
    """The `table` layout, also used for each group of the `grouped` format.

    Non-breaking spaces and hyphens keep each project name on one line, and the
    language and release badge share the Details column, so the description keeps
    its width.
    """
    lines = ["| Project | Description | Details |", "|---------|-------------|---------|"]
    for p in projects:
        name = _md(p.name).replace(" ", "&nbsp;").replace("-", "&#8209;")
        badge = f"![Release](https://img.shields.io/github/v/release/{owner}/{p.repo})"
        details = f"{_md(p.language)}<br>{badge}" if p.language else badge
        lines.append(f"| [{name}]({p.url}) | {_md(p.description)} | {details} |")
    return lines


def render_grouped(projects: list[Project], owner: str, groups: list[Group]) -> str:
    released = [p for p in projects if p.release]
    planned = sorted((p for p in projects if not p.release), key=lambda p: p.name.lower())
    assigned = assign_groups(released, groups)
    lines = [MARK_START, f"<!-- Generated from the public GitHub repositories of {owner} by the weekly profile "
             "sync, grouped by the profile repository's groups file. Edit a description in the repository's "
             "About text and a group in the groups file; edits here are overwritten. -->", ""]
    used: set[str] = set()
    for group in groups:
        members = assigned[group.title]
        if not members:
            continue
        used.update(p.repo.lower() for p in members)
        lines += [f"#### {_md(group.title)}", ""]
        if group.summary:
            lines += [_md(group.summary), ""]
        lines += _project_table(sorted(members, key=lambda x: x.name.lower()), owner) + [""]
    others = [p for p in released if p.repo.lower() not in used]
    if others:
        lines += ["#### Other published projects", ""] + _project_table(
            sorted(others, key=lambda x: x.name.lower()), owner) + [""]
    if planned:
        lines += ["#### In development", "",
                  "Public repositories with an open-source licence but no published release yet. They are "
                  "work in progress and not ready for production use.", ""]
        for p in planned:
            desc = _md(p.description)
            lines.append(f"- [{_md(p.name)}]({p.url})" + (f": {desc}" if desc else ""))
        lines.append("")
    lines += ["Forks and archived repositories are not listed.", "", MARK_END]
    return "\n".join(lines)


def render(projects: list[Project], owner: str, fmt: str, groups: list[Group] | None = None) -> str:
    if fmt == "grouped":
        return render_grouped(projects, owner, groups or [])
    projects = [p for p in projects if p.release]
    lines = [MARK_START, f"<!-- Generated from the public GitHub repositories of {owner} by the weekly profile "
             "sync. Edit a description in the repository's About text; edits here are overwritten. -->", ""]
    if fmt == "list":
        for p in projects:
            desc = _md(p.description)
            if desc and desc[-1] not in ".!?":
                desc += "."
            meta = " · ".join(x for x in (p.language, p.license) if x)
            badge = (f"[![Latest release](https://img.shields.io/github/v/release/{owner}/{p.repo}?label=release)]"
                     f"({p.url}/releases/latest)")
            lines.append(f"- **[{_md(p.name)}]({p.url})**" + (f" — {desc}" if desc else "") + "<br>")
            lines.append(f"  {meta} · {badge}" if meta else f"  {badge}")
    else:
        lines += _project_table(projects, owner)
    lines += ["", MARK_END]
    return "\n".join(lines)


def update_profile(text: str, section: str, owner: str) -> tuple[str, list[str]]:
    start, end = text.find(MARK_START), text.find(MARK_END)
    if start == -1 or end == -1:
        raise SyncError(f"the README has no {MARK_START} … {MARK_END} markers; add them once around the "
                        "project list")
    if end < start or text.count(MARK_START) > 1 or text.count(MARK_END) > 1:
        raise SyncError("project markers are duplicated or in the wrong order")
    block = text[start:end + len(MARK_END)]
    pattern = re.compile(rf"github\.com/{re.escape(owner)}/([A-Za-z0-9_.-]+?)(?=[)/?#\s]|$)", re.IGNORECASE)
    old = {m.lower() for m in pattern.findall(block)}
    new = {m.lower() for m in pattern.findall(section)}
    changes = []
    if new - old:
        changes.append("added: " + ", ".join(sorted(new - old)))
    if old - new:
        changes.append("removed: " + ", ".join(sorted(old - new)))
    if block != section and not changes:
        changes.append("updated names, descriptions, languages, licences or order")
    return text[:start] + section + text[end + len(MARK_END):], changes


# --------------------------------------------------------------------------
# Entry point
# --------------------------------------------------------------------------


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="sync_projects.py", description=__doc__.split("\n\n")[0])
    p.add_argument("--profile", required=True, help="README to update")
    p.add_argument("--owner", required=True, help="GitHub account whose public repositories are listed")
    p.add_argument("--format", choices=("list", "table", "grouped"), default="list")
    p.add_argument("--groups", default="", help="use-case groups file (JSON) for --format grouped")
    p.add_argument("--exclude", default="", help="comma-separated repository names to leave out")
    p.add_argument("--write", action="store_true", help="write changes (default: dry run)")
    p.add_argument("--pr-body", default="", help="write a pull request description here")
    p.add_argument("--github-output", default="")
    p.add_argument("--summary-file", default="")
    p.add_argument("--timeout", type=float, default=20.0)
    p.add_argument("--retries", type=int, default=2)
    p.add_argument("--tool-version", action="version", version=f"profile-consistency {__version__}")
    return p.parse_args(argv)


def _emit(path: str, text: str) -> None:
    print(text)
    if path:
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(text + "\n")


def _outputs(path: str, **values: str) -> None:
    if path:
        with open(path, "a", encoding="utf-8") as handle:
            for key, value in values.items():
                handle.write(f"{key}={value}\n")


def main(argv: list[str] | None = None, api: ApiGet | None = None) -> int:
    args = parse_args(argv)
    api = api or make_api_get(os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN"),
                              args.timeout, args.retries)
    profile = Path(args.profile)
    if not profile.is_file():
        _emit(args.summary_file, f"## Projects sync: ❌ profile `{args.profile}` not found")
        _outputs(args.github_output, changed="false", unavailable="false", error="true")
        return 2
    exclude = {e.strip() for e in args.exclude.split(",") if e.strip()}
    groups: list[Group] = []
    names: dict[str, str] = {}
    try:
        if args.format == "grouped":
            if not args.groups:
                raise SyncError("--format grouped needs --groups FILE")
            groups = load_groups(args.groups)
            names = load_names(args.groups)
        elif args.groups:
            raise SyncError("--groups is only used with --format grouped")
    except SyncError as exc:
        _emit(args.summary_file, f"## Projects sync: ❌ {exc}")
        _outputs(args.github_output, changed="false", unavailable="false", error="true")
        return 2
    try:
        projects = collect_projects(args.owner, api, exclude, include_unreleased=args.format == "grouped")
    except Unavailable as exc:
        _emit(args.summary_file, f"## Projects sync: ⚠️ GitHub data unavailable, nothing changed\n\n{exc}")
        _outputs(args.github_output, changed="false", unavailable="true", error="false")
        return 3
    except SyncError as exc:
        _emit(args.summary_file, f"## Projects sync: ❌ {exc}")
        _outputs(args.github_output, changed="false", unavailable="false", error="true")
        return 2

    apply_names(projects, names)
    original = profile.read_text(encoding="utf-8")
    try:
        updated, changes = update_profile(original, render(projects, args.owner, args.format, groups),
                                          args.owner)
    except SyncError as exc:
        _emit(args.summary_file, f"## Projects sync: ❌ cannot update `{args.profile}`\n\n{exc}")
        _outputs(args.github_output, changed="false", unavailable="false", error="true")
        return 2
    changed = updated != original
    if changed and args.write:
        profile.write_text(updated, encoding="utf-8", newline="\n")
    status = ("✏️ profile updated" if args.write else "✏️ changes needed (dry run)") if changed else "✅ up to date"
    planned = [p for p in projects if not p.release]
    projects = [p for p in projects if p.release]
    lines = [f"## Projects sync: {status}", "",
             f"**{len(projects)} published open-source projects** in the public repositories of `{args.owner}`: "
             + (", ".join(p.repo for p in projects) or "none"), ""]
    if planned:
        lines += [f"**{len(planned)} in development** (no published release yet): "
                  + ", ".join(p.repo for p in planned), ""]
    if groups:
        listed = {p.repo.lower() for p in projects} | {p.repo.lower() for p in planned}
        stale = [r for g in groups for r in g.repositories if r.lower() not in listed]
        if stale:
            lines += ["Groups file names repositories that are not listed (not public, not licensed, "
                      "excluded or renamed): " + ", ".join(stale), ""]
    lines += [f"- {c}" for c in changes] if changed else ["No changes needed."]
    _emit(args.summary_file, "\n".join(lines))
    if args.pr_body and changed:
        body = [f"### Published open-source projects ({args.owner})", "",
                f"The list now has **{len(projects)} projects**, generated from the public repositories of "
                f"`{args.owner}` that are not forks or archived and have a licence and a published release.", ""]
        body += [f"- {c}" for c in changes]
        body += ["", "Names come from the repository name and descriptions from each repository's About text. "
                     "Private repositories are never listed."]
        Path(args.pr_body).write_text("\n".join(body) + "\n", encoding="utf-8")
    _outputs(args.github_output, changed=str(changed).lower(), unavailable="false", error="false",
             projects=str(len(projects)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
