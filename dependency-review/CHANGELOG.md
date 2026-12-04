# Changelog

All notable changes to the dependency-review workflow and reviewer are
documented here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
and the project uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html).
Release tags are `dependency-review-vMAJOR.MINOR.PATCH`; the moving tag
`dependency-review-v1` points at the latest 1.x release.

## [Unreleased]

### Added

- Reusable workflow `.github/workflows/dependency-review.yml` (`workflow_call`).
- Read-only reviewer `dependency_review.py` (Python standard library only) that
  calls GitHub's dependency review API for the pull request's base and head.
- Job summary with added and removed dependencies, declared licenses, known
  advisories, policy violations and the applied policy, with an explicit note
  that missing advisory data is not proof of safety.
- Explicit `available`, `unavailable`, `not-applicable` and `error` statuses.
- Configurable policy: `fail-on-severity`, `fail-on-scopes`, `allow-licenses`,
  `deny-licenses`, `fail-on-unknown-license`, `deny-packages`,
  `fail-on-unavailable` and `enforce`.
- Opt-in workflow template, caller examples, synthetic fixtures, unit and
  workflow policy tests, and a self-test workflow with actionlint.
