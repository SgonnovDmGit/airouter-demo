"""Exercise a fresh demo Compose project without making paid provider calls."""

import argparse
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


def chat(base, key, vendor):
    result = request(base, "POST", "/v1/chat/completions", key=key, body={
        "vendor": vendor, "model": MODEL, "messages": [{"role": "user", "content": "Fixture"}],
    })
    if result["choices"][0]["message"]["content"] != RESULT:
        raise RuntimeError(f"No expected backup reply on {base}")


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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--single", action="store_true", help="Test failover without a child AIRouter")
    parser.add_argument("--examples", action="store_true", help="Also run Python SDK and Go examples")
    parser.add_argument("--version", required=True, help="Expected demo version")
    args = parser.parse_args()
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
    modern = tuple(map(int, args.version.split("."))) >= (2, 28, 0)
    if modern:
        provider_flags = {row.get("predefined_code"): row.get("available_in_edition") for row in providers}
        if provider_flags.get("apimart") is not False or provider_flags.get("deepseek") is not True:
            raise RuntimeError("Demo provider catalog disagrees with the account edition gate")
        with HTTP.open(PARENT + "/providers", timeout=15) as page:
            if page.status != 200 or page.headers.get_content_type() != "text/html":
                raise RuntimeError("Direct admin URL did not return the web panel")
        for path in ("/admin/no-such-route", "/v1/no-such-route", "/missing.js"):
            request(PARENT, "GET", path, admin=admin, status=404)
    request(PARENT, "POST", "/admin/provider-accounts", admin=admin, status=409,
            code="PROVIDER_NOT_IN_EDITION",
            body={"provider_id": apimart["id"], "name": "fixture-denied", "api_key": "not-a-key"})
    request(PARENT, "POST", f"/admin/providers/{apimart['id']}/pricing-unit-repair",
            admin=admin, status=404, body={})
    print("PASS demo edition: registered restriction (409) and absent Full-only route (404)")
    direct_base = PARENT if args.single else CHILD
    key, vendor = provision(direct_base, admin, "fixture-direct", [
        ("fixture-backup", 6, "http://mock:8000/backup/v1", "not-a-key"),
        ("fixture-primary", 6, "http://mock:8000/primary/v1", "not-a-key"),
    ])
    chat(direct_base, key, vendor)
    direct = fixture_attempts()
    verify_failover(direct)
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
