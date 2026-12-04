#!/usr/bin/env python3
"""Dependency review for one pull request, using GitHub's dependency review API.

Read-only. The script asks GitHub which dependencies a pull request changes
(``GET /repos/{owner}/{repo}/dependency-graph/compare/{base}...{head}``),
evaluates the configured policy and writes a Markdown job summary and step
outputs. It never checks out, builds or runs code from the pull request, never
writes to the repository and never changes repository or organization settings.

Status values
-------------
available       the API answered; the dependency changes were reviewed
unavailable     the API is not available for this repository (for example the
                dependency graph is disabled, or a private repository has no
                GitHub Code Security); nothing was reviewed
not-applicable  there is no base/head pair to compare (not a pull request)
error           the review could not be completed (network, API or config error)

Result values: pass, fail, skip (unavailable or not applicable), error.

Missing advisory data is never treated as proof of safety: "no known
vulnerabilities" only means that no GitHub advisory matched at review time.

Python standard library only.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable

VERSION = "1.0.0"
SEVERITIES = ("low", "moderate", "high", "critical")
SCOPES = ("runtime", "development", "unknown")
MAX_RESPONSE_BYTES = 20 * 1024 * 1024
MAX_TABLE_ROWS = 150
TIMEOUT_SECONDS = 30
SHA_RE = re.compile(r"^[0-9a-f]{40}$|^[0-9a-f]{64}$")
REPO_RE = re.compile(r"^[A-Za-z0-9-]{1,39}/[A-Za-z0-9_.-]{1,100}$")
SPDX_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.+-]*$")
UNKNOWN_LICENSES = {"", "NOASSERTION", "NONE", "OTHER"}

NOT_PROOF = (
    "No known vulnerability means only that no advisory in the GitHub Advisory "
    "Database matched the package version when this review ran. It is not proof "
    "that a dependency is safe: advisories can be missing, delayed or not yet "
    "published, and ecosystems or packages without advisory coverage show none."
)


class ConfigError(ValueError):
    """An invalid workflow input."""


# --------------------------------------------------------------------------- policy


@dataclass
class Policy:
    fail_on_severity: str = "high"  # a severity, or "none"
    fail_on_scopes: tuple[str, ...] = ("runtime",)
    allow_licenses: tuple[str, ...] = ()
    deny_licenses: tuple[str, ...] = ()
    fail_on_unknown_license: bool = False
    deny_packages: tuple[str, ...] = ()
    fail_on_unavailable: bool = False
    enforce: bool = True


def split_list(text: str) -> list[str]:
    return [item.strip() for item in re.split(r"[,\n]", text or "") if item.strip()]


def build_policy(env: dict[str, str]) -> Policy:
    """Build the policy from DR_* environment variables (the workflow inputs)."""
    problems: list[str] = []
    severity = (env.get("DR_FAIL_ON_SEVERITY") or "high").strip().lower()
    if severity not in (*SEVERITIES, "none"):
        problems.append(f"fail-on-severity must be one of {', '.join(SEVERITIES)} or none")
    scopes = [s.lower() for s in split_list(env.get("DR_FAIL_ON_SCOPES", "runtime"))]
    bad_scopes = [s for s in scopes if s not in SCOPES]
    if bad_scopes:
        problems.append(f"fail-on-scopes may only contain {', '.join(SCOPES)}")
    allow = split_list(env.get("DR_ALLOW_LICENSES", ""))
    deny = split_list(env.get("DR_DENY_LICENSES", ""))
    if allow and deny:
        problems.append("set allow-licenses or deny-licenses, not both")
    for name in (*allow, *deny):
        if not SPDX_ID_RE.match(name):
            problems.append(f"'{_plain(name)}' is not an SPDX license identifier")
    packages = split_list(env.get("DR_DENY_PACKAGES", ""))
    for purl in packages:
        if not purl.startswith("pkg:") or "/" not in purl:
            problems.append(f"'{_plain(purl)}' in deny-packages is not a package URL (pkg:type/name)")
    booleans = {}
    for key in ("DR_FAIL_ON_UNKNOWN_LICENSE", "DR_FAIL_ON_UNAVAILABLE", "DR_ENFORCE"):
        value = (env.get(key) or "").strip().lower()
        if value not in ("", "true", "false"):
            problems.append(f"{key[3:].lower().replace('_', '-')} must be true or false")
        booleans[key] = value == "true"
    if problems:
        raise ConfigError("; ".join(problems))
    return Policy(
        fail_on_severity=severity,
        fail_on_scopes=tuple(dict.fromkeys(scopes)) or ("runtime",),
        allow_licenses=tuple(allow),
        deny_licenses=tuple(deny),
        fail_on_unknown_license=booleans["DR_FAIL_ON_UNKNOWN_LICENSE"],
        deny_packages=tuple(packages),
        fail_on_unavailable=booleans["DR_FAIL_ON_UNAVAILABLE"],
        enforce=(env.get("DR_ENFORCE") or "true").strip().lower() != "false",
    )


# --------------------------------------------------------------------------- licenses


def _license_tokens(expression: str) -> list[str] | None:
    tokens = re.findall(r"\(|\)|[^\s()]+", expression)
    return tokens if tokens else None


def license_verdict(expression: str | None, policy: Policy) -> str:
    """Return 'allowed', 'denied' or 'unknown' for an SPDX license expression.

    OR needs one acceptable alternative, AND needs all parts, and the exception
    after WITH is ignored. LicenseRef-* identifiers, NOASSERTION, an empty value
    and anything unparsable are 'unknown'. Without an allow or deny list every
    known license is 'allowed'.
    """
    text = (expression or "").strip()
    if text.upper() in UNKNOWN_LICENSES:
        return "unknown"
    tokens = _license_tokens(text)
    if tokens is None:
        return "unknown"
    allow = {x.lower() for x in policy.allow_licenses}
    deny = {x.lower() for x in policy.deny_licenses}
    pos = 0

    def ident(name: str) -> str:
        if name.lower().startswith("licenseref-") or not SPDX_ID_RE.match(name):
            return "unknown"
        base = name.lower().rstrip("+")
        if base in deny or name.lower() in deny:
            return "denied"
        if allow and base not in allow and name.lower() not in allow:
            return "denied"
        return "allowed"

    def combine(op: str, left: str, right: str) -> str:
        order = {"allowed": 2, "unknown": 1, "denied": 0}
        pick = max if op == "OR" else min
        return pick(left, right, key=lambda v: order[v])

    def parse_or() -> str:
        nonlocal pos
        value = parse_and()
        while pos < len(tokens) and tokens[pos].upper() == "OR":
            pos += 1
            value = combine("OR", value, parse_and())
        return value

    def parse_and() -> str:
        nonlocal pos
        value = parse_atom()
        while pos < len(tokens) and tokens[pos].upper() == "AND":
            pos += 1
            value = combine("AND", value, parse_atom())
        return value

    def parse_atom() -> str:
        nonlocal pos
        if pos >= len(tokens):
            raise ValueError("unexpected end")
        token = tokens[pos]
        pos += 1
        if token == "(":
            value = parse_or()
            if pos >= len(tokens) or tokens[pos] != ")":
                raise ValueError("missing )")
            pos += 1
            return value
        if token in (")",) or token.upper() in ("AND", "OR", "WITH"):
            raise ValueError("unexpected operator")
        value = ident(token)
        if pos < len(tokens) and tokens[pos].upper() == "WITH":
            pos += 2  # the exception identifier does not change the verdict
            if pos > len(tokens):
                raise ValueError("missing exception")
        return value

    try:
        verdict = parse_or()
    except ValueError:
        return "unknown"
    return verdict if pos == len(tokens) else "unknown"


# --------------------------------------------------------------------------- evaluation


@dataclass
class Review:
    status: str  # available | unavailable | not-applicable | error
    reason: str = ""
    base: str = ""
    head: str = ""
    changes: list[dict[str, Any]] = field(default_factory=list)
    violations: list[str] = field(default_factory=list)
    license_issues: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def added(self) -> list[dict[str, Any]]:
        return [c for c in self.changes if c.get("change_type") == "added"]

    @property
    def removed(self) -> list[dict[str, Any]]:
        return [c for c in self.changes if c.get("change_type") == "removed"]

    @property
    def vulnerable(self) -> list[dict[str, Any]]:
        return [c for c in self.added if c.get("vulnerabilities")]

    def result(self, policy: Policy) -> str:
        if self.status == "error":
            return "error"
        if self.status == "unavailable":
            return "fail" if policy.fail_on_unavailable else "skip"
        if self.status == "not-applicable":
            return "skip"
        return "fail" if self.violations else "pass"


def _scope(change: dict[str, Any]) -> str:
    scope = str(change.get("scope") or "unknown").lower()
    return scope if scope in SCOPES else "unknown"


def _purl_matches(purl: str, rule: str) -> bool:
    base = purl.split("?", 1)[0].split("#", 1)[0]
    name = base.rsplit("@", 1)[0] if "@" in base[4:] else base
    rule_l = rule.lower()
    return base.lower() == rule_l or name.lower() == rule_l


def evaluate(review: Review, policy: Policy) -> None:
    """Fill violations and license issues for an available review."""
    threshold = SEVERITIES.index(policy.fail_on_severity) if policy.fail_on_severity in SEVERITIES else None
    for change in review.added:
        label = package_label(change)
        if threshold is not None and _scope(change) in policy.fail_on_scopes:
            for vuln in change.get("vulnerabilities") or []:
                severity = str(vuln.get("severity") or "").lower()
                if severity in SEVERITIES and SEVERITIES.index(severity) >= threshold:
                    review.violations.append(
                        f"{label} ({_scope(change)}) has a {severity} severity advisory "
                        f"{vuln.get('advisory_ghsa_id') or ''}".rstrip()
                    )
        verdict = license_verdict(change.get("license"), policy)
        if verdict == "denied":
            message = f"{label} declares the license {change.get('license')}, which the policy does not allow"
            review.license_issues.append(message)
            review.violations.append(message)
        elif verdict == "unknown":
            message = f"{label} has no recognisable SPDX license ({change.get('license') or 'none declared'})"
            review.license_issues.append(message)
            if policy.fail_on_unknown_license:
                review.violations.append(message)
        purl = str(change.get("package_url") or "")
        for rule in policy.deny_packages:
            if purl and _purl_matches(purl, rule):
                review.violations.append(f"{label} matches the denied package {rule}")


def package_label(change: dict[str, Any]) -> str:
    name = str(change.get("name") or "?")
    version = str(change.get("version") or "")
    return f"{name}@{version}" if version else name


# --------------------------------------------------------------------------- API


Fetcher = Callable[[str, str], tuple[int, bytes, dict[str, str]]]


def http_get(url: str, token: str) -> tuple[int, bytes, dict[str, str]]:
    """GET a GitHub API URL. The token is sent only in the Authorization header."""
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": f"jsp-it-dependency-review/{VERSION}",
            **({"Authorization": f"Bearer {token}"} if token else {}),
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:  # noqa: S310
            return response.status, response.read(MAX_RESPONSE_BYTES + 1), dict(response.headers)
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read(64 * 1024), dict(exc.headers or {})


def classify(code: int, body: bytes) -> tuple[str, str, list[dict[str, Any]]]:
    """Map an API response to (status, reason, changes)."""
    if len(body) > MAX_RESPONSE_BYTES:
        return "error", "the dependency review response is larger than the supported limit", []
    try:
        data = json.loads(body.decode("utf-8")) if body else None
    except (UnicodeDecodeError, json.JSONDecodeError):
        data = None
    message = _plain(str(data.get("message"))) if isinstance(data, dict) and data.get("message") else ""
    if code == 200:
        if not isinstance(data, list) or not all(isinstance(c, dict) for c in data):
            return "error", "the dependency review API returned an unexpected response", []
        return "available", "", data
    if code == 429 or (code == 403 and "rate limit" in message.lower()):
        return "error", "the GitHub API rate limit was exceeded", []
    if code == 403:
        reason = message or "Forbidden"
        return "unavailable", (
            f"GitHub answered: {reason}. Dependency review needs the dependency graph, and on "
            "private repositories GitHub Code Security."
        ), []
    if code == 404:
        return "error", f"repository or commits not found with the job token ({message or 'Not Found'})", []
    if code == 401:
        return "error", "the job token was not accepted", []
    return "error", f"the dependency review API answered HTTP {code}" + (f": {message}" if message else ""), []


def comparison_refs(env: dict[str, str]) -> tuple[str, str] | None:
    """Base and head commit SHAs from explicit inputs or the triggering event."""
    base = (env.get("DR_BASE_REF") or "").strip()
    head = (env.get("DR_HEAD_REF") or "").strip()
    if base and head:
        return base, head
    path = env.get("GITHUB_EVENT_PATH")
    if not path:
        return None
    try:
        with open(path, encoding="utf-8") as handle:
            event = json.load(handle)
    except (OSError, ValueError):
        return None
    pr = event.get("pull_request") if isinstance(event, dict) else None
    if isinstance(pr, dict):
        base_sha = (pr.get("base") or {}).get("sha")
        head_sha = (pr.get("head") or {}).get("sha")
        if base_sha and head_sha:
            return str(base_sha), str(head_sha)
    group = event.get("merge_group") if isinstance(event, dict) else None
    if isinstance(group, dict) and group.get("base_sha") and group.get("head_sha"):
        return str(group["base_sha"]), str(group["head_sha"])
    return None


def run_review(env: dict[str, str], policy: Policy, fetch: Fetcher = http_get) -> Review:
    refs = comparison_refs(env)
    if refs is None:
        return Review(
            "not-applicable",
            "there is no pull request (or base-ref and head-ref) to compare",
        )
    base, head = refs
    repo = env.get("GITHUB_REPOSITORY", "")
    if not REPO_RE.match(repo):
        return Review("error", "GITHUB_REPOSITORY is missing or invalid")
    for ref in (base, head):
        if not re.match(r"^[A-Za-z0-9._/-]{1,250}$", ref) or ".." in ref:
            return Review("error", "base-ref and head-ref must be commit SHAs or plain ref names")
    api = (env.get("GITHUB_API_URL") or "https://api.github.com").rstrip("/")
    url = f"{api}/repos/{repo}/dependency-graph/compare/{urllib.parse.quote(base, safe='')}...{urllib.parse.quote(head, safe='')}"
    try:
        code, body, headers = fetch(url, env.get("DR_TOKEN", ""))
    except (OSError, urllib.error.URLError) as exc:
        return Review("error", f"could not reach the GitHub API ({type(exc).__name__})", base, head)
    status, reason, changes = classify(code, body)
    review = Review(status, reason, base, head, changes)
    snapshot = headers.get("x-github-dependency-graph-snapshot-warnings") or headers.get(
        "X-GitHub-Dependency-Graph-Snapshot-Warnings"
    )
    if snapshot:
        review.warnings.append(
            "GitHub reported dependency snapshot warnings; the comparison may be incomplete: "
            + _plain(snapshot)[:300]
        )
    if status == "available":
        evaluate(review, policy)
    return review


# --------------------------------------------------------------------------- rendering


def _plain(text: str) -> str:
    """Remove control and bidirectional formatting characters."""
    out = []
    for ch in str(text):
        code = ord(ch)
        if code < 32 or code == 127 or 0x200B <= code <= 0x200F or 0x202A <= code <= 0x202E or 0x2066 <= code <= 0x2069:
            out.append(" ")
        else:
            out.append(ch)
    return re.sub(r"\s+", " ", "".join(out)).strip()


def md(text: Any) -> str:
    """Escape untrusted text for Markdown table cells and inline text."""
    value = _plain(str(text))
    return re.sub(r"([\\`*_{}\[\]()<>#+!|~@&-])", r"\\\1", value)


def code(text: Any) -> str:
    value = _plain(str(text)).replace("|", "/")
    if not value or "`" in value:
        return md(value)
    return f"`{value}`"


def _link(url: Any, label: str) -> str:
    value = str(url or "")
    if re.match(r"^https://github\.com/advisories/GHSA(-[23456789cfghjmpqrvwx]{4}){3}$", value):
        return f"[{md(label)}]({value})"
    return md(label)


def _vulns(change: dict[str, Any]) -> str:
    vulns = change.get("vulnerabilities") or []
    if not vulns:
        return "none known"
    parts = [
        f"{md(v.get('severity') or 'unknown')}: {_link(v.get('advisory_url'), v.get('advisory_ghsa_id') or 'advisory')}"
        for v in vulns
    ]
    return "<br>".join(parts)


def render_summary(review: Review, policy: Policy) -> str:
    result = review.result(policy)
    icon = {"pass": "✅", "fail": "❌", "skip": "⏭️", "error": "⚠️"}[result]
    lines = ["## Dependency review", ""]
    if review.status == "available":
        lines.append(
            f"{icon} **{result.upper()}**: compared {code(review.base[:12])}...{code(review.head[:12])} "
            "with the GitHub dependency graph."
        )
    elif review.status == "unavailable":
        blocking = " The policy `fail-on-unavailable` makes this a failure." if result == "fail" else ""
        lines.append(f"{icon} **{result.upper()}**: dependency review is **not available** for this repository. Nothing was reviewed.{blocking}")
        lines += ["", md(review.reason)]
    elif review.status == "not-applicable":
        lines.append(f"{icon} **SKIP**: not applicable, {md(review.reason)}.")
    else:
        lines.append(f"{icon} **ERROR**: the review could not be completed: {md(review.reason)}.")
        lines += ["", "No dependency information is shown, and no result should be read as safe."]
    for warning in review.warnings:
        lines += ["", f"⚠️ {md(warning)}"]
    lines.append("")

    if review.status == "available":
        added, removed, vulnerable = review.added, review.removed, review.vulnerable
        lines += [
            "| Added | Removed | Added with known advisories | License findings | Policy violations |",
            "|---:|---:|---:|---:|---:|",
            f"| {len(added)} | {len(removed)} | {len(vulnerable)} | {len(review.license_issues)} | {len(review.violations)} |",
            "",
        ]
        if review.violations:
            lines += ["### Policy violations", ""]
            lines += [f"- {md(v)}" for v in review.violations[:MAX_TABLE_ROWS]]
            lines.append("")
        if added:
            lines += [
                "### Added dependencies",
                "",
                "| Package | Version | Ecosystem | Scope | Manifest | Declared license | Known advisories |",
                "|---|---|---|---|---|---|---|",
            ]
            for change in sorted(added, key=lambda c: (str(c.get("manifest")), str(c.get("name")), str(c.get("version"))))[:MAX_TABLE_ROWS]:
                lines.append(
                    f"| {code(change.get('name') or '?')} | {code(change.get('version') or '')} | "
                    f"{md(change.get('ecosystem') or '')} | {md(_scope(change))} | {code(change.get('manifest') or '')} | "
                    f"{code(change.get('license')) if change.get('license') else 'not declared'} | {_vulns(change)} |"
                )
            if len(added) > MAX_TABLE_ROWS:
                lines.append(f"\n{len(added) - MAX_TABLE_ROWS} more added dependencies are not listed.")
            lines.append("")
        else:
            lines += ["No dependencies were added.", ""]
        if vulnerable:
            lines += ["### Advisories for added dependencies", ""]
            for change in vulnerable[:MAX_TABLE_ROWS]:
                for v in change.get("vulnerabilities") or []:
                    lines.append(
                        f"- **{md(v.get('severity') or 'unknown')}** "
                        f"{_link(v.get('advisory_url'), v.get('advisory_ghsa_id') or 'advisory')} in "
                        f"{code(package_label(change))}: {md(v.get('advisory_summary') or '')}"
                    )
            lines.append("")
        if review.license_issues:
            lines += ["### License findings", ""]
            lines += [f"- {md(v)}" for v in review.license_issues[:MAX_TABLE_ROWS]]
            lines.append("")
        if removed:
            lines += ["<details><summary>Removed dependencies (" + str(len(removed)) + ")</summary>", ""]
            lines += [f"- {code(package_label(c))} ({md(c.get('ecosystem') or '')}, {code(c.get('manifest') or '')})" for c in removed[:MAX_TABLE_ROWS]]
            lines += ["", "</details>", ""]
        lines += [f"> {NOT_PROOF}", ""]

    lines += [
        "<details><summary>Policy</summary>",
        "",
        f"- Fail on advisories of severity: {md(policy.fail_on_severity)} or higher, in scopes: {md(', '.join(policy.fail_on_scopes))}",
        f"- Allowed licenses: {md(', '.join(policy.allow_licenses)) or 'any'}; denied licenses: {md(', '.join(policy.deny_licenses)) or 'none'}",
        f"- Fail on unknown licenses: {str(policy.fail_on_unknown_license).lower()}; denied packages: {md(', '.join(policy.deny_packages)) or 'none'}",
        f"- Fail when unavailable: {str(policy.fail_on_unavailable).lower()}; enforce: {str(policy.enforce).lower()}",
        "",
        "</details>",
        "",
    ]
    return "\n".join(lines)


def write_outputs(path: str | None, review: Review, policy: Policy) -> None:
    values = {
        "status": review.status,
        "result": review.result(policy),
        "added": str(len(review.added)) if review.status == "available" else "",
        "vulnerable": str(len(review.vulnerable)) if review.status == "available" else "",
        "license-issues": str(len(review.license_issues)) if review.status == "available" else "",
        "violations": str(len(review.violations)) if review.status == "available" else "",
    }
    text = "".join(f"{k}={v}\n" for k, v in values.items())
    if path:
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(text)
    else:
        sys.stdout.write(text)


def main(argv: list[str] | None = None, env: dict[str, str] | None = None, fetch: Fetcher = http_get) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--summary-file", help="append the Markdown summary to this file")
    parser.add_argument("--github-output", help="append step outputs to this file")
    parser.add_argument("--changes-file", help="review this saved API response instead of calling GitHub (testing)")
    parser.add_argument("--version", action="version", version=VERSION)
    args = parser.parse_args(argv)
    env = dict(os.environ if env is None else env)
    try:
        policy = build_policy(env)
    except ConfigError as exc:
        review, policy = Review("error", f"configuration error: {exc}"), Policy()
    else:
        if args.changes_file:
            with open(args.changes_file, "rb") as handle:
                body = handle.read()
            env.setdefault("DR_BASE_REF", "0" * 40)
            env.setdefault("DR_HEAD_REF", "1" * 40)
            env.setdefault("GITHUB_REPOSITORY", "example/synthetic")
            review = run_review(env, policy, lambda _u, _t: (200, body, {}))
        else:
            review = run_review(env, policy, fetch)
    summary = render_summary(review, policy)
    if args.summary_file:
        with open(args.summary_file, "a", encoding="utf-8") as handle:
            handle.write(summary)
    else:
        sys.stdout.write(summary)
    write_outputs(args.github_output, review, policy)
    for violation in review.violations[:50]:
        print(f"::error title=Dependency review::{_plain(violation)}")
    result = review.result(policy)
    print(f"Dependency review: status={review.status} result={result}", file=sys.stderr)
    return 1 if result in ("fail", "error") else 0


if __name__ == "__main__":
    sys.exit(main())
