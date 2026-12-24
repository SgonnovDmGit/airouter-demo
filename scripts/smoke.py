"""Exercise a fresh demo Compose project without making paid provider calls."""

import argparse
from decimal import Decimal
import json
import os
from pathlib import Path
import subprocess
import sys
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


ROOT = Path(__file__).resolve().parents[1]
PARENT = "http://127.0.0.1:8080"
CHILD = "http://127.0.0.1:8081"
MOCK = "http://127.0.0.1:8082"
MODEL = "fixture-chat"
RESULT = "AIRouter fixture: backup route"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *_args, **_kwargs):
        return None


HTTP = build_opener(ProxyHandler({}), NoRedirect())


def request(base, method, path, *, admin=None, key=None, body=None, status=200, code=None):
    headers = {}
    if admin:
        headers["X-Admin-Key"] = admin
    if key:
        headers["Authorization"] = f"Bearer {key}"
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode()
    req = Request(base + path, data=data, method=method, headers=headers)
    try:
        response = HTTP.open(req, timeout=60)
    except HTTPError as exc:
        response = exc
    with response:
        raw = response.read()
        try:
            parsed = json.loads(raw) if raw else {}
        except ValueError:
            parsed = {}
        if response.status != status or (code and parsed.get("errorCode") != code):
            error = parsed.get("errorCode", "") if isinstance(parsed, dict) else ""
            raise RuntimeError(f"{method} {path}: HTTP {response.status} {error}; expected {status} {code or ''}")
        return parsed


def verify_ready(base, admin, version):
    info = request(base, "GET", "/admin/server-info", admin=admin)
    if (info.get("edition"), info.get("version")) != ("demo", version):
        raise RuntimeError(f"Expected AIRouter Demo {version} on {base}")
    consumers = request(base, "GET", "/admin/consumers", admin=admin)["consumers"]
    providers = request(base, "GET", "/admin/providers", admin=admin)["providers"]
    models = request(base, "GET", "/admin/models", admin=admin)["models"]
    # Migrations seed admin catalog rows even though a new consumer's catalog is empty.
    if (
        [consumer["name"] for consumer in consumers] != ["demo"]
        or any(not provider.get("predefined_code") for provider in providers)
        or any(model["name"] == MODEL for model in models)
    ):
        raise RuntimeError("Smoke requires a fresh database, not an existing deployment")


def provision(base, admin, name, routes):
    consumer = request(base, "POST", "/admin/consumers", admin=admin, status=201,
                       body={"name": name, "base_currency": "USD", "is_test": True})
    for priority, (label, kind, url, key) in enumerate(routes, 1):
        provider = request(base, "POST", "/admin/providers", admin=admin, status=201,
                           body={"name": label, "type_id": kind, "base_url": url})
        account = request(base, "POST", "/admin/provider-accounts", admin=admin, status=201,
                          body={"provider_id": provider["id"], "name": label, "api_key": key})
        request(base, "POST", f"/admin/provider-accounts/{account['id']}/sync-catalog", admin=admin)
        request(base, "POST", "/admin/consumer-accounts", admin=admin, status=201,
                body={"provider_account_id": account["id"], "consumer_id": consumer["id"],
                      "priority": priority})
    candidates = [m for m in request(base, "GET", "/admin/models", admin=admin)["models"]
                  if m["name"] == MODEL]
    if len(candidates) != 1:
        raise RuntimeError(f"Expected one canonical fixture model on {base}, got {len(candidates)}")
    request(base, "PUT", f"/admin/consumer-access?consumer_id={consumer['id']}", admin=admin,
            body={"model_ids": [candidates[0]["id"]]})
    models = request(base, "GET", "/v1/models", key=consumer["api_key"])["models"]
    if len(models) != 1 or models[0]["name"] != MODEL:
        raise RuntimeError(f"Consumer on {base} did not receive only the fixture model")
    return consumer["api_key"], models[0]["vendor"]


def chat(base, key, vendor, contract=None):
    body = {
        "vendor": vendor, "model": MODEL, "messages": [{"role": "user", "content": "Fixture"}],
    }
    result = request(base, "POST", "/v1/chat/completions", key=key, body=body)
    if result["choices"][0]["message"]["content"] != RESULT:
        raise RuntimeError(f"No expected backup reply on {base}")
    if contract:
        contract("POST", "/v1/chat/completions", body, "request")
        contract("POST", "/v1/chat/completions", result)


