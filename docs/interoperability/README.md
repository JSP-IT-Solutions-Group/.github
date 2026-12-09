# JSP-IT application interoperability standard

**Status: Proposed.** Version 0.1.0, 2026-12-09. Nothing in this document is
binding until a maintainer approves it in a reviewed pull request that changes
the status to *Adopted* (see [Approval and changes](#approval-and-changes)).

A lightweight set of conventions that lets JSP-IT applications work together
while each one stays a separate product: its own repository, its own release
cycle, its own database and its own deployment. It describes how an app
publishes an API, names things, signs people in, announces changes, accepts
retried requests, moves its data, speaks Finnish and English, treats
accessibility and protects tenants' data.

The standard is built on what already works: the
[JSP-IT Business Suite integration contract](https://github.com/JSP-IT/jsp-business-suite/blob/main/docs/integration.md)
(contract version 1), which nine JSP-IT apps implement and test today. That
contract is the **existing, tested profile** of this standard. Everything else
here is **recommended for new apps** and for new features of existing apps, and
is adopted one app and one area at a time.

## Contents

- [Principles](#principles)
- [What exists today](#what-exists-today)
- [Requirement levels and conformance](#requirement-levels-and-conformance)
- [1. Independent deployment](#1-independent-deployment)
- [2. Versioned REST APIs and OpenAPI](#2-versioned-rest-apis-and-openapi)
- [3. Identifiers](#3-identifiers)
- [4. Optional OpenID Connect](#4-optional-openid-connect)
- [5. Events and webhooks](#5-events-and-webhooks)
- [6. Idempotency and retries](#6-idempotency-and-retries)
- [7. Data import and export](#7-data-import-and-export)
- [8. Finnish and English](#8-finnish-and-english)
- [9. Accessibility and user interface](#9-accessibility-and-user-interface)
- [10. Security, privacy and tenant isolation](#10-security-privacy-and-tenant-isolation)
- [11. Compatibility tests](#11-compatibility-tests)
- [Files](#files)
- [Approval and changes](#approval-and-changes)
- [Limitations](#limitations)

## Principles

- **Independent first.** Every app is installed, upgraded, backed up and run on its own. Integration is always optional and off until an administrator turns it on.
- **No shared infrastructure is required.** The standard does not require a shared database, a programming language or framework, a central runtime, message broker or API gateway, or any commercial third-party service. Apps talk over HTTPS with documented JSON.
- **Open standards over invention.** OpenAPI 3.1, JSON Schema 2020-12, OpenID Connect, CloudEvents 1.0, Standard Webhooks, RFC 3339 and BCP 47 are used as they are. Where they leave a choice open, this standard makes it once for all apps.
- **Incremental adoption.** An app adopts one area at a time, when a real integration needs it. Existing endpoints keep working; nothing is renamed just to match.
- **Claim only what is tested.** An app states which areas it implements only when its own tests cover them (see [Requirement levels and conformance](#requirement-levels-and-conformance)). Two apps are said to interoperate only when that combination has been tested.

## What exists today

Checked on 2026-12-09 in the public repositories of the [JSP-IT](https://github.com/JSP-IT) account (default branches and latest releases).

| App | Built with | Business Suite contract 1 |
|---|---|---|
| [business-checklists](https://github.com/JSP-IT/business-checklists) | Node.js (Fastify), React | single sign-on, summary, feed, agenda, example data, export and import, task endpoints |
| [meeting-minutes](https://github.com/JSP-IT/meeting-minutes) | Node.js (Fastify), React | single sign-on, summary, feed, agenda, example data, export and import; sends tasks to other apps |
| [office-booking](https://github.com/JSP-IT/office-booking) | .NET (Blazor) | single sign-on, summary, feed, agenda, example data, export and import |
| [contract-reminder](https://github.com/JSP-IT/contract-reminder) | PHP (Laravel) | single sign-on, summary, feed, agenda, example data, export and import |
| [document-expiry-tracker](https://github.com/JSP-IT/document-expiry-tracker) | Go, htmx | single sign-on, summary, feed, agenda, example data, export and import |
| [employee-onboarding](https://github.com/JSP-IT/employee-onboarding) | PHP (Laravel) | single sign-on, summary, feed, agenda, example data, export and import, task endpoints |
| [quotation-calculator](https://github.com/JSP-IT/quotation-calculator) | .NET | single sign-on, summary, feed, agenda, example data, export and import; reads the catalog of Price List Builder |
| [business-calendar](https://github.com/JSP-IT/business-calendar) | browser app with an optional Node.js server | server mode: single sign-on, summary, feed, agenda, example data, export and import; reads the other apps' agendas |
| [price-list-builder](https://github.com/JSP-IT/price-list-builder) | browser app with an optional Node.js server | server mode: single sign-on, summary, feed, agenda, example data, export and import, catalog endpoint |
| [jsp-business-suite](https://github.com/JSP-IT/jsp-business-suite) | Go dashboard, Keycloak, Caddy | runs the nine apps above from their published images; the dashboard calls their endpoints |

The desktop and mobile apps [csv-excel-toolbox](https://github.com/JSP-IT/csv-excel-toolbox), [expense-calculator](https://github.com/JSP-IT/expense-calculator) and [stock-counter](https://github.com/JSP-IT/stock-counter) work offline with files; for them only the import and export, language and accessibility parts apply.

What the portfolio **does not** have yet, and therefore what this standard does not claim works:

- No app publishes an API under `/api/v1` or an OpenAPI document. Their APIs are documented in Markdown (for example [business-checklists' API reference](https://github.com/JSP-IT/business-checklists/blob/main/docs/api.md)).
- No app emits CloudEvents or sends webhooks.
- `Idempotency-Key` is implemented only by the Business Suite task endpoint (`POST /api/suite/tasks`).
- The apps' export and import endpoints are released in each app. The suite dashboard that gathers them into one encrypted package, and the section of the suite contract that describes them, are still under review in the suite repository.
- Apps work with each other only inside the Business Suite, through the contract above, and only in the combinations that the suite tests.

## Requirement levels and conformance

The key words **MUST**, **MUST NOT**, **SHOULD**, **SHOULD NOT** and **MAY** are used as described in [RFC 2119](https://www.rfc-editor.org/rfc/rfc2119) and [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174) when they appear in bold. They apply to an app **for the areas it adopts**; no app is required to adopt an area it does not need.

An app that adopts this standard says so in its README, in an *Interoperability* section that lists:

- the areas it implements (by the numbered headings below) and this standard's version;
- for an API, its OpenAPI document; for events, the event types it emits and their data;
- the tests that cover each area.

The [compatibility checklist](checklist.md) is the list to go through, and to copy into a new repository.

## 1. Independent deployment

These apply to every JSP-IT application, also to apps that never integrate.

- An app **MUST** install, run, upgrade, back up and restore on its own, with its own data store. It **MUST NOT** read or write another app's database, files or queues; apps exchange data only through documented interfaces.
- With every integration setting empty, the app **MUST** work fully, exactly as a standalone product. Integration features that are not configured are hidden, not broken.
- An app **MUST NOT** require a particular programming language, framework, database engine, cloud or hosting provider, or a commercial third-party service from the apps it integrates with.
- Server apps **SHOULD** publish a multi-architecture (`linux/amd64`, `linux/arm64`) container image with OCI labels, as the [Business Suite contract](https://github.com/JSP-IT/jsp-business-suite/blob/main/docs/integration.md#container-image) describes, and **SHOULD** also document how to run without a container.
- Settings come from environment variables; secrets **SHOULD** also be readable from a file (`<NAME>_FILE`). Integration settings keep the names of the Business Suite contract (`OIDC_ISSUER`, `OIDC_CLIENT_ID`, `SUITE_URL` and so on), whatever the app's framework.
- An app **MUST** run at the root of its own host name and keep its own cookies; it **MUST NOT** depend on sharing a host, a cookie or a browser session with another app.
- A failing or missing peer app **MUST NOT** break the app: calls to other apps have short timeouts (the suite uses 5 seconds), run in parallel where there are several, and one failure never hides the others.
- Upgrades **MUST NOT** require upgrading another app at the same time. A new major version of an interface is offered next to the old one for at least one minor release of the app (see [versioning](#versioning-and-deprecation)).

## 2. Versioned REST APIs and OpenAPI

This area applies when an app offers an API to other programs. Browser pages and the app's own front end can use whatever internal API they like.

### Paths and versions

- A public API **MUST** live under `/api/v1/` (`/api/v2/` for the next incompatible version). Existing APIs (`/api/...` and the Business Suite's `/api/suite/...`, which is versioned by its `contract` field) stay as they are.
- Within a major version, changes **MUST** be backwards compatible: new optional fields, new endpoints, new optional parameters, new values only where the documentation says the set is open. Removing or renaming a field, changing its type or meaning, or making something required is a new major version.
- Clients **MUST** ignore response fields they do not know, and servers **SHOULD** ignore request fields they do not know (the Business Suite contract already works this way).

### OpenAPI

- An app with a `/api/v1` API **MUST** describe it in an OpenAPI 3.1 document in its repository and **SHOULD** serve it at `/api/v1/openapi.json`. The document is linted in the app's CI and its examples are validated against its schemas.
- Schemas use JSON Schema 2020-12 (the dialect of OpenAPI 3.1). Shared shapes refer to the schemas in [`schemas/`](schemas/) instead of copying them.
- [`openapi/example.yaml`](openapi/example.yaml) is a complete, linted example for a fictional app.

### Requests and responses

- JSON in UTF-8 (`application/json`), field names in `camelCase`, as in the Business Suite contract.
- Dates are `YYYY-MM-DD`; timestamps are [RFC 3339](https://www.rfc-editor.org/rfc/rfc3339): stored and sent in UTC (`Z`), except where a local time with its offset is the point (for example the suite feed). Time zones are IANA names (`Europe/Helsinki`).
- Money and rates are decimal strings with a dot (`"42.50"`, `"25.5"`), with an ISO 4217 currency code; never binary floating point in transit.
- Lists return `{"items": [...], "nextCursor": "..."}` with `limit` and an opaque `cursor`; `nextCursor` is `null` on the last page. Sorting is stable.
- Errors are JSON as the apps already answer them: `{"error": "<code>", "message": "<text>"}`, with optional `detail` and `issues` ([`error.schema.json`](schemas/error.schema.json)). `error` is a stable snake_case code that is never translated; `message` follows `Accept-Language`.
- Status codes: 400 invalid input, 401 missing or invalid credentials (with `WWW-Authenticate`), 403 no role for this, 404 not found or not visible to the caller, 409 conflict with the current state, 422 an `Idempotency-Key` reused with another body, 429 rate limited (with `Retry-After`), 5xx server failure.
- Responses that contain a person's data carry `Cache-Control: no-store`.
- Authentication for programs is a bearer token (see [OpenID Connect](#4-optional-openid-connect)) or the app's own API credential. Cookie-authenticated requests that change data **MUST** be protected against cross-site request forgery; bearer-token requests need no CSRF check.

### Versioning and deprecation

- A deprecated endpoint or version **SHOULD** send the `Deprecation` header ([RFC 9745](https://www.rfc-editor.org/rfc/rfc9745)) and, once a removal date is set, `Sunset` ([RFC 8594](https://www.rfc-editor.org/rfc/rfc8594)), and the changelog says so.
- An interface version is removed only in a major release of the app, never in a patch release.

## 3. Identifiers

| Identifier | Format | Rules |
|---|---|---|
| App id | `^[a-z][a-z0-9]*(-[a-z0-9]+)*$`, at most 40 characters | The repository name. Also the OpenID Connect client id and the container image name (`ghcr.io/jsp-it/<app id>`), as in the suite. Never changes. |
| Installation id | `^[A-Za-z0-9][A-Za-z0-9-]{0,63}$`; a random UUID is recommended | Created once when an installation is set up, stored with the app's data and never changed. A new installation, also one that imports another installation's export, has a new installation id. |
| Resource id | `^[A-Za-z0-9_.:-]{1,80}$` | Opaque, stable and unique per installation and resource kind; never reused, also after deletion. Clients never parse ids. Export and import keep ids, as the suite contract requires. |
| Event id | UUID ([RFC 9562](https://www.rfc-editor.org/rfc/rfc9562)), lowercase recommended | One per event; the same event delivered again keeps its id. |
| Person | email address, compared without regard to case; within single sign-on the pair `iss` + `sub` | Email links a person across apps and installations (the suite's export and import); `sub` is stored per issuer and never exported. |
| Organization | see below | |

A resource is identified globally by the pair (event `source`, resource id), for example `urn:jsp-it:example-app:5b1f0c0e-8d7a-4f61-9a43-2f0d6c1e9b77` and `rec-1024`. URLs are for people: they change when an installation moves (the suite's import rewrites them), so they **MUST NOT** be used as identities.

**Organizations.** Today every JSP-IT app installation holds the data of one organization, so the installation id also stands for the organization. An app that serves several organizations (tenants) in one installation **MUST** give each one an organization id in the resource id format, and **MUST** include it in its events (`data.organizationId`) and exports (`organization.id`). External identifiers of an organization are a list of `{"scheme", "value"}` pairs; the schemes are `fi-business-id` (Finnish Business ID, *Y-tunnus*, `1234567-1`, check digit verified) and `eu-vat` (EU VAT number). They describe an organization; they are never used as keys, because they can change and some organizations do not have one.

## 4. Optional OpenID Connect

Single sign-on is optional. Without it an app keeps its own accounts, and every feature that does not need another app keeps working.

- An app that supports single sign-on **MUST** do it as the [Business Suite contract](https://github.com/JSP-IT/jsp-business-suite/blob/main/docs/integration.md#sign-in) describes: [OpenID Connect](https://openid.net/specs/openid-connect-core-1_0.html) authorization code flow with PKCE (`S256`, [RFC 7636](https://www.rfc-editor.org/rfc/rfc7636)), `state` and `nonce`, discovery from `OIDC_ISSUER`, ID token validation (signature, `iss`, `aud`, `exp`, `nonce`), linking by `sub` and then by verified email, the same settings names, `AUTH_LOCAL_LOGIN`, and sign-out through the provider.
- It **MUST** work with any standards-conforming OpenID Connect provider. The suite uses Keycloak (open source); a provider-specific detail, such as where the roles are in the token, **SHOULD** be a setting with the suite's value (`resource_access.<client id>.roles`) as the default.
- APIs accept bearer access tokens whose `aud` contains the app's client id, and validate signature, `iss`, `exp` and `aud`. Roles come from the token; a person with no role in the app gets 403.
- Calls between apps use the signed-in person's **own** access token, from the calling app's server, so every app applies its own permissions. Tokens stay on the server, are refreshed before they expire, and are never logged or sent to the browser. There are no shared secrets or all-powerful service accounts between apps. A background integration with no person present **MAY** use the OAuth 2.0 client credentials grant with a client that has only the roles it needs.

## 5. Events and webhooks

Events tell other systems that something changed; webhooks deliver them over HTTPS. An app **MUST** implement these rules exactly when it emits events, so that one receiver works for every JSP-IT app.

### Event envelope

Every event is a [CloudEvents 1.0](https://github.com/cloudevents/spec/blob/v1.0.2/cloudevents/spec.md) event in [JSON structured mode](https://github.com/cloudevents/spec/blob/v1.0.2/cloudevents/formats/json-format.md), sent with `Content-Type: application/cloudevents+json` ([`event.schema.json`](schemas/event.schema.json)):

| Attribute | Value |
|---|---|
| `specversion` | `"1.0"` |
| `id` | a UUID, unique per event |
| `source` | `urn:jsp-it:<app id>:<installation id>` |
| `type` | `fi.jsp-it.<app id>.<entity>.<action>.v1`, for example `fi.jsp-it.example-app.record.created.v1`; the app id equals the one in `source` |
| `time` | when the change happened, RFC 3339 in UTC |
| `subject` | the resource id |
| `datacontenttype` | `application/json` |
| `data` | a JSON object |

```json
{
  "specversion": "1.0",
  "id": "0f8e5c2a-3b4d-4e6f-8a1b-2c3d4e5f6a7b",
  "source": "urn:jsp-it:example-app:5b1f0c0e-8d7a-4f61-9a43-2f0d6c1e9b77",
  "type": "fi.jsp-it.example-app.record.created.v1",
  "time": "2026-12-09T08:30:00Z",
  "subject": "rec-1024",
  "datacontenttype": "application/json",
  "data": { "id": "rec-1024", "name": "Fire safety inspection", "status": "open", "dueDate": "2027-01-15" }
}
```

- `entity` and `action` are lowercase words joined with hyphens (`action-item`, `status-changed`). Common actions are `created`, `updated`, `deleted` and domain words such as `completed` or `renewed`.
- The suffix `.v1` is the major version of the event's `data`. An incompatible change to `data` is a new type (`.v2`), sent next to the old one until receivers have moved.
- `data` holds the resource as the app's API returns it, or a documented subset; a `deleted` event holds only `{"id": ...}`. It contains no secrets, and personal data only as far as a receiver needs it (prefer ids to names and email addresses). Each event type and its `data` are documented in the app's README or OpenAPI `webhooks`.
- CloudEvents extension attributes **MAY** be added; receivers ignore the ones they do not know.
- Events are delivered at least once and in no guaranteed order. Receivers deduplicate and, when order matters, compare `time` or fetch the resource's current state.

Examples: [`event.record-created.json`](examples/event.record-created.json), [`event.record-deleted.json`](examples/event.record-deleted.json).

### Webhook delivery

Delivery follows [Standard Webhooks](https://github.com/standard-webhooks/standard-webhooks/blob/main/spec/standard-webhooks.md) with symmetric signatures:

- **Off by default.** No event leaves the app until an administrator adds an endpoint and chooses its event types.
- **HTTPS only.** Endpoint URLs **MUST** use `https`; redirects are not followed.
- **Headers:** `webhook-id` (the message id, the same on every retry), `webhook-timestamp` (seconds since the Unix epoch, of this attempt) and `webhook-signature`.
- **Signature:** `v1,<base64 of HMAC-SHA256 over "<webhook-id>.<webhook-timestamp>.<body>">`, computed over the exact bytes of the body that is sent. The key is a **per-endpoint secret** of 24 to 64 random bytes, shown to the administrator once as `whsec_` followed by its base64. While a secret is being rotated, the header holds both signatures separated by a space.
- **Timeout:** 10 seconds per attempt.
- **Retries:** a 2xx response is delivered. A 5xx response or a timeout (including a connection failure) is retried with exponential backoff and random jitter for about 24 hours, with the same `webhook-id`; for example after about 5 s, 1 min, 5 min, 30 min, 2 h, 6 h and 15 h, each ±20 %. Other responses are not retried; an app **MAY** turn off an endpoint that answers `410 Gone`.
- **Delivery log:** every attempt is logged per endpoint (time, event type, `webhook-id`, response status or error, duration), visible to administrators, without the secret and kept for a limited time (for example 30 days).
- **Receivers** verify the signature with a constant-time comparison, reject a `webhook-timestamp` more than 5 minutes from their clock, deduplicate on `webhook-id`, answer 2xx quickly and do the work afterwards.

The [signature test vectors](test-vectors/webhook-signatures.json) give exact inputs and results for signing and verification; they match the Standard Webhooks reference library. The [OpenAPI example](openapi/example.yaml) documents a webhook with OpenAPI's `webhooks`.

## 6. Idempotency and retries

- A `POST` (or other non-idempotent request) that a client may retry **MUST** accept the `Idempotency-Key` header, as the Business Suite task endpoint already does: a value matching `^[A-Za-z0-9_.:-]{1,80}$`, scoped to the caller (person or client) and the endpoint.
- A repeated key with the same body returns the result of the first request without doing the work again; the suite answers the repeat with 200 instead of 201, and new APIs do the same. The same key with a different body answers 422 `idempotency_key_reused`; a key whose first request is still running answers 409 `idempotency_key_in_use`.
- Keys are kept for at least 24 hours, which covers the webhook retry window. Keys derived from the source make retries safe across restarts, for example `meeting-minutes:action:<action id>:<app>` in the suite.
- `GET`, `PUT` and `DELETE` are idempotent by definition and need no key. Deleting something already gone answers 404; the result for the client is the same.
- Clients retry only idempotent requests or requests with an `Idempotency-Key`, on timeouts, connection failures, 429 and 5xx, with exponential backoff, jitter and a limit, honouring `Retry-After`. They never retry 400, 401, 403, 404, 409 or 422 unchanged.
- See also the IETF draft [The Idempotency-Key HTTP Header Field](https://datatracker.ietf.org/doc/draft-ietf-httpapi-idempotency-key-header/); where it differs, this section is what JSP-IT apps do.

## 7. Data import and export

Every app **MUST** let an administrator take all of the organization's data out in a documented, machine-readable form, and **SHOULD** let them import it into an empty installation. This is how an organization moves between installations or hosting without lock-in.

### Versioned JSON documents

A complete export is one JSON document with a versioned envelope ([`export-document.schema.json`](schemas/export-document.schema.json)):

```json
{
  "format": "example-app-export",
  "formatVersion": 1,
  "app": "example-app",
  "appVersion": "1.4.0",
  "exportedAt": "2026-12-09T10:15:00Z",
  "users": [ { "ref": "u-17", "email": "maija@example.com", "name": "Maija Virtanen", "active": true, "prefs": {} } ],
  "data": { "records": [] },
  "counts": { "records": 0 }
}
```

- `format` names the format and starts with the app id; `formatVersion` is an integer that starts at 1 and grows only with an incompatible change. Readers refuse a newer `formatVersion` than they know and keep reading older ones.
- The Business Suite's per-app export (`<app id>-suite-export`, [`suite-app-export.schema.json`](schemas/suite-app-export.schema.json)) and its whole-suite package (`jsp-it-business-suite-export`) are profiles of this envelope, and a new app's export **SHOULD** follow the suite's rules: records keep their ids; people are listed in `users` and referred to by `ref`; the same data gives the same document apart from `exportedAt`; import is all or nothing, checks everything before writing anything, matches people by email and refuses an installation that is not empty.
- An export **MUST NOT** contain passwords or their hashes, sessions, single sign-on subjects, API keys, webhook secrets or other credentials, nor example data.
- The backups of Business Calendar and Price List Builder (`business-calendar-backup`, `price-list-builder-backup`) carry their version in a field named `version`. They keep it; new formats use `formatVersion`.
- An export contains personal data. Apps send it only to administrators, over HTTPS, with `Cache-Control: no-store`; the suite encrypts its package with [age](https://age-encryption.org) to a passphrase, and a tool that stores or sends exports **SHOULD** encrypt them too.

### Files for people

- **CSV** for spreadsheets: UTF-8 with a byte order mark so that Excel detects it, a header row, [RFC 4180](https://www.rfc-editor.org/rfc/rfc4180) quoting. In Finnish, semicolons as separators and decimal commas; in English, commas and decimal points, as the existing apps do. Ids and codes are exported as they are, never translated.
- **iCalendar** ([RFC 5545](https://www.rfc-editor.org/rfc/rfc5545)) for dates and events, with stable `UID`s built from the resource id.
- **PDF** is for reading and printing, never the only way to get data out.

## 8. Finnish and English

- Every user-facing app **MUST** be complete in Finnish and English: every page, message, email, PDF and CSV heading. A missing translation is a bug; tests compare the keys of the two languages.
- Language tags are BCP 47 primary subtags: `fi` and `en`. A person's choice is stored with their account (`locale`) and wins over the browser's `Accept-Language`; the installation has a default language. APIs choose the language of labels and messages from `Accept-Language`.
- Codes, ids, event types, field names and enum values are language-neutral and never translated; translated text appears only in fields meant for people (`label`, `title`, `message`).
- Dates, times, numbers and currency are formatted with the platform's locale support (CLDR), not by hand. Finnish: `9.12.2026`, `klo 10.00`, `1 234,50 €`, weeks start on Monday. Data in APIs, events and exports stays in the neutral formats of [section 2](#requests-and-responses).
- Times are shown in the installation's or the person's IANA time zone (default `Europe/Helsinki`) and stored in UTC.
- Lists sort by the language's collation, so that Å, Ä and Ö come after Z in Finnish.
- The HTML `lang` attribute follows the language of the page, so that screen readers pronounce it correctly.

## 9. Accessibility and user interface

The target is [WCAG 2.2](https://www.w3.org/TR/WCAG22/) level AA. This is a design and test target, not a claim of audited conformance; an app states its own status in its README.

- Semantic HTML first; every form control has a visible label, hints and errors are linked to their field, and errors are announced.
- Everything works with a keyboard alone, in a logical order, with a visible focus indicator and no keyboard traps; a skip link leads to the main content.
- Status and meaning are never shown by colour alone: text or an icon with a text alternative accompanies colour.
- Text and controls meet AA contrast in both light and dark themes; pages reflow at 320 CSS pixels and work at 200 % zoom; motion respects `prefers-reduced-motion`.
- Link texts name their destination; a link that opens a new tab says so.
- Tests check labels, roles and keyboard operation of the shared components, and an automated accessibility check runs on the main pages where the stack allows it.

Common UI conventions, so that the apps feel like one family without sharing code:

- With `SUITE_URL` set, the app shows a link back to the dashboard; the sign-in button names the provider (`OIDC_PROVIDER_NAME`).
- A person without access sees a translated explanation ("You do not have access to this app. Ask your administrator.") with status 403, never an empty page.
- Dates, numbers and terms use the same words in every app; destructive actions ask for confirmation and say what will be lost.

## 10. Security, privacy and tenant isolation

- **Tenant isolation.** Each installation's data belongs to one organization (see [Identifiers](#3-identifiers)). An app that holds several organizations **MUST** take the organization from the authenticated caller, never from a request field; **MUST** scope every query, export, event, webhook endpoint, file and cache to it; and **MUST** answer 404 for another organization's resources. Tests cover reading, changing, listing, exporting and receiving events across organizations.
- **Least privilege.** Authorization is checked on the server for every request, from the caller's role in this app. An app never trusts another app's answer for its own permissions.
- **Untrusted input.** Answers from other apps, webhook bodies and imported documents are untrusted: check types, lengths and references; escape text; link only `http` and `https` addresses.
- **Outbound requests.** Webhook endpoints and other configured addresses **SHOULD** be checked against server-side request forgery: no loopback, link-local or cloud metadata addresses, and private networks only when an administrator allows them.
- **Secrets.** Client secrets, webhook secrets and keys come from settings or files, are stored only where needed (webhook secrets so that the app can sign), are never logged, exported or sent to the browser, and can be rotated.
- **Transport.** HTTPS in production, `Secure`, `HttpOnly` and `SameSite` cookies, and the security headers the apps already set.
- **Privacy.** Collect and send only the personal data a feature needs; events prefer ids to names and addresses; delivery logs and other logs have a retention period; example data uses addresses under `demo.invalid` that can never sign in. An app sends nothing to third parties (telemetry, analytics, fonts from a CDN) unless an administrator turns it on.
- **Supply chain and disclosure.** Each repository has a `SECURITY.md` for private vulnerability reports, pinned dependencies with license checks, and CI. This organization's opt-in [dependency review](../dependency-review.md) and [release readiness](../release-readiness.md) workflows can help.

## 11. Compatibility tests

This directory contains material that any app can use in its own tests, whatever its language:

- **JSON Schemas** ([`schemas/`](schemas/)) for the event envelope, errors, the export envelope, and informative schemas of the Business Suite contract's summary, feed, agenda, task request and app export. The suite contract text is normative where it and a schema differ.
- **Examples** ([`examples/`](examples/)): each `<schema>.<variant>.json` is valid against `schemas/<schema>.schema.json`, and each file in [`examples/invalid/`](examples/invalid/) must be rejected (by the schema, or by a rule that a schema cannot express, such as the app id in `source` and `type` agreeing or the Business ID check digit).
- **Webhook signature test vectors** ([`test-vectors/webhook-signatures.json`](test-vectors/webhook-signatures.json)) for signing, verification, secret rotation, tampering and timestamps.
- **An OpenAPI example** ([`openapi/example.yaml`](openapi/example.yaml)) whose examples are all checked against its schemas.

The [CI workflow](../../.github/workflows/interoperability-docs.yml) of this repository validates all of it on every change: every example against its schema with JSON Schema 2020-12, every invalid example is rejected, the signature vectors reproduce, the OpenAPI example passes [vacuum](https://github.com/daveshanley/vacuum)'s recommended OpenAPI rules ([ruleset](../../tests/interoperability/vacuum-ruleset.yaml)), and relative links and anchors in these documents resolve. External links are checked with [lychee](https://github.com/lycheeverse/lychee) on every change and weekly; hosts that rate-limit the check are skipped rather than failed.

Run the same checks locally:

```sh
python3 -m venv .venv
.venv/bin/pip install --require-hashes -r tests/interoperability/requirements.txt
.venv/bin/python -I -m unittest discover -s tests/interoperability -v
```

An app that adopts an area adds tests of its own, at least:

- **API:** the OpenAPI document is linted and its examples validated; responses of the running app validate against it; unknown request fields are ignored.
- **Events and webhooks:** every emitted event validates against [`event.schema.json`](schemas/event.schema.json) and the type's `data` schema; the app signs the test vectors' inputs to the same signatures; retries keep `webhook-id`; 4xx is not retried; nothing is sent while no endpoint is enabled; secrets never appear in logs or exports.
- **Idempotency:** a repeated key returns the first result once; a different body with the same key gives 422; concurrent requests with one key create one resource.
- **Export and import:** a round trip (export, import into an empty installation, export again) gives the same document apart from `exportedAt`; a newer `formatVersion` is refused; nothing is written on an invalid document.
- **Single sign-on:** the tests of the [Business Suite contract](https://github.com/JSP-IT/jsp-business-suite/blob/main/docs/integration.md#testing), with a test key set and no network.
- **Tenant isolation** (multi-organization apps): every endpoint, export and event is checked with two organizations.
- **Languages and accessibility:** translation key parity; labelled controls and keyboard operation of the main views.

Two apps are said to be compatible only after a test has run them together, as the suite's end-to-end check does for its apps.

## Files

| Path | Content |
|---|---|
| [`README.md`](README.md) | This standard |
| [`checklist.md`](checklist.md) | Compatibility checklist for JSP-IT application repositories |
| [`schemas/`](schemas/) | JSON Schemas (2020-12); [`common.schema.json`](schemas/common.schema.json) holds the shared identifier formats |
| [`examples/`](examples/) | Valid examples, and [`examples/invalid/`](examples/invalid/) for documents that must be rejected |
| [`openapi/example.yaml`](openapi/example.yaml) | OpenAPI 3.1 example contract of a fictional app |
| [`test-vectors/webhook-signatures.json`](test-vectors/webhook-signatures.json) | Webhook signing and verification test vectors |
| [`../../tests/interoperability/`](../../tests/interoperability/) | The checks that CI runs, their pinned packages and the lint and link-check settings |

## Approval and changes

- **Status values:** *Proposed* (this version: open for review, not binding), *Adopted* (approved; new JSP-IT apps follow it), *Superseded*.
- **Approval** needs a human maintainer's review and approval of a pull request in this repository that changes the status line at the top. Automated checks passing is not approval. Merging does not change any app; each app adopts the standard in its own reviewed pull requests.
- **Changes** go through pull requests with the CI checks passing. The standard uses semantic versioning: a change that would make a conforming app non-conforming is a new major version, and existing apps get time to move.
- **Rules that must not drift:** the event envelope, the webhook delivery rules, `Idempotency-Key`, `/api/v1` with OpenAPI 3.1 and the `{format, formatVersion}` export envelope are what lets one client or receiver work with every JSP-IT app. Change them only in a new major version.
- **Owner:** JSP-IT Solutions Group maintainers; review ownership is set in [`.github/CODEOWNERS`](../../.github/CODEOWNERS).

## Limitations

- The standard describes conventions; it is not a certification. Passing these checks shows that documents have the right shape, not that two apps work together.
- The schemas of the Business Suite contract are derived from its text and the apps' behaviour, and are informative.
- Only the Business Suite contract has been tested across apps. The API, event, webhook and idempotency rules for new APIs have no implementation in a released JSP-IT app yet; the first implementations may show that a rule needs to change before the standard is adopted.
- Accessibility targets are not an audit result, and the standard says nothing about legal compliance of any app.
