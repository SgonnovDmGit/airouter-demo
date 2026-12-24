"""Build the demo OpenAPI snapshot from a tagged checkout of the main server."""

import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

from openapi_wire import attach, declarations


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
    extra = {(method, path) for method, path in found - expected if ("ANY", path) not in expected}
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


def required_fields(section):
    """Only explicit top-level required annotations; examples are not type declarations."""
    block = re.search(r"```json\s*\n(.*?)```", section, re.S)
    if not block:
        return []
    fields = re.findall(r'(?m)^([ \t]*)"([A-Za-z]\w*)"\s*:\s*(.*)', block[1])
    indent = min((len(padding) for padding, _, _ in fields), default=0)
    return [name for padding, name, value in fields if len(padding) == indent and
            re.match(r'"?(?:string|int|uuid|bool|array|\[uuid\]), required\b', value, re.I)]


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
            op["required_fields"] = required_fields(section)
        if label.lower() == "errors":
            for err, code in re.findall(r"(?m)^- `([A-Z][A-Z0-9_]+)` \((4\d\d|5\d\d)\)", section):
                item = responses.setdefault(code, {"description": ""})
                item["description"] += (", " if item["description"] else "") + err
    if tag != "Public":
        responses.setdefault("401", {"description": "Missing or invalid API key"})
    op["responses"] = dict(sorted(responses.items()))
    return op


def music_operations(paths):
    base = "/v1/audio/generations"
    if base + "/cover" not in paths:
        return
    descriptions = {
        "": "Generate music from a prompt.",
        "/extend": "Continue a track from a point in seconds.",
        "/cover": "Create a cover from uploaded audio or a compatible track ID.",
        "/add-vocals": "Add vocals using lyrics or a prompt.",
        "/add-instrumental": "Add backing music to a vocal recording.",
        "/remaster": "Remaster an existing recording.",
        "/replace": "Replace a passage without changing the length of a Lyria track.",
        "/stems": "Split a Lyria track into vocals, bass, drums and other instruments.",
    }
    track_edits = base + "/replace" in paths
    if not track_edits:
        descriptions["/cover"] = "Create a cover from uploaded audio."
    for suffix, text in descriptions.items():
        if base + suffix not in paths:
            continue
        op = paths[base + suffix]["post"]
        op["description"] = (text + " The built-in Demo providers do not process music. "
                             "Check servable_by in GET /v1/models for a compatible Full route.")
        op["parameters"] = [{"name": "X-Async", "in": "header", "schema": {"type": "string", "enum": ["allow"]},
                             "description": "Allow deferred processing. Poll the Location returned with HTTP 202."}]
        responses = op["responses"]
        responses["202"] = {"headers": {"Location": {"schema": {"type": "string"},
                                                     "description": "/v1/requests/{request_id}"}}}
        for code, message in {"400": "INVALID_REQUEST", "403": "MODEL_NOT_ALLOWED",
                              "422": "Unsupported route, input or model capability",
                              "502": "Upstream failure", "503": "NO_PROVIDER_AVAILABLE",
                              "504": "UPSTREAM_TIMEOUT"}.items():
            responses.setdefault(code, {"description": message})
        if suffix in ("/replace", "/stems", "/extend") or (suffix == "/cover" and track_edits):
            responses["404"] = {"description": "TRACK_NOT_FOUND"}
    if track_edits:
        paths[base]["post"]["responses"]["409"] = {
            "description": "OWN_VOICE_NOT_READY: the voice is still being prepared or needs verification."}
        for method in ("get", "head"):
            paths["/v1/refs/{token}"][method]["parameters"][0]["description"] = (
                "Use the complete file link as issued, including any extension. Treat it as a credential.")
        paths["/v1/requests/{id}"]["get"]["description"] = (
            "Poll a deferred request. For music edits, result contains the operation's HTTP 200 payload.")


