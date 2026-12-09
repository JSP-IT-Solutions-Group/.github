"""Compatibility tests for the JSP-IT application interoperability standard.

They check the published material in docs/interoperability, offline:

- every schema is a valid JSON Schema 2020-12 document;
- every example in examples/ is valid against the schema its name points to
  (examples/<schema>.<variant>.json -> schemas/<schema>.schema.json), and
  passes the rules that a schema cannot express;
- every example in examples/invalid/ is rejected;
- the webhook signature test vectors reproduce and verify as documented;
- the OpenAPI example follows the standard's API conventions, and every example
  in it is valid against its schema;
- the CI workflow of the standard keeps this repository's workflow policy.

Run: python3 -I -m unittest discover -s tests/interoperability -v
(needs the packages in tests/interoperability/requirements.txt).
"""

from __future__ import annotations

import base64
import binascii
import datetime as dt
import hashlib
import hmac
import json
import re
import unittest
from pathlib import Path
from typing import Any, Iterator

import yaml
from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

REPO = Path(__file__).resolve().parents[2]
ROOT = REPO / "docs" / "interoperability"
SCHEMAS = ROOT / "schemas"
EXAMPLES = ROOT / "examples"
INVALID = EXAMPLES / "invalid"
OPENAPI = ROOT / "openapi" / "example.yaml"
VECTORS = ROOT / "test-vectors" / "webhook-signatures.json"
WORKFLOW = REPO / ".github" / "workflows" / "interoperability-docs.yml"

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
DATE_TIME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,9})?(Z|[+-]\d{2}:\d{2})$")
UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
SIGNATURE_RE = re.compile(r"^v1,[A-Za-z0-9+/]{43}=$")
MAX_AGENDA_DAYS = 92


# --- Formats -----------------------------------------------------------------
# jsonschema checks "date-time" and "uri" only with optional packages, and its
# "date" accepts more than RFC 3339. These checks need nothing extra.

FORMATS = FormatChecker(formats=("email", "uuid"))


@FORMATS.checks("date", raises=ValueError)
def _is_date(value: object) -> bool:
    if not isinstance(value, str):
        return True
    if not DATE_RE.match(value):
        return False
    dt.date.fromisoformat(value)
    return True


@FORMATS.checks("date-time", raises=ValueError)
def _is_date_time(value: object) -> bool:
    if not isinstance(value, str):
        return True
    if not DATE_TIME_RE.match(value):
        return False
    dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    return True


