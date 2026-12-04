# Dependency review workflow

A reusable, **opt-in** GitHub Actions workflow that reviews the dependencies a
pull request adds or removes. It is **read-only**:

- It asks GitHub's [dependency review API](https://docs.github.com/en/rest/dependency-graph/dependency-review)
  which dependencies change between the pull request's base and head commits.
- It never checks out, builds or runs code from the pull request. The only
  checkout is this repository's reviewer script, at a ref the caller chooses.
- It needs only `contents: read`, and uses no secrets apart from the job's
  read-only `GITHUB_TOKEN`.
- It never changes repository or organization settings, and no repository is
  enrolled automatically. A repository uses it only after a maintainer adds a
  caller workflow.

The job summary lists:

- every added dependency with its version, ecosystem, scope, manifest,
  **declared license** and **known advisories** (severity and GitHub advisory
  link);
- policy violations and license findings;
- removed dependencies, in a collapsed section;
- the policy that was applied.

## What "no known vulnerabilities" means

The summary says **none known** when no advisory in the GitHub Advisory
Database matched a package version at the time of the review. That is **not
proof that a dependency is safe**:

- advisories can be missing, delayed or unpublished;
- ecosystems and packages without advisory coverage always show none;
- an advisory published after the review is not seen until the workflow runs
  again.

The summary states this every time it lists dependencies.

## Availability

Dependency review depends on GitHub features that a repository may not have.
The workflow checks this on every run and reports an explicit status instead of
silently passing:

| Status | Meaning | Result |
|---|---|---|
| `available` | The API answered and the changes were reviewed. | `pass` or `fail` |
| `unavailable` | GitHub refused the request: the dependency graph is disabled, or a private or internal repository has no GitHub Code Security (Advanced Security). Nothing was reviewed. | `skip`, or `fail` with `fail-on-unavailable: true` |
| `not-applicable` | There is no base/head pair, for example on a push or a manual run. | `skip` |
| `error` | The review could not be completed: network, rate limit, missing commits or an invalid input. | `error` |

GitHub's requirements, checked on 2026-12-04:

| Repository | Dependency review |
|---|---|
| Public | Available once the dependency graph is enabled (on by default for public repositories). |
| Private or internal | Requires GitHub Code Security (or GitHub Advanced Security). It is not available on the GitHub Free organization plan. |

For the repository in which the self-test runs (this `.github` repository), the
dependency graph is not enabled, so the self-test expects `unavailable` on pull
requests. Enabling the dependency graph is a repository setting that a
maintainer has to decide on; this workflow never changes it.

## Quick start

Add `.github/workflows/dependency-review.yml` to the repository:

```yaml
name: Dependency review

on:
  pull_request:

permissions:
  contents: read

jobs:
  dependency-review:
    permissions:
      contents: read
    uses: JSP-IT-Solutions-Group/.github/.github/workflows/dependency-review.yml@dependency-review-v1
    with:
      tooling-ref: dependency-review-v1
```

The same file is offered as an opt-in template under **Actions → New workflow**
in organization repositories (`workflow-templates/dependency-review.yml`). More
examples are in [`dependency-review/examples`](../dependency-review/examples):

- `caller-basic.yml`: the defaults.
- `caller-strict.yml`: a strict policy, also for merge queues.
- `caller-report-only.yml`: summarises the changes but never fails.

> **Pin both refs together.** A reusable workflow cannot see which ref it was
> called with, so the reviewer script is checked out separately using
> `tooling-ref`. Always set `tooling-ref` to the same tag or commit SHA as the
> `uses:` line. For the strongest guarantee, pin both to a full commit SHA.

Use `pull_request` (or `merge_group`). Never call the workflow from
`pull_request_target`: it does not need the elevated token, and the policy tests
in this repository reject it.

## Inputs

| Input | Default | Meaning |
|---|---|---|
| `fail-on-severity` | `high` | Fail when an added dependency has an advisory of this severity or higher: `low`, `moderate`, `high`, `critical`, or `none` to never fail on advisories. |
| `fail-on-scopes` | `runtime` | Comma-separated scopes that `fail-on-severity` applies to: `runtime`, `development`, `unknown`. Advisories in other scopes are still listed. |
| `allow-licenses` | empty | Comma-separated SPDX identifiers. Any other declared license is a violation. Cannot be combined with `deny-licenses`. |
| `deny-licenses` | empty | Comma-separated SPDX identifiers that are violations. Cannot be combined with `allow-licenses`. |
| `fail-on-unknown-license` | `false` | Treat added dependencies without a recognisable SPDX license as violations. Otherwise they are only listed as license findings. |
| `deny-packages` | empty | Comma-separated package URLs that must not be added, such as `pkg:npm/name` (any version) or `pkg:npm/name@1.2.3` (one version). |
| `fail-on-unavailable` | `false` | Fail when dependency review is not available for the repository. Otherwise the result is `skip`. |
| `base-ref`, `head-ref` | empty | Commits to compare. By default they come from the pull request or merge group that triggered the run. |
| `enforce` | `true` | Fail the job when the result is `fail` or `error`. Set `false` to only report. |
| `tooling-ref` | `dependency-review-v1` | Ref of this repository to load the reviewer from. Use the same ref as in `uses:`. |
| `runs-on` | `ubuntu-24.04` | Runner label. The runner needs Python 3.11 or newer and HTTPS access to the GitHub API. |

