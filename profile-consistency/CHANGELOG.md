# Changelog

Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow
[Semantic Versioning](https://semver.org/). Tags: `profile-consistency-vX.Y.Z`.

## [Unreleased]

## [1.10.0] - 2026-12-08

### Added

- A group's `summary` may have paragraphs: a blank line in it starts a new
  paragraph, so a longer introduction is not one block of text. Other line
  breaks and spaces are still normalized.

### Fixed

- A hyphen in a project name no longer breaks the name onto two lines in the
  project tables, for example "JSP-" and "IT Business Suite": the name gets a
  non-breaking hyphen (`&#8209;`), as its spaces already get non-breaking
  spaces.

## [1.9.0] - 2026-12-08

### Added

- The groups file of the `grouped` format may give display names:
  `"names": {"jsp-business-suite": "JSP-IT Business Suite"}`, keyed by
  repository name (case ignored). A name replaces the one derived from the
  repository name, also for projects in development, and is escaped like the
  rest of the block. Without `names` the output is the same as before.

### Changed

- A group's `summary` may be up to 1000 characters (titles stay at 300), so a
  group can introduce a larger whole, such as a suite of apps, more fully.

## [1.8.0] - 2026-12-06

### Added

- Groups in the `grouped` format can match repositories by GitHub topic:
  `"topics": ["jsp-it-software"]` lists every released repository with one of
  the topics that no group names explicitly, so new repositories join the group
  as soon as they get the topic. A repository named in a group stays there; with
  several matching topic groups the first one in the file wins, and a project is
  listed once. A group needs `repositories`, `topics` or both; each topic may
  appear in one group only.

### Unchanged

- Groups files without `topics` give exactly the same output as before. The
  groups file schema version stays 1.

## [1.7.1] - 2026-12-04

### Changed

- The `grouped` format uses the same table layout as `table`: `| Project |
  Description | Details |`, where Details holds the language above a
  latest-release badge, so grouped and ungrouped profiles look alike. The
  `Purpose` and `Release` columns and the release tag link are gone.

## [1.7.0] - 2026-12-04

### Added

- `sync_projects.py` `grouped` format with `--groups FILE` (workflow input
  `projects-groups`): one table per use-case group from a reviewed JSON file in
  the profile repository, with each project's purpose (its About text) and a
  link to its latest release tag. Released projects that no group names are
  listed under "Other published projects", so nothing is dropped.
- In the `grouped` format, public licensed repositories without a published
  release are listed separately under "In development", so released projects
  and planned work are never mixed. Forks and archived repositories are still
  never listed, and the block says so.
- The sync summary reports repositories that the groups file names but that are
  not listed (not public, unlicensed, excluded or renamed).

### Unchanged

- The `list` and `table` formats, their selection rules and their output.

## [1.6.0] - 2026-11-30

### Changed

- `sync_projects.py` `table` format: project names no longer wrap (their
  spaces become non-breaking), and the Language and Release columns are
  merged into one Details column with the language above the release badge.
  The project name gets about twice the width and the description keeps its
  width. The columns are now Project, Description and Details.

## [1.5.0] - 2026-11-28

### Changed

- `sync_projects.py` `table` format: the Stars column is removed so the
  project name and description get more width. The columns are now
  Project, Description, Language and Release.

## [1.4.0] - 2026-11-28

### Added

- `sync_projects.py`: generates the list of published open-source projects
  between `github-projects` markers from an account's public GitHub
  repositories that are not forks, archived or templates and have a licence
  and a published release. Names come from the repository name and
  descriptions from the About text; sorted by name; `list` and `table`
  formats. Private repositories are filtered out twice and never queried for
  releases.
- Sync workflow inputs `projects-owner`, `projects-format`,
  `projects-exclude` and `catalogue` (to sync only projects), and a `branch`
  output so callers can start required checks on the sync pull request.
- Example caller that starts a required check workflow on the sync branch.

### Changed

- The sync workflow combines catalogue and project changes into one pull
  request and is named "Profile sync". Callers keep the same permissions.

## [1.3.0] - 2026-11-28

### Added

- Read the website's machine-readable `/catalogue.json` (schema version 1)
  first, in both the check and the sync. Unknown fields are ignored;
  `count` vs products, undefined groups, duplicate ids and the language are
  verified.
- Catalogue sources are `|`-separated fallback lists. The defaults are
  `/catalogue.json`, then the HTML overview page; using a fallback is a
  warning that names the reason.

### Changed

- Default `catalogue-en-url`, `catalogue-fi-url` (check) and `catalogue-url`
  (sync) now list `/catalogue.json` first. The generated profile list is
  unchanged: product links come from the JSON, group links from the
  overview page (`--site-url`).

## [1.2.0] - 2026-11-28

### Added

- Retries when the catalogue data is unavailable (for example the site's bot
  protection page): new `attempts` (default 4) and `retry-delay-seconds`
  (default 90) inputs in both reusable workflows. Only the final attempt is
  reported; discrepancies and profile errors are never retried.

### Changed

- The consistency check job timeout is 30 minutes (was 15) to fit the retries.

## [1.1.0] - 2026-11-28

### Added

- `sync_profile.py`: updates the counts in a profile README and writes a
  generated list of all solutions, grouped by solution group, with direct links
  to the English product pages, between `jsp-catalogue` markers.
- Reusable workflow `profile-consistency-sync.yml`: opens or updates one pull
  request with the sync result, and closes it when it is no longer needed.
  Never pushes to the default branch and never merges.
- Consistency check: new "Profile list" check that the generated list matches
  the catalogue. Counts and links inside the generated list are not checked
  separately.

## [1.0.0] - 2026-11-27

### Added

- Read-only checker comparing profile READMEs with the EN and FI catalogues
  using the pages' structured JSON data, with card and counter cross-checks.
- Language parity (counts, product ids, groups), profile count and link checks.
- Distinct "data unavailable" outcome (exit code 3) that is never reported as a
  discrepancy.
- Reusable workflow, weekly scheduled check, synthetic fixtures and tests.

[Unreleased]: https://github.com/JSP-IT-Solutions-Group/.github/compare/profile-consistency-v1.10.0...main
[1.10.0]: https://github.com/JSP-IT-Solutions-Group/.github/compare/profile-consistency-v1.9.0...profile-consistency-v1.10.0
[1.9.0]: https://github.com/JSP-IT-Solutions-Group/.github/compare/profile-consistency-v1.8.0...profile-consistency-v1.9.0
[1.8.0]: https://github.com/JSP-IT-Solutions-Group/.github/compare/profile-consistency-v1.7.1...profile-consistency-v1.8.0
[1.5.0]: https://github.com/JSP-IT-Solutions-Group/.github/compare/profile-consistency-v1.4.0...profile-consistency-v1.5.0
[1.4.0]: https://github.com/JSP-IT-Solutions-Group/.github/compare/profile-consistency-v1.3.0...profile-consistency-v1.4.0
[1.3.0]: https://github.com/JSP-IT-Solutions-Group/.github/compare/profile-consistency-v1.2.0...profile-consistency-v1.3.0
[1.2.0]: https://github.com/JSP-IT-Solutions-Group/.github/compare/profile-consistency-v1.1.0...profile-consistency-v1.2.0
[1.1.0]: https://github.com/JSP-IT-Solutions-Group/.github/compare/profile-consistency-v1.0.0...profile-consistency-v1.1.0
[1.0.0]: https://github.com/JSP-IT-Solutions-Group/.github/tree/profile-consistency-v1.0.0
