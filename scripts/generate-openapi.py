"""Build the demo OpenAPI snapshot from a tagged checkout of the main server."""

import argparse
import json
from pathlib import Path
import re
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
METHODS = "GET|HEAD|POST|PUT|PATCH|DELETE"
PUBLIC = {"/v1/health", "/v1/refs/{token}", "/robots.txt"}
HANDLE_POST = {
    "/v1/chat/completions", "/v1/chat/completions/stream",
    "/v1/images/generations", "/v1/videos/generations", "/v1/embeddings",
    "/v1/audio/transcriptions", "/v1/audio/speech", "/v1/audio/generations",
    "/v1/moderations", "/v1/decisions", "/v1/tokens/count",
    "/admin/_bootstrap/reset",
}
HANDLE_GET = {
    "/v1/health", "/v1/models", "/v1/balance", "/v1/server-info", "/v1/usage",
    "/admin/server-info", "/admin/fx-rates", "/admin/provider-balances",
    "/admin/provider-types", "/admin/modality-classes",
}
UUID_KEYS = {
    "consumer_id", "model_id", "provider_id", "provider_account_id", "wallet_id",
}


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args], encoding="utf-8")


def routes(repo, tag):
    found = set()
    files = ("internal/bootstrap/routes.go", "internal/bootstrap/admin_routes.go")
    for name in files:
        source = git(repo, "show", f"{tag}:{name}")
        if name.endswith("/routes.go"):
            # Bench routes can live in a helper below auditSink.
            inline, helper, bench = source.partition("\nfunc mountBenchRoutes(")
            source = inline.split("\nfunc (a *app) auditSink", 1)[0]
            if helper:
                source += "\n" + bench.split("\n}\n", 1)[0]
        admin = name.endswith("/admin_routes.go")
        for line in source.splitlines():
            if line.startswith("func (a *app) mountAdminRoutes"):
                admin = True
            call = re.search(
                r'\br(?:\.With\(.*?\))?\.(Get|Head|Post|Put|Patch|Delete|Handle|Method)\('
                r'(?:(?:http\.Method([A-Za-z]+)), )?"([^"]+)"', line.split("//", 1)[0]
            )
            if not call:
                continue
            method, explicit, path = call.groups()
            if admin:
                path = "/admin" + path
            if method == "Handle":
                if path in HANDLE_GET:
                    method = "GET"
                elif path in HANDLE_POST:
                    method = "POST"
                else:
                    raise ValueError(f"Determine the supported method for {path}")
            found.add(((explicit or method).upper(), path))
    # Both methods use the same constant, rather than a route literal.
    source = git(repo, "show", f"{tag}:internal/infrastructure/repository/ref_links.go")
    prefix = re.search(r'const RefLinkPathPrefix = "([^"]+)"', source)[1]
    found.update((method, prefix + "{token}") for method in ("GET", "HEAD"))
    expected = set()
    for file in ("routes_test.go", "admin_routes_test.go"):
        golden = git(repo, "show", f"{tag}:internal/bootstrap/{file}").split("sort.Strings(want)")[0]
        expected.update(re.findall(rf'"(ANY|{METHODS}) (/[^" ]+)"', golden))
    full_routes = git(repo, "show", f"{tag}:internal/bootstrap/admin_routes_full.go")
    expected -= {(method.upper(), "/admin" + path) for method, path in
                 re.findall(r'\br\.(Get|Head|Post|Put|Patch|Delete)\("([^"]+)"', full_routes)}
    missing = expected - found - {("ANY", path) for _, path in found}
    extra = {path for _, path in found} - {path for _, path in expected}
    if missing or extra:
        raise ValueError(f"Demo route table differs from server golden tests: {missing=} {extra=}")
    return found