def contract_checker(path, version):
    from openapi_schema_validator import OAS30Validator

    spec = json.loads(path.read_bytes(), parse_float=Decimal)
    if spec["info"]["version"] != version:
        raise ValueError("The candidate and the OpenAPI version differ")

    def check(method, route, value, status=200):
        op = spec["paths"][route][method.lower()]
        part = op["requestBody"] if status == "request" else op["responses"][str(status)]
        schema = part["content"]["application/json"]["schema"]
        validator = OAS30Validator({**schema, "components": spec["components"]})
        # Validate decimal steps on the wire: binary 1.15 / 0.01 is not exactly 115.
        wire_value = json.loads(json.dumps(value), parse_float=Decimal)
        error = next(validator.iter_errors(wire_value), None)
        if error:
            # A validation exception may contain a whole response including keys.
            raise RuntimeError(f"{method} {route} {status}: {error.validator} mismatch at {error.json_path}")
        properties = spec["components"]["schemas"][schema["$ref"].split("/")[-1]]["properties"]
        if not properties.keys() & value.keys() or value.keys() - properties.keys():
            raise RuntimeError(f"{method} {route} {status}: unexpected top-level JSON fields")

    return check


def verify_contract(base, admin, key, check):
    check("GET", "/v1/health", request(base, "GET", "/v1/health"))
    for path in ("/v1/models", "/v1/server-info"):
        check("GET", path, request(base, "GET", path, key=key))
    for path in ("/admin/server-info", "/admin/providers", "/admin/consumers", "/admin/models"):
        check("GET", path, request(base, "GET", path, admin=admin))
    for path, code in (("/v1/models", "INVALID_AUTH"), ("/admin/server-info", "INVALID_ADMIN_KEY")):
        check("GET", path, request(base, "GET", path, status=401, code=code), 401)
    path = "/admin/request-events"
    ledger = request(base, "GET", path + "?status=completed&failover_depth_min=1", admin=admin)
    check("GET", path, ledger)
    if not ledger["request_events"] or any(row["cost_micro"] != 0 for row in ledger["request_events"]):
        raise RuntimeError("Expected a completed failover with zero fixture cost")
    print("PASS live OpenAPI: Public, Consumer, Admin, missing keys and zero-cost failover")


def verify_music_routes(base, key, version, check):
    operations = []
    if version >= (2, 29, 0):
        operations.extend(("cover", "add-vocals", "add-instrumental", "remaster"))
    if version >= (2, 30, 0):
        operations.extend(("replace", "stems"))
    for name in operations:
        path = "/v1/audio/generations/" + name
        # Invalid input exercises the authenticated decoder without creating a paid job.
        for token, status, code in ((None, 401, "INVALID_AUTH"), (key, 400, "INVALID_REQUEST")):
            error = request(base, "POST", path, key=token, body={}, status=status, code=code)
            if check:
                check("POST", path, error, status)
    if operations:
        print(f"PASS {len(operations)} music routes: missing key and invalid input")


def fixture_attempts():
    return request(MOCK, "GET", "/stats")["attempts"]


def verify_failover(attempts):
    if (len(attempts) < 2 or attempts[-1] != ["backup", 200]
            or any(attempt != ["primary", 503] for attempt in attempts[:-1])):
        raise RuntimeError(f"Expected primary 503 before backup 200, got {attempts}")


def verify_examples(key, vendor):
    env = {**os.environ, "AIROUTER_BASE_URL": PARENT + "/v1", "AIROUTER_CONSUMER_KEY": key}
    invocations = [
        ([sys.executable, "example.py", "catalog"], "python"),
        ([sys.executable, "example.py", "chat", "--model", MODEL, "--vendor", vendor], "python"),
        (["go", "run", ".", "catalog"], "go"),
        (["go", "run", ".", "-model", MODEL, "-vendor", vendor, "chat"], "go"),
    ]
    for index, (command, language) in enumerate(invocations):
        r = subprocess.run(command, cwd=ROOT / "examples" / language, env=env,
                           capture_output=True, text=True, timeout=120)
        expected = MODEL if index % 2 == 0 else RESULT
        if r.returncode or expected not in r.stdout:
            raise RuntimeError(f"{language} example {index % 2}: exit {r.returncode} or wrong result")