@FORMATS.checks("uri")
def _is_uri(value: object) -> bool:
    if not isinstance(value, str):
        return True
    return bool(re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:[^\s]+$", value))


# --- Loading -----------------------------------------------------------------

def load_json(path: Path) -> Any:
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def build_registry() -> Registry:
    """Schemas and the OpenAPI document, by file URI, so that relative $refs resolve offline."""
    resources = [(p.as_uri(), Resource(contents=load_json(p), specification=DRAFT202012))
                 for p in sorted(SCHEMAS.glob("*.schema.json"))]
    with OPENAPI.open(encoding="utf-8") as handle:
        openapi = yaml.safe_load(handle)
    resources.append((OPENAPI.as_uri(), Resource(contents=openapi, specification=DRAFT202012)))
    return Registry().with_resources(resources)


REGISTRY = build_registry()


def validator_for_uri(uri: str) -> Draft202012Validator:
    return Draft202012Validator({"$ref": uri}, registry=REGISTRY, format_checker=FORMATS)


def schema_name(example: Path) -> str:
    return example.name.split(".", 1)[0]


def schema_path(name: str) -> Path:
    return SCHEMAS / f"{name}.schema.json"


# --- Rules that a JSON Schema cannot express ----------------------------------

def business_id_ok(value: str) -> bool:
    """Finnish Business ID (Y-tunnus) check digit."""
    match = re.match(r"^(\d{7})-(\d)$", value)
    if not match:
        return False
    total = sum(int(d) * w for d, w in zip(match.group(1), (7, 9, 10, 5, 8, 4, 2)))
    remainder = total % 11
    if remainder == 1:
        return False
    return int(match.group(2)) == (0 if remainder == 0 else 11 - remainder)


def semantic_problems(name: str, doc: Any) -> list[str]:
    problems: list[str] = []
    if not isinstance(doc, dict):
        return problems
    if name == "event":
        source, etype = doc.get("source", ""), doc.get("type", "")
        if isinstance(source, str) and isinstance(etype, str):
            source_app = source.split(":")[2] if source.count(":") >= 3 else None
            type_app = etype.split(".")[2] if etype.count(".") >= 5 else None
            if source_app != type_app:
                problems.append(f"app id differs between source ({source_app}) and type ({type_app})")
    if name in ("export-document", "suite-app-export"):
        app, fmt = doc.get("app"), doc.get("format")
        if isinstance(app, str) and isinstance(fmt, str) and not fmt.startswith(app + "-"):
            problems.append(f"format {fmt!r} does not start with the app id {app!r}")
        organization = doc.get("organization")
        if isinstance(organization, dict):
            for ident in organization.get("identifiers", []) or []:
                if isinstance(ident, dict) and ident.get("scheme") == "fi-business-id" \
                        and not business_id_ok(str(ident.get("value", ""))):
                    problems.append(f"Business ID {ident.get('value')!r} has a wrong check digit")
    if name == "suite-app-export":
        refs = [u.get("ref") for u in doc.get("users", []) if isinstance(u, dict)]
        if len(refs) != len(set(refs)):
            problems.append("user refs are not unique")
    if name == "suite-summary":
        for item in doc.get("items", []):
            if isinstance(item, dict) and item.get("tone") in ("warning", "danger") and item.get("value") == 0:
                problems.append(f"item {item.get('id')}: warning or danger with value 0")
    if name in ("suite-feed", "suite-agenda"):
        for item in doc.get("items", []):
            if isinstance(item, dict) and isinstance(item.get("end"), str) and isinstance(item.get("time"), str):
                try:
                    start = dt.datetime.fromisoformat(item["time"].replace("Z", "+00:00"))
                    end = dt.datetime.fromisoformat(item["end"].replace("Z", "+00:00"))
                except ValueError:
                    continue
                if end < start:
                    problems.append(f"item {item.get('id')}: end before time")
    if name == "suite-agenda":
        try:
            first = dt.date.fromisoformat(doc.get("from", ""))
            last = dt.date.fromisoformat(doc.get("to", ""))
        except (TypeError, ValueError):
            return problems
        if last < first:
            problems.append("to is before from")
        elif (last - first).days + 1 > MAX_AGENDA_DAYS:
            problems.append(f"range is longer than {MAX_AGENDA_DAYS} days")
    return problems


def problems_of(example: Path) -> list[str]:
    name = schema_name(example)
    doc = load_json(example)
    validator = validator_for_uri(schema_path(name).as_uri())
    errors = [f"{'/'.join(map(str, e.absolute_path)) or '(root)'}: {e.message}"
              for e in validator.iter_errors(doc)]
    return errors + semantic_problems(name, doc)


# --- Webhook signatures -------------------------------------------------------

def sign(key_b64: str, webhook_id: str, timestamp: int | str, body: str) -> str:
    key = base64.b64decode(key_b64, validate=True)
    mac = hmac.new(key, f"{webhook_id}.{timestamp}.{body}".encode("utf-8"), hashlib.sha256).digest()
    return "v1," + base64.b64encode(mac).decode("ascii")


def verify(key_b64: str, headers: dict[str, str], body: str, now: int, tolerance: int) -> bool:
    """A receiver's check, as the standard describes it."""
    webhook_id = headers.get("webhook-id", "")
    timestamp = headers.get("webhook-timestamp", "")
    if not webhook_id or not re.fullmatch(r"\d{1,12}", timestamp):
        return False
    if abs(now - int(timestamp)) > tolerance:
        return False
    expected = sign(key_b64, webhook_id, timestamp, body).split(",", 1)[1]
    for candidate in headers.get("webhook-signature", "").split(" "):
        version, _, value = candidate.partition(",")
        if version == "v1" and hmac.compare_digest(value.encode("ascii", "replace"), expected.encode("ascii")):
            return True
    return False


# --- OpenAPI helpers ----------------------------------------------------------

def openapi_document() -> dict[str, Any]:
    with OPENAPI.open(encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def resolve_local(doc: dict[str, Any], node: Any) -> Any:
    while isinstance(node, dict) and isinstance(node.get("$ref"), str) and node["$ref"].startswith("#/"):
        target: Any = doc
        for part in node["$ref"][2:].split("/"):
            target = target[part.replace("~1", "/").replace("~0", "~")]
        node = target
    return node


def operations(doc: dict[str, Any]) -> Iterator[tuple[str, str, dict[str, Any], dict[str, Any]]]:
    for group in ("paths", "webhooks"):
        for path, item in (doc.get(group) or {}).items():
            for method in ("get", "put", "post", "delete", "patch"):
                if method in item:
                    yield group, f"{method.upper()} {path}", item, item[method]


def media_examples(doc: dict[str, Any]) -> Iterator[tuple[str, str, Any]]:
    """(where, schema pointer, example value) for every media type example in the document."""
    for _, label, _, op in operations(doc):
        holders: list[tuple[str, Any]] = []
        if "requestBody" in op:
            holders.append(("request", resolve_local(doc, op["requestBody"])))
        for status, response in (op.get("responses") or {}).items():
            holders.append((status, resolve_local(doc, response)))
        for where, holder in holders:
            for media_type, media in (holder.get("content") or {}).items():
                schema = media.get("schema")
                if not schema:
                    continue
                pointer = schema["$ref"] if "$ref" in schema else None
                for example_name, example in (media.get("examples") or {}).items():
                    example = resolve_local(doc, example)
                    yield f"{label} {where} {media_type} {example_name}", pointer or "", example.get("value")


def ref_uri(pointer: str) -> str:
    return OPENAPI.as_uri() + pointer if pointer.startswith("#") else (OPENAPI.parent / pointer).resolve().as_uri()


# --- Tests ----------------------------------------------------------------------

class Schemas(unittest.TestCase):
    def test_schemas_are_valid_2020_12(self) -> None:
        paths = sorted(SCHEMAS.glob("*.schema.json"))
        self.assertGreaterEqual(len(paths), 5)
        for path in paths:
            with self.subTest(schema=path.name):
                schema = load_json(path)
                self.assertEqual(schema.get("$schema"), "https://json-schema.org/draft/2020-12/schema")
                Draft202012Validator.check_schema(schema)

    def test_all_references_resolve_offline(self) -> None:
        for path in sorted(SCHEMAS.glob("*.schema.json")):
            text = path.read_text(encoding="utf-8")
            for ref in re.findall(r'"\$ref":\s*"([^"]+)"', text):
                with self.subTest(schema=path.name, ref=ref):
                    self.assertFalse(ref.startswith(("http:", "https:")), "use relative references")
                    target = ref.split("#", 1)[0]
                    if target:
                        self.assertTrue((SCHEMAS / target).is_file(), f"{target} does not exist")

    def test_every_schema_has_a_valid_and_an_invalid_example(self) -> None:
        valid = {schema_name(p) for p in EXAMPLES.glob("*.json")}
        invalid = {schema_name(p) for p in INVALID.glob("*.json")}
        for path in sorted(SCHEMAS.glob("*.schema.json")):
            name = path.name.removesuffix(".schema.json")
            if name == "common":
                continue
            with self.subTest(schema=name):
                self.assertIn(name, valid, "no valid example")
                self.assertIn(name, invalid, "no invalid example")


class Examples(unittest.TestCase):
    def test_examples_name_an_existing_schema(self) -> None:
        for path in sorted(EXAMPLES.glob("*.json")) + sorted(INVALID.glob("*.json")):
            with self.subTest(example=path.name):
                self.assertRegex(path.name, r"^[a-z0-9-]+\.[a-z0-9-]+\.json$")
                self.assertTrue(schema_path(schema_name(path)).is_file(), f"no schema for {path.name}")

    def test_valid_examples_pass(self) -> None:
        paths = sorted(EXAMPLES.glob("*.json"))
        self.assertGreaterEqual(len(paths), 5)
        for path in paths:
            with self.subTest(example=path.name):
                self.assertEqual(problems_of(path), [])

    def test_invalid_examples_are_rejected(self) -> None:
        paths = sorted(INVALID.glob("*.json"))
        self.assertGreaterEqual(len(paths), 5)
        for path in paths:
            with self.subTest(example=path.name):
                self.assertNotEqual(problems_of(path), [], "an invalid example was accepted")

    def test_business_id_check_digit(self) -> None:
        self.assertTrue(business_id_ok("1234567-1"))
        self.assertTrue(business_id_ok("0000000-0"))
        self.assertFalse(business_id_ok("1234567-8"))
        self.assertFalse(business_id_ok("123456-1"))


class WebhookSignatures(unittest.TestCase):
    vectors = load_json(VECTORS)

    def test_signing_vectors_reproduce(self) -> None:
        self.assertGreaterEqual(len(self.vectors["signing"]), 2)
        for vector in self.vectors["signing"]:
            with self.subTest(vector=vector["name"]):
                key = base64.b64decode(vector["key"], validate=True)
                self.assertTrue(24 <= len(key) <= 64, "keys are 24 to 64 random bytes")
                signature = sign(vector["key"], vector["webhookId"], vector["webhookTimestamp"], vector["body"])
                self.assertEqual(signature, vector["signature"])
                self.assertRegex(signature, SIGNATURE_RE)

    def test_verification_vectors(self) -> None:
        tolerance = self.vectors["toleranceSeconds"]
        self.assertEqual(tolerance, 300)
        expected = {v["expected"] for v in self.vectors["verification"]}
        self.assertEqual(expected, {"valid", "invalid"})
        for vector in self.vectors["verification"]:
            with self.subTest(vector=vector["name"]):
                ok = verify(vector["key"], vector["headers"], vector["body"], vector["now"], tolerance)
                self.assertEqual("valid" if ok else "invalid", vector["expected"])

    def test_signed_event_bodies_are_valid_events(self) -> None:
        validator = validator_for_uri(schema_path("event").as_uri())
        for vector in self.vectors["signing"]:
            if not vector["name"].startswith("jsp-it-"):
                continue
            with self.subTest(vector=vector["name"]):
                event = json.loads(vector["body"])
                self.assertEqual(list(validator.iter_errors(event)), [])
                self.assertEqual(semantic_problems("event", event), [])
                self.assertEqual(event, load_json(EXAMPLES / "event.record-created.json"))
                self.assertEqual(vector["webhookId"], event["id"])

    def test_header_examples_in_openapi_match_the_vectors(self) -> None:
        parameters = openapi_document()["components"]["parameters"]
        current = next(v for v in self.vectors["signing"] if v["name"] == "jsp-it-event-current-secret")
        self.assertEqual(parameters["WebhookSignature"]["example"], current["signature"])
        self.assertEqual(parameters["WebhookTimestamp"]["example"], str(current["webhookTimestamp"]))
        self.assertEqual(parameters["WebhookId"]["example"], current["webhookId"])


class OpenApiExample(unittest.TestCase):
    doc = openapi_document()

    def test_version_and_paths(self) -> None:
        self.assertRegex(self.doc["openapi"], r"^3\.1\.\d+$")
        self.assertTrue(self.doc["paths"])
        for path in self.doc["paths"]:
            with self.subTest(path=path):
                self.assertTrue(path.startswith("/api/v1/"), "API paths are versioned under /api/v1")

    def test_operation_ids_are_unique(self) -> None:
        ids = [op.get("operationId") for _, _, _, op in operations(self.doc)]
        self.assertNotIn(None, ids)
        self.assertEqual(len(ids), len(set(ids)))

    def test_posts_accept_an_idempotency_key(self) -> None:
        for group, label, _, op in operations(self.doc):
            if group != "paths" or not label.startswith("POST "):
                continue
            with self.subTest(operation=label):
                names = [resolve_local(self.doc, p).get("name") for p in op.get("parameters", [])]
                self.assertIn("Idempotency-Key", names)
                self.assertIn("409", op["responses"])
                self.assertIn("422", op["responses"])

    def test_errors_use_the_error_schema(self) -> None:
        for group, label, _, op in operations(self.doc):
            for status, response in op.get("responses", {}).items():
                if not status.startswith(("4", "5")) or group != "paths":
                    continue
                with self.subTest(operation=label, status=status):
                    schema = resolve_local(self.doc, response)["content"]["application/json"]["schema"]
                    self.assertEqual(schema, {"$ref": "#/components/schemas/Error"})

    def test_webhooks_carry_standard_webhooks_headers_and_cloudevents(self) -> None:
        self.assertTrue(self.doc.get("webhooks"))
        for group, label, _, op in operations(self.doc):
            if group != "webhooks":
                continue
            with self.subTest(webhook=label):
                names = {resolve_local(self.doc, p).get("name") for p in op.get("parameters", [])}
                self.assertEqual(names, {"webhook-id", "webhook-timestamp", "webhook-signature"})
                content = op["requestBody"]["content"]
                self.assertEqual(list(content), ["application/cloudevents+json"])
                self.assertEqual(content["application/cloudevents+json"]["schema"],
                                 {"$ref": "#/components/schemas/Event"})

    def test_examples_are_valid(self) -> None:
        found = list(media_examples(self.doc))
        self.assertGreaterEqual(len(found), 10)
        for where, pointer, value in found:
            with self.subTest(example=where):
                self.assertTrue(pointer, "the schema must be a $ref so the example can be checked")
                errors = [e.message for e in validator_for_uri(ref_uri(pointer)).iter_errors(value)]
                self.assertEqual(errors, [])
                name = {"#/components/schemas/Event": "event",
                        "#/components/schemas/ExportDocument": "export-document"}.get(pointer)
                if name:
                    self.assertEqual(semantic_problems(name, value), [])

    def test_event_example_matches_the_example_file(self) -> None:
        body = self.doc["webhooks"]["recordCreated"]["post"]["requestBody"]["content"]
        value = body["application/cloudevents+json"]["examples"]["created"]["value"]
        self.assertEqual(value, load_json(EXAMPLES / "event.record-created.json"))


class WorkflowPolicy(unittest.TestCase):
    """The same rules as the other workflows of this repository."""

    text = WORKFLOW.read_text(encoding="utf-8")

    def test_actions_pinned_to_full_sha_with_version_comment(self) -> None:
        uses = re.findall(r"(?m)^\s*(?:-\s*)?uses:\s*([^\s#]+)\s*(#.*)?$", self.text)
        self.assertTrue(uses)
        for ref, comment in uses:
            with self.subTest(uses=ref):
                self.assertRegex(ref.split("@", 1)[1], r"^[0-9a-f]{40}$")
                self.assertRegex(comment, r"v\d")

    def test_least_privilege(self) -> None:
        self.assertRegex(self.text, r"(?m)^permissions:\s*\n\s+contents:\s*read\s*$")
        self.assertNotRegex(self.text, r"(?m)^\s+[a-z-]+:\s*write\s*$")
        self.assertNotIn("pull_request_target", self.text)
        self.assertNotIn("secrets.", self.text)
        checkouts = len(re.findall(r"uses:\s*actions/checkout@", self.text))
        self.assertEqual(len(re.findall(r"persist-credentials:\s*false", self.text)), checkouts)

    def test_downloads_are_checksum_verified(self) -> None:
        downloads = re.findall(r"curl [^\n]*-o ", self.text)
        self.assertTrue(downloads)
        self.assertEqual(len(re.findall(r"sha256sum --check --strict", self.text)), len(downloads))
        self.assertIn("--require-hashes", self.text)


if __name__ == "__main__":
    unittest.main()