def enrich(paths, version):
    """Media and build-specific details not encoded in the contract headings."""
    chat = paths["/v1/chat/completions"]["post"]
    music_operations(paths)
    standard_chat = tuple(map(int, version.split("."))) >= (2, 28, 0)
    chat["required_fields"] = ["model", "messages"] if standard_chat else ["vendor", "model", "messages"]
    paths["/v1/chat/completions/stream"]["post"]["required_fields"] = chat["required_fields"]
    if standard_chat:
        chat["responses"]["200"] = {"content": {"text/event-stream": {"schema": {"type": "string"}}}}
        chat["responses"]["200"]["headers"] = {
            "X-Request-ID": {"description": "Request identifier for a streamed completion", "schema": {"type": "string"}},
        }
    chat["parameters"] = [{"name": "X-Async", "in": "header",
                           "schema": {"type": "string", "enum": ["allow"]}}]
    paths["/v1/requests"]["get"]["parameters"] = [{
        "name": "client_request_id", "in": "query", "required": True,
        "schema": {"type": "string", "pattern": "^[a-zA-Z0-9_-]{1,64}$"},
    }]
    paths["/admin/consumer-access"]["put"]["required_fields"] = ["model_ids"]
    multiplier = paths.get("/admin/consumer-model-sell/long-prompt-multiplier")
    if multiplier:
        reset = multiplier["delete"]
        reset["description"] = (
            "Reset only the long-prompt multiplier. Automatic prices use the vendor multiplier; "
            "manual input/output prices use 1. Rates and the vendor threshold stay unchanged."
        )
        reset["responses"]["401"] = {"description": "INVALID_ADMIN_KEY"}
        reset["responses"]["500"] = {"description": "INTERNAL"}
    paths["/v1/refs/{token}"]["head"]["responses"]["200"] = {"description": "File headers"}
    for path, media in {
        "/v1/chat/completions/stream": "text/event-stream",
        "/v1/refs/{token}": "application/octet-stream",
    }.items():
        op = paths[path]["get" if path in PUBLIC else "post"]
        op["responses"]["200"] = {
            "description": "Event stream" if media == "text/event-stream" else "File bytes",
            "content": {media: {"schema": {"type": "string", "format": "binary"}}},
        }
    if "/robots.txt" in paths:
        paths["/robots.txt"]["get"]["responses"] = {
            "200": {"description": "Crawler policy", "content": {"text/plain": {"schema": {"type": "string"}}}},
        }
        paths["/robots.txt"]["head"]["responses"] = {"200": {"description": "Crawler policy headers"}}
    account = paths["/admin/provider-accounts"]["post"]["responses"]
    account["409"] = {
        "description": "PROVIDER_NOT_IN_EDITION: the account was not created",
        "content": {"application/json": {
            "schema": {"$ref": "#/components/schemas/ErrorResponse"},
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
                "Routes and JSON fields for the pinned demo image. Consumer calls use a bearer key; "
                "admin calls use X-Admin-Key. Provider-specific options and conditional validation "
                "depend on the selected model. Full-only routes are excluded."
            ),
        },
        "servers": [{"url": "http://localhost:8080"}],
        "tags": [
            {"name": "Consumer", "description": "Use your application key for models, chat, media and usage."},
            {"name": "Public", "description": "Health checks, crawler policy and tokenized file links."},
            {"name": "Admin", "description": "Use a separate admin key for configuration and diagnostics."},
        ],
        "paths": paths,
        "components": {
            "securitySchemes": {
                "ConsumerKey": {"type": "http", "scheme": "bearer"},
                "AdminKey": {"type": "apiKey", "in": "header", "name": "X-Admin-Key"},
            },
        },
    }
    extras = [f"{method} {path}" for method, path in docs if path in paths and method.lower() not in paths[path]]
    if extras:
        raise ValueError("Contract methods missing from route inventory: " + ", ".join(extras))
    if gaps:
        raise ValueError("Missing tagged contract headings: " + ", ".join(gaps))
    attach(result, declarations(repo, tag))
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
    revision = git(args.server, "rev-parse", "--verify", "--end-of-options", args.tag + "^{commit}").strip()
    spec, gaps = build(args.server, revision, version)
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
