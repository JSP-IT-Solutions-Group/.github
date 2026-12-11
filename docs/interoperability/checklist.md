# Compatibility checklist for JSP-IT application repositories

**Status: Adopted**, with the [JSP-IT application interoperability standard](README.md) 1.0.0.

Copy this list into a new JSP-IT application repository (for example into an
issue or the pull request that adds the *Interoperability* section of the
README) and tick what the app does **and tests**. Leave an area out when the
app does not need it; adoption is incremental. Each item links to the section
of the standard that explains it.

## Every app

- [ ] Installs, runs, upgrades, backs up and restores on its own, with its own data store; reads no other app's database or files ([1](README.md#1-independent-deployment)).
- [ ] Works fully with every integration setting empty; unconfigured integrations are hidden ([1](README.md#1-independent-deployment)).
- [ ] Requires no particular language, framework, database, cloud or commercial service from the apps it integrates with ([1](README.md#1-independent-deployment)).
- [ ] The repository name is the app id: lowercase words joined with hyphens, at most 40 characters ([3](README.md#3-identifiers)).
- [ ] Complete in Finnish and English, with tests that compare translation keys; codes and ids are never translated ([8](README.md#8-finnish-and-english)).
- [ ] Dates, numbers and currency are formatted with the platform's locale support; data in files and APIs uses neutral formats ([8](README.md#8-finnish-and-english)).
- [ ] Targets WCAG 2.2 AA: labelled controls, keyboard operation, visible focus, no meaning by colour alone, contrast in every theme; the README states the app's accessibility status ([9](README.md#9-accessibility-and-user-interface)).
- [ ] An administrator can export all of the organization's data as a versioned JSON document with `format` and `formatVersion`, without credentials ([7](README.md#7-data-import-and-export)).
- [ ] CSV files are UTF-8 with a byte order mark, with the separators of the chosen language ([7](README.md#files-for-people)).
- [ ] Sends nothing to third parties unless an administrator turns it on; collects only the personal data it needs ([10](README.md#10-security-privacy-and-tenant-isolation)).
- [ ] Has `SECURITY.md`, pinned dependencies with license checks, and CI that runs the tests from a clean checkout ([10](README.md#10-security-privacy-and-tenant-isolation)).
- [ ] The README has an *Interoperability* section that lists the adopted areas, the standard's version and the tests ([conformance](README.md#requirement-levels-and-conformance)).

## Server apps

- [ ] Runs at the root of its own host name with its own cookies ([1](README.md#1-independent-deployment)).
- [ ] Publishes a multi-architecture container image with OCI labels, and documents running without a container ([1](README.md#1-independent-deployment)).
- [ ] Reads secrets also from files (`<NAME>_FILE`) ([1](README.md#1-independent-deployment)).
- [ ] Calls to other apps have short timeouts and fail one at a time ([1](README.md#1-independent-deployment)).
- [ ] Imports an export into an empty installation, all or nothing, refuses a newer `formatVersion`, and a round trip gives the same document apart from `exportedAt` ([7](README.md#versioned-json-documents)).
- [ ] An installation id is created once at setup and kept ([3](README.md#3-identifiers)).

## If the app offers an API to other programs

- [ ] Under `/api/v1/`, described in an OpenAPI 3.1 document that is linted in CI, and served at `/api/v1/openapi.json` ([2](README.md#openapi)).
- [ ] The OpenAPI examples validate against their schemas, and responses of the running app validate against the document ([11](README.md#11-compatibility-tests)).
- [ ] JSON in camelCase; RFC 3339 timestamps in UTC; decimal strings for money; cursor pagination ([2](README.md#requests-and-responses)).
- [ ] Errors carry `error` (a code from the standard's list or a documented own code) and a translated `message`, as `application/json` or as members of `application/problem+json`, with the status codes of the standard ([2](README.md#requests-and-responses)).
- [ ] Resources changed concurrently carry `version`, send `ETag`, accept `If-Match` and answer 412 `version_mismatch` ([2](README.md#concurrent-changes)).
- [ ] Unknown request fields are ignored; changes within `v1` are backwards compatible ([2](README.md#paths-and-versions)).
- [ ] Deprecations send `Deprecation` and `Sunset` and appear in the changelog ([2](README.md#versioning-and-deprecation)).
- [ ] `POST` requests that may be retried accept `Idempotency-Key`, scoped to the caller with a method, path and body fingerprint: a repeat returns the first result with `Idempotent-Replayed: true`, another request gives 422, a running request 409 (or waits and replays); 5xx is not stored; keys are kept for 24 hours ([6](README.md#6-idempotency-and-retries)).
- [ ] Responses with a person's data carry `Cache-Control: no-store`; cookie-authenticated changes are protected against CSRF ([2](README.md#requests-and-responses)).

## If the app supports single sign-on

- [ ] Implements sign-in, linking, roles, sign-out and the settings names of the Business Suite contract, with its tests ([4](README.md#4-optional-openid-connect)).
- [ ] Works with any OpenID Connect provider; provider-specific details are settings or documented ([4](README.md#4-optional-openid-connect)).
- [ ] Without `OIDC_ISSUER` the app behaves exactly as before ([4](README.md#4-optional-openid-connect)).
- [ ] Calls to other apps use the person's own access token from the server; tokens are never logged or sent to the browser ([4](README.md#4-optional-openid-connect)).

## If the app joins JSP-IT Business Suite

- [ ] Implements the [integration contract](https://github.com/JSP-IT/jsp-business-suite/blob/main/docs/integration.md) and its testing list: summary, and where they apply the feed, agenda, example data, export and import, catalog and task endpoints.
- [ ] Its suite responses validate against the informative schemas in [`schemas/`](schemas/) (`suite-*.schema.json`).
- [ ] The suite's end-to-end check passes with the app in it.

## If the app emits events or webhooks

- [ ] Every event is CloudEvents 1.0 JSON with `source` `urn:jsp-it:<app id>:<installation id>`, `type` `fi.jsp-it.<app id>.<entity>.<action>.v1`, a UUID `id`, `time` in UTC, the resource id as `subject` and `datacontenttype` `application/json`, and validates against [`event.schema.json`](schemas/event.schema.json) ([5](README.md#event-envelope)).
- [ ] Each event type and its `data` are documented, with a JSON Schema per type; `data` holds no secrets and as little personal data as possible ([5](README.md#event-envelope)).
- [ ] Events are stored in the same transaction as the change (outbox) ([5](README.md#event-envelope)).
- [ ] Webhooks are off by default and HTTPS only, also for local addresses; each endpoint has its own secret and chosen event types; a test event can be sent ([5](README.md#webhook-delivery)).
- [ ] Deliveries carry `webhook-id` (the event id), `webhook-timestamp` and `webhook-signature` (`v1,` HMAC-SHA256), and the app reproduces the [test vectors](test-vectors/webhook-signatures.json) ([5](README.md#webhook-delivery)).
- [ ] 10-second timeout; 5xx and timeouts (and optionally 408 and 429) are retried with exponential backoff and jitter for about 24 hours with the same `webhook-id`; other responses are not retried ([5](README.md#webhook-delivery)).
- [ ] Each delivery is in a log that administrators can see, with its attempts and last result, without secrets and with a retention period ([5](README.md#webhook-delivery)).
- [ ] Outbound addresses are checked against server-side request forgery when connecting, after name resolution; private networks only with a setting ([10](README.md#10-security-privacy-and-tenant-isolation)).
- [ ] Webhook secrets are encrypted at rest ([10](README.md#10-security-privacy-and-tenant-isolation)).

## If the app holds several organizations

- [ ] The organization comes from the authenticated caller, never from the request ([10](README.md#10-security-privacy-and-tenant-isolation)).
- [ ] Every query, export, event, webhook endpoint, file and cache is scoped to the organization; another organization's resources answer 404 ([10](README.md#10-security-privacy-and-tenant-isolation)).
- [ ] Events and exports carry the organization id ([3](README.md#3-identifiers)).
- [ ] Tests check every endpoint, export and event with two organizations ([11](README.md#11-compatibility-tests)).

## Before claiming compatibility

- [ ] Every ticked item is covered by a test that runs in CI.
- [ ] Any statement that the app works with another app names the combination and the test that ran them together ([principles](README.md#principles)).