Invalid input values are reported as an `error` with a configuration message.
Examples are an unknown severity, both license lists set, or a value that is not
an SPDX identifier or a package URL.

### License rules

Licenses are the values GitHub reports for each package, which come from the
package metadata. They are not a legal review. SPDX expressions are evaluated
as follows:

- With `OR`, one acceptable alternative is enough. With `AND`, every part must
  be acceptable.
- The exception after `WITH` is ignored.
- Missing values, `NOASSERTION`, `LicenseRef-*` identifiers and unparsable
  expressions count as **unknown**.
- Licenses are only evaluated for added dependencies. Removed dependencies never
  cause violations.

### Outputs

| Output | Meaning |
|---|---|
| `status` | `available`, `unavailable`, `not-applicable` or `error` |
| `result` | `pass`, `fail`, `skip` or `error` |
| `added`, `vulnerable`, `violations` | Counts of added dependencies, added dependencies with known advisories, and policy violations. Empty unless `status` is `available`. |

## Security model

- **No pull request code.** The workflow reads the dependency diff from GitHub's
  API. It does not check out the pull request, so nothing from a contributor's
  branch can run.
- **Least privilege.** `contents: read` is the only permission, and it is all
  the dependency review API needs. With the default `pull_request` trigger, pull
  requests from forks get a read-only token too.
- **Reviewed references.** The only action used is `actions/checkout`, pinned to
  a full commit SHA. Dependabot proposes updates, and they are reviewed like any
  other change. The reviewer script uses only the Python standard library.
- **No secret exposure.** The token is passed in an environment variable and
  sent only in the `Authorization` header to the GitHub API. It is never
  printed. Workflow inputs reach the script only through environment variables.
- **Untrusted text is escaped.** Package names, versions, licenses and advisory
  summaries come from the pull request's manifests or from advisories. They are
  escaped before they go into the Markdown summary, so they cannot add links,
  HTML, mentions or table cells.

## Limitations

- **The dependency graph decides what is seen.** Only manifests and lock files
  that GitHub's dependency graph supports are reviewed. Dependencies that are
  vendored, downloaded at build time or declared in unsupported files are
  invisible.
- **Advisory data is a snapshot**, as described above.
- **Licenses are declared metadata**, not the result of scanning the code.
- **One diff per run.** Large diffs list at most 150 added dependencies in the
  table. The counts and the policy still cover all of them.
- **Snapshot submissions.** If GitHub reports dependency snapshot warnings, the
  summary says that the comparison may be incomplete. The reviewer does not wait
  for or retry snapshots.
- **Not the official action.** The workflow calls the same API as
  `actions/dependency-review-action`. Its policy options are a deliberate
  subset, so that it produces one readable summary with an explicit
  availability status. It does not show OpenSSF Scorecards or post pull request
  comments, because comments would need write permissions.

## Maintenance

- **Versioning.** Tooling releases are tagged `dependency-review-vMAJOR.MINOR.PATCH`.
  The moving tag `dependency-review-v1` points at the latest 1.x release. Changes
  are recorded in [`dependency-review/CHANGELOG.md`](../dependency-review/CHANGELOG.md),
  and the version is in `dependency-review/VERSION`.
- **Action pins.** Dependabot (`.github/dependabot.yml`) proposes monthly updates
  of the pinned action SHAs. The policy tests require every external action to be
  pinned to a full SHA with a version comment.
- **API changes.** The reviewer depends on the response format of
  `GET /repos/{owner}/{repo}/dependency-graph/compare/{basehead}` (API version
  `2022-11-28`). The unit tests use saved synthetic responses in
  `tests/dependency-review/fixtures`. Update them if GitHub changes the format.
- **Availability rules.** Re-check GitHub's plan requirements when the
  organization's plan changes, and update the table above.
- **Self-test.** `.github/workflows/dependency-review-selftest.yml` runs
  actionlint, the unit and policy tests, synthetic policy scenarios and a live
  call of the reusable workflow on every change to these files.