def contracts(repo, tag):
    docs = {}
    names = git(repo, "ls-tree", "-r", "--name-only", tag, "docs/my_api").splitlines()
    for name in names:
        if not re.search(r"/(?:admin|consumer)-api-.+\.md$", name):
            continue
        source = git(repo, "show", f"{tag}:{name}")
        headings = list(re.finditer(rf"(?m)^#{{2,6}} (?=[^\n]*`(?:{METHODS}) /)[^\n]+", source))
        for index, heading in enumerate(headings):
            stop = headings[index + 1].start() if index + 1 < len(headings) else len(source)
            operations = re.findall(
                rf"`({METHODS}) (/[^`?\s]+)(?:\?([^`\s]*))?", heading[0]
            )
            if len(operations) == 1:
                method, path, query = operations[0]
                for alias in re.findall(r"`…/([^`\s]+)`", heading[0]):
                    operations.append((method, path.rsplit("/", 1)[0] + "/" + alias, query))
            for method, path, query in operations:
                key = method, path.rstrip("/")
                body = source[heading.end():stop]
                if key not in docs or len(body) > len(docs[key][0]):
                    docs[key] = body, query
    return docs


def object_fields(block):
    tokens = re.finditer(r'(?m)^([ \t]*)"([a-zA-Z][\w]*)"\s*:\s*(.*)', block)
    fields = list(tokens)
    if not fields:
        return {}
    indent = min(len(match[1]) for match in fields)
    properties, required = {}, []
    for match in fields:
        padding, name, value = match.groups()
        if len(padding) != indent:
            continue
        token = value.lstrip('"').lower()
        if token.startswith("uuid"):
            prop = {"type": "string", "format": "uuid"}
        elif re.match(r"(int|uint)\d*\b", token) or re.match(r"-?\d+\s*[,}]*$", token):
            prop = {"type": "integer"}
        elif re.match(r"(float|number)\b", token):
            prop = {"type": "number"}
        elif re.match(r"(bool|true|false)\b", token):
            prop = {"type": "boolean"}
        elif token.startswith(("array", "[")):
            prop = {"type": "array", "items": {}}
            if token.startswith("[uuid"):
                prop["items"] = {"type": "string", "format": "uuid"}
        elif token.startswith(("object", "{")):
            prop = {"type": "object"}
        else:
            prop = {"type": "string"} if (
                (token.startswith("string") and " | " not in token)
                or (value.startswith('"') and not re.match(r'"[a-z]+, ', value))
            ) else {}
        properties[name] = prop
        if re.match(r"(?:string|int|uuid|bool|array|\[uuid\]), required\b", token):
            required.append(name)
    schema = {"type": "object", "properties": properties}
    if required:
        schema["required"] = required
    return schema


def json_block(section):
    block = re.search(r"```json\s*\n(.*?)```", section, re.S)
    if not block:
        return {}
    # Compact one-line examples are not declarations of a schema.
    return object_fields(block[1])


def json_content(schema):
    return {"application/json": {"schema": schema}}


def operation(method, path, body, query):
    tag = "Public" if path in PUBLIC else "Admin" if path.startswith("/admin/") else "Consumer"
    op = {
        "summary": f"{method} {path}",
        "tags": [tag],
        "security": [] if tag == "Public" else [{f"{tag}Key": []}],
    }
    params = [
        {"in": "path", "name": name, "required": True, "schema": {"type": "string"}}
        for name in re.findall(r"\{([^}]+)\}", path)
    ]
    for key, value in re.findall(r"([a-z_]+)=(\{[^}]+\})", query):
        param = {"in": "query", "name": key, "schema": {"type": "string"}}
        if key in UUID_KEYS and value == "{uuid}":
            param["schema"]["format"] = "uuid"
        if path in {"/admin/consumer-access", "/admin/consumer-accounts",
                    "/admin/consumer-model-sell", "/admin/consumer-model-priority"}:
            param["required"] = key == "consumer_id"
        if path == "/admin/provider-accounts" and method == "GET":
            param["required"] = key == "provider_id"
        params.append(param)
    if params:
        op["parameters"] = params

    sections = re.split(r"(?mi)^\*\*(Request|Response|Errors|Side effects)\b([^*\n]*)\*\*", body)
    responses = {}
    for label, heading, section in zip(sections[1::3], sections[2::3], sections[3::3]):
        if label.lower() == "request" and method in {"POST", "PUT", "PATCH", "DELETE"}:
            schema = json_block(section)
            if schema:
                op["requestBody"] = {"content": json_content(schema)}
                if schema.get("required"):
                    op["requestBody"]["required"] = True
        if label.lower() == "response":
            for code in re.findall(r"\b2\d\d\b", heading + section.split("\n", 1)[0]):
                item = responses.setdefault(code, {"description": "Success"})
                schema = json_block(section)
                if schema and code != "204" and method != "HEAD":
                    item["content"] = json_content(schema)
        if label.lower() == "errors":
            for err, code in re.findall(r"(?m)^- `([A-Z][A-Z0-9_]+)` \((4\d\d|5\d\d)\)", section):
                item = responses.setdefault(code, {
                    "description": "", "content": json_content({"$ref": "#/components/schemas/Error"}),
                })
                item["description"] += (", " if item["description"] else "") + err
    if not any(code.startswith("2") for code in responses):
        responses["2XX"] = {"description": "Successful response (shape not yet modeled here)"}
    if tag != "Public":
        responses.setdefault("401", {"description": "Missing or invalid API key"})
    op["responses"] = dict(sorted(responses.items()))
    return op