def verify_standard_chat(base, key, vendor):
    from openai import OpenAI

    payload = {"messages": [{"role": "user", "content": "Fixture"}]}
    with OpenAI(base_url=base + "/v1", api_key=key, timeout=60, max_retries=0) as client:
        answer = client.chat.completions.create(model=MODEL, **payload)
        if answer.choices[0].message.content != RESULT:
            raise RuntimeError("Standard SDK chat did not return the fixture reply")
        with client.chat.completions.create(model=f"{vendor}/{MODEL}", stream=True, **payload) as stream:
            text = "".join(chunk.choices[0].delta.content or "" for chunk in stream if chunk.choices)
        if text != RESULT:
            raise RuntimeError("Standard SDK stream did not return the fixture reply")


def main():
    global PARENT, CHILD, MOCK
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--single", action="store_true", help="Test failover without a child AIRouter")
    parser.add_argument("--examples", action="store_true", help="Also run Python SDK and Go examples")
    parser.add_argument("--contract", type=Path, help="Validate live JSON against the candidate OpenAPI document")
    parser.add_argument("--ports", nargs=3, type=int, metavar=("PARENT", "CHILD", "MOCK"))
    parser.add_argument("--version", required=True, help="Expected demo version")
    args = parser.parse_args()
    if args.ports:
        PARENT, CHILD, MOCK = (f"http://127.0.0.1:{port}" for port in args.ports)
    check = contract_checker(args.contract, args.version) if args.contract else None
    admin = os.environ.get("ADMIN_API_KEY")
    if not admin:
        parser.error("Set ADMIN_API_KEY for the fresh smoke project")
    verify_ready(PARENT, admin, args.version)
    if not args.single:
        verify_ready(CHILD, admin, args.version)
    if fixture_attempts():
        raise RuntimeError("Fixture must not have prior chat calls")
    providers = request(PARENT, "GET", "/admin/providers", admin=admin)["providers"]
    apimart = next(row for row in providers if row.get("predefined_code") == "apimart")
    version = tuple(map(int, args.version.split(".")))
    modern = version >= (2, 28, 0)
    if modern:
        provider_flags = {row.get("predefined_code"): row.get("available_in_edition") for row in providers}
        if provider_flags.get("apimart") is not False or provider_flags.get("deepseek") is not True:
            raise RuntimeError("Demo provider catalog disagrees with the account edition gate")
        with HTTP.open(PARENT + "/providers", timeout=15) as page:
            if page.status != 200 or page.headers.get_content_type() != "text/html":
                raise RuntimeError("Direct admin URL did not return the web panel")
        for path in ("/admin/no-such-route", "/v1/no-such-route", "/missing.js"):
            request(PARENT, "GET", path, admin=admin, status=404)
    denied = request(PARENT, "POST", "/admin/provider-accounts", admin=admin, status=409,
                     code="PROVIDER_NOT_IN_EDITION",
                     body={"provider_id": apimart["id"], "name": "fixture-denied", "api_key": "not-a-key"})
    if check:
        check("POST", "/admin/provider-accounts", denied, 409)
    request(PARENT, "POST", f"/admin/providers/{apimart['id']}/pricing-unit-repair",
            admin=admin, status=404, body={})
    print("PASS demo edition: registered restriction (409) and absent Full-only route (404)")
    direct_base = PARENT if args.single else CHILD
    key, vendor = provision(direct_base, admin, "fixture-direct", [
        ("fixture-backup", 6, "http://mock:8000/backup/v1", "not-a-key"),
        ("fixture-primary", 6, "http://mock:8000/primary/v1", "not-a-key"),
    ])
    verify_music_routes(direct_base, key, version, check)
    chat(direct_base, key, vendor, check)
    direct = fixture_attempts()
    verify_failover(direct)
    if check:
        verify_contract(direct_base, admin, key, check)
    print(f"PASS failover: {len(direct) - 1} primary 503 attempt(s), then backup 200")
    if not args.single:
        key, vendor = provision(PARENT, admin, "fixture-parent", [
            ("fixture-child", 7, "http://child:8080", key),
        ])
        chat(PARENT, key, vendor)
        if ["backup", 200] not in fixture_attempts()[len(direct):]:
            raise RuntimeError("Parent chat did not reach the child and backup fixture")
        print("PASS chain: parent -> child -> fixture")
    if args.examples:
        verify_examples(key, vendor)
        print("PASS Python and Go examples")
        if modern:
            verify_standard_chat(PARENT, key, vendor)
            print("PASS standard OpenAI SDK chat and stream without vendor")


if __name__ == "__main__":
    main()
