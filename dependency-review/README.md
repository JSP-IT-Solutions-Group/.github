# Dependency review tooling

The reviewer behind the reusable [dependency review workflow](../docs/dependency-review.md).

- `dependency_review.py`: calls GitHub's dependency review API, applies the policy and writes the job summary and outputs. Python standard library only.
- `examples/`: caller workflows (basic, strict, report-only).
- `VERSION`, `CHANGELOG.md`: release history; tags are `dependency-review-vX.Y.Z`.

Run the tests with `python3 -I -m unittest discover -s tests/dependency-review -v`. To try the reviewer on a saved API response without calling GitHub, run `python3 dependency-review/dependency_review.py --changes-file tests/dependency-review/fixtures/risky.json`.