def enrich(paths, version):
    """Media and build-specific details not encoded in the contract headings."""
    chat = paths["/v1/chat/completions"]["post"]
    chat_body = chat["requestBody"]["content"]["application/json"]["schema"]
    chat_body["properties"]["messages"] = {
        "type": "array", "minItems": 1, "items": {
            "type": "object", "required": ["role"],
            "properties": {"role": {"type": "string"}, "content": {}},
        },
    }
    standard_chat = tuple(map(int, version.split("."))) >= (2, 28, 0)
    chat_body["required"] = ["model", "messages"] if standard_chat else ["vendor", "model", "messages"]
    chat["responses"].pop("2XX", None)
    chat["responses"].setdefault("200", {
        "description": "Chat completion",
        "content": json_content({"type": "object", "properties": {
            "model": {"type": "string"}, "choices": {"type": "array", "items": {"type": "object"}},
            "usage": {"type": "object"},
        }}),
    })
    if standard_chat:
        chat_body["properties"]["vendor"] = {
            "type": "string", "description": "Optional for a unique model name, alias, or vendor/name reference.",
        }
        chat_body["properties"]["stream"] = {
            "type": "boolean", "nullable": True,
            "description": "Set true to return an OpenAI-style server-sent event stream.",
        }
        chat["responses"]["200"]["content"]["text/event-stream"] = {"schema": {"type": "string"}}
        chat["responses"]["200"]["headers"] = {
            "X-Request-ID": {"description": "Request identifier for a streamed completion", "schema": {"type": "string"}},
        }
    chat["parameters"] = [{"name": "X-Async", "in": "header",
                           "schema": {"type": "string", "enum": ["allow"]}}]
    paths["/v1/requests"]["get"]["parameters"] = [{
        "name": "client_request_id", "in": "query", "required": True,
        "schema": {"type": "string", "pattern": "^[a-zA-Z0-9_-]{1,64}$"},
    }]
    paths["/admin/consumer-access"]["put"]["requestBody"] = {
        "required": True, "content": json_content({
            "type": "object", "required": ["model_ids"], "properties": {
                "model_ids": {"type": "array", "items": {"type": "string", "format": "uuid"}},
            },
        }),
    }
    for path, media in {
        "/v1/chat/completions/stream": "text/event-stream",
        "/v1/refs/{token}": "application/octet-stream",
    }.items():
        op = paths[path]["get" if path in PUBLIC else "post"]
        op["responses"].pop("2XX", None)
        op["responses"]["200"] = {
            "description": "Event stream" if media == "text/event-stream" else "File bytes",
            "content": {media: {"schema": {"type": "string", "format": "binary"}}},
        }
    if "/robots.txt" in paths:
        paths["/robots.txt"]["get"]["responses"] = {
            "200": {"description": "Crawler policy", "content": {"text/plain": {"schema": {"type": "string"}}}},
        }
        paths["/robots.txt"]["head"]["responses"] = {"200": {"description": "Crawler policy headers"}}
    for path in ("/v1/videos/generations", "/v1/images/generations",
                 "/v1/audio/generations", "/v1/audio/generations/extend"):
        op = paths[path]["post"]
        if path == "/v1/videos/generations":
            op["responses"].pop("2XX", None)
        op["responses"].setdefault("202", {"description": "Accepted; poll the request status"})
    stream = paths["/v1/chat/completions/stream"]["post"]
    if "requestBody" not in stream:
        stream["requestBody"] = chat["requestBody"]
    if standard_chat:
        stream_body = stream["requestBody"]["content"]["application/json"]["schema"]
        if "vendor" in stream_body.get("required", []):
            stream_body["required"].remove("vendor")
    account = paths["/admin/provider-accounts"]["post"]["responses"]
    account["409"] = {
        "description": "PROVIDER_NOT_IN_EDITION: the account was not created",
        "content": {"application/json": {
            "schema": {"$ref": "#/components/schemas/Error"},
            "example": {
                "errorCode": "PROVIDER_NOT_IN_EDITION",
                "errorMessage": "This provider is available in the Full edition.",
                "data": {"edition": "demo", "provider_code": "apimart",
                         "full_edition_contacts": ["support@digitalmechanics.dev", "https://t.me/digitalmechlab"]},
            },
        }},
    }


def build(repo, tag, version):
    docs = contracts(repo, tag)
    # Some headings group a method behind a prose title or add a query to the path.
    paths = {}
    gaps = []
    for method, path in sorted(routes(repo, tag), key=lambda pair: pair[::-1]):
        body, query = docs.get((method, path), ("", ""))
        if not body and path != "/robots.txt":
            gaps.append(f"{method} {path}")
        paths.setdefault(path, {})[method.lower()] = operation(method, path, body, query)
    enrich(paths, version)
    result = {
        "openapi": "3.0.3",
        "info": {
            "title": "AIRouter Demo",
            "version": version,
            "description": (
                "Route and authentication reference for the pinned demo image. "
                "Schemas are partial where the source contract has no machine-readable shape; "
                "this snapshot is not a strict request validator. "
                "Routes that are not registered in the demo are not listed."
            ),
        },
        "servers": [{"url": "http://localhost:8080"}],
        "paths": paths,
        "components": {
            "securitySchemes": {
                "ConsumerKey": {"type": "http", "scheme": "bearer"},
                "AdminKey": {"type": "apiKey", "in": "header", "name": "X-Admin-Key"},
            },
            "schemas": {"Error": {
                "type": "object",
                "required": ["errorCode", "errorMessage"],
                "properties": {"errorCode": {"type": "string"},
                               "errorMessage": {"type": "string"}, "data": {}},
            }},
        },
    }
    extras = [f"{method} {path}" for method, path in docs if path in paths and method.lower() not in paths[path]]
    if extras:
        raise ValueError("Contract methods missing from route inventory: " + ", ".join(extras))
    return result, gaps


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("server", type=Path, help="Local checkout of the main server")
    parser.add_argument("tag", help="Pinned main-server Git tag or commit")
    parser.add_argument("--version", help="Image version when using a commit instead of a tag")
    parser.add_argument("--output", type=Path, default=ROOT / "docs/openapi.yaml")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    version = args.version or args.tag.removeprefix("v")
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        parser.error("Pass the image version (X.Y.Z) with --version")
    spec, gaps = build(args.server, args.tag, version)
    # JSON is valid YAML; it needs no third-party serialization package.
    snapshot = json.dumps(spec, indent=2, ensure_ascii=False) + "\n"
    output = args.output
    if args.check:
        if output.read_text(encoding="utf-8") != snapshot:
            sys.exit("OpenAPI snapshot differs from the selected source")
    else:
        output.write_text(snapshot, encoding="utf-8", newline="\n")
    print(f"{sum(map(len, spec['paths'].values()))} operations; {len(gaps)} unmatched Markdown headings")
    for gap in gaps:
        print(f"  {gap}")


if __name__ == "__main__":
    main()
