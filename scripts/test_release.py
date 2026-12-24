from datetime import date
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from openapi_wire import attach
from registry import DOCKER_HUB, GHCR, inspect_layout, publish
from release import ROOT, main, release_notes, update_versions
from smoke import contract_checker


TAG = "1.2.3-admin.4.5.6"
SOURCE = "ocidir://candidate:" + TAG
ACCEPTED = "sha256:" + "a" * 64
HUB = DOCKER_HUB + ":" + TAG
MIRROR = GHCR + ":" + TAG


class RegistryStub:
    def __init__(self, images):
        self.images = {SOURCE: ACCEPTED, "ocidir://candidate@" + ACCEPTED: ACCEPTED, **images}
        self.writes = []

    def digest(self, image, allow_missing=False):
        if allow_missing and image not in self.images:
            return None
        return self.images[image]

    def run(self, action, command, source, dest):
        if (action, command) != ("image", "copy"):
            raise AssertionError("Unexpected operation")
        self.writes.append(dest)
        self.images[dest] = self.images[source]


class Publication(unittest.TestCase):
    def test_imported_tags_must_reference_one_verified_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            layout = Path(tmp)
            blobs = layout / "blobs" / "sha256"
            blobs.mkdir(parents=True)

            def store(value):
                data = json.dumps(value).encode()
                digest = hashlib.sha256(data).hexdigest()
                (blobs / digest).write_bytes(data)
                return {"digest": "sha256:" + digest, "size": len(data)}

            manifests = []
            for arch in ("amd64", "arm64"):
                platform = {"architecture": arch, "os": "linux"}
                image = store({"config": store(platform), "layers": []})
                manifests.append({**image, "platform": platform})
            index = store({"manifests": manifests})
            refs = [{**index, "annotations": {"org.opencontainers.image.ref.name": name}}
                    for name in ("candidate", TAG)]
            path = layout / "index.json"
            path.write_text(json.dumps({"manifests": refs}))
            self.assertEqual(inspect_layout(layout)[0], index["digest"])
            for change in ({"digest": ACCEPTED}, {"size": 1}):
                path.write_text(json.dumps({"manifests": [refs[0], {**refs[1], **change}]}))
                with self.assertRaisesRegex(ValueError, "one distinct OCI index"):
                    inspect_layout(layout)

    def test_bilingual_notes_select_one_tag_and_keep_the_publication_date(self):
        def entry(text):
            return (f"## [Unreleased]\n\nFuture\n\n## [Image {TAG}]\n\n{text}\n\n"
                    "## [Image 1.0.0-admin.1.0.0] — 2025-05-15\n\nEarlier")

        logs = {"Changelog.md": entry("[Upgrade](docs/updating.md)"),
                "Changelog.ru.md": entry("[Обновление](docs/updating.md)")}
        draft, notes = release_notes(logs, TAG, ACCEPTED)
        self.assertEqual(draft, logs)
        self.assertNotIn("Future", notes)
        self.assertNotIn("Earlier", notes)
        self.assertIn("Обновление", notes)
        self.assertEqual(notes.count(f"/blob/{TAG}/docs/updating.md"), 2)
        self.assertIn(HUB, notes)
        self.assertIn(ACCEPTED, notes)
        dated, _ = release_notes(logs, TAG, ACCEPTED, date(2026, 1, 1))
        self.assertTrue(all("2026-01-01" in text for text in dated.values()))
        self.assertEqual(release_notes(dated, TAG, ACCEPTED, date(2026, 1, 2)), (dated, notes))
        for bad in (entry(""), entry("Other").replace(TAG, "1.2.4-admin.4.5.6"), entry("Other") * 2):
            with self.assertRaises(ValueError):
                release_notes({**logs, "Changelog.ru.md": bad}, TAG, ACCEPTED)

    def test_readmes_follow_compose_and_preserve_localized_copy(self):
        compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
        tag = compose.split(DOCKER_HUB + ":")[1].split("@")[0]
        server, admin = tag.split("-admin.")
        for name in ("README.md", "README.ru.md"):
            with self.subTest(name=name):
                text = (ROOT / name).read_text(encoding="utf-8")
                self.assertEqual(update_versions(text, server, admin), text)
                changed = update_versions(text, "3.1.7", "2.0.9")
                self.assertIn("`3.1.7`", changed)
                self.assertIn("`2.0.9`", changed)
                self.assertEqual(update_versions(changed, server, admin), text)
        with self.assertRaises(ValueError):
            update_versions("# Demo\n", server, admin)

    def test_conflict_on_second_destination_prevents_first_write(self):
        reg = RegistryStub({MIRROR: "sha256:" + "b" * 64})
        with self.assertRaisesRegex(ValueError, "replace existing"):
            publish(reg, SOURCE, TAG, ACCEPTED, (DOCKER_HUB, GHCR))
        self.assertEqual(reg.writes, [])

    def test_partial_rerun_fills_only_the_gap(self):
        reg = RegistryStub({HUB: ACCEPTED})
        for _ in range(2):
            publish(reg, SOURCE, TAG, ACCEPTED, (DOCKER_HUB, GHCR))
        self.assertEqual(reg.writes, [MIRROR])

    def test_lookup_error_is_not_an_empty_tag(self):
        reg = RegistryStub({})
        with patch.object(reg, "digest", side_effect=[ACCEPTED, None, RuntimeError("unauthorized")]):
            with self.assertRaisesRegex(RuntimeError, "unauthorized"):
                publish(reg, SOURCE, TAG, ACCEPTED, (DOCKER_HUB, GHCR))
        self.assertFalse(reg.writes)

    def test_tag_appears_during_preflight(self):
        reg = RegistryStub({})
        with patch.object(reg, "digest", side_effect=[ACCEPTED, None, "sha256:" + "b" * 64]):
            with self.assertRaisesRegex(ValueError, "replace existing"):
                publish(reg, SOURCE, TAG, ACCEPTED, (DOCKER_HUB,))
        self.assertFalse(reg.writes)

    def test_no_publish_without_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            args = ["release.py", "1.2.3", "4.5.6", "--sha256", "a" * 64, "--assets", tmp,
                    "--server-repo", tmp, "--archive", str(Path(tmp) / "candidate.tar"), "--publish", ACCEPTED]
            with patch("sys.argv", args), patch("sys.stderr"), patch("release.publish") as copy:
                with self.assertRaises(SystemExit) as exit_code:
                    main()
                self.assertEqual(exit_code.exception.code, 2)
                copy.assert_not_called()


class Snapshot(unittest.TestCase):
    def test_long_prompt_pricing_and_reset(self):
        path = ROOT / "docs/openapi.yaml"
        spec = json.loads(path.read_bytes())
        version = spec["info"]["version"]
        if tuple(map(int, version.split("."))) < (2, 31, 0):
            self.skipTest("The pinned server predates long-prompt pricing")
        base = "/admin/consumer-model-sell"
        reset = spec["paths"][base + "/long-prompt-multiplier"]["delete"]
        self.assertEqual(reset["security"], [{"AdminKey": []}])
        self.assertEqual({p["name"] for p in reset["parameters"]}, {"consumer_id", "model_id"})
        for param in reset["parameters"]:
            self.assertEqual(param["in"], "query")
            self.assertTrue(param["required"])
            self.assertEqual(param["schema"]["format"], "uuid")
        self.assertNotIn("requestBody", reset)
        self.assertNotIn("content", reset["responses"]["204"])
        self.assertTrue({"400", "401", "500"} <= reset["responses"].keys())
        check = contract_checker(path, version)
        for field, valid, invalid in (
            ("long_prompt_multiplier", [1, 1.15, 100], [None, "1.15", 0.99, 1.001, 100.01]),
            ("sell_video_anchor", ["first", "max"], ["min", None]),
        ):
            for value in valid:
                check("PATCH", base, {field: value}, "request")
            for value in invalid:
                with self.subTest(field=field, value=value), self.assertRaisesRegex(RuntimeError, field):
                    check("PATCH", base, {field: value}, "request")

    def test_music_operations_and_async_results(self):
        path = ROOT / "docs/openapi.yaml"
        spec = json.loads(path.read_bytes())
        if tuple(map(int, spec["info"]["version"].split("."))) < (2, 30, 0):
            self.skipTest("The pinned server predates track editing")
        check = contract_checker(path, spec["info"]["version"])
        base = "/v1/audio/generations/"
        upload = {"vendor": "suno", "model": "suno-v6", "audio": "https://example.org/my.mp3"}
        track = {"track_id": "26682159-45fc-4966-883a-da8bb63bc629"}
        for operation, body in (
            ("cover", {**upload, "lyrics": "My song"}), ("cover", {**track, "instrumental": True}),
            ("add-vocals", {**upload, "prompt": "A summer song"}), ("add-instrumental", upload),
            ("remaster", {**upload, "variation": "high"}), ("stems", track),
            ("replace", {**track, "start_s": 0, "end_s": 1.5, "seed": 0}),
        ):
            with self.subTest(operation=operation, body=body):
                check("POST", base + operation, body, "request")
                check("POST", base + operation, {"request_id": track["track_id"], "status": "pending"}, 202)
        for operation, body in (
            ("cover", {**upload, **track, "instrumental": True}), ("cover", {**track, "instrumental": False}),
            ("cover", {**track, "model": "suno", "prompt": "Hello"}), ("add-vocals", upload),
            ("add-vocals", {**upload, "lyrics": "Text", "prompt": "Hello"}),
            ("remaster", {**upload, "variation": "light"}), ("add-instrumental", {**upload, "lyrics": "Text"}),
            ("replace", {**track, "end_s": 2}), ("replace", {**track, "start_s": -1, "end_s": 2}),
            ("stems", {**track, "vendor": "google"}), ("extend", {**track, "continue_at": 1, "extend_seconds": 165}),
        ):
            with self.subTest(operation=operation, body=body), self.assertRaises(RuntimeError):
                check("POST", base + operation, body, "request")
        result = {"data": [{"stem": "vocals", "mime_type": "audio/mp4", "b64_json": "AAAA"}],
                  "parameters_ignored": {"strength": {"requested": 0.4, "reason": "route_cannot_carry"}}}
        check("POST", base + "stems", result)
        result["parameters_ignored"]["strength"]["requested"] = "0.4"
        with self.assertRaisesRegex(RuntimeError, "strength"):
            check("POST", base + "stems", result)

    def test_no_unreviewed_route(self):
        with self.assertRaisesRegex(ValueError, "Review new routes"):
            attach({"paths": {"/v1/unreviewed": {"post": {}}}},
                   {"ErrorResponse": {"errorCode": "string", "errorMessage": "string"}})

    def test_nested_chat_and_edition_error(self):
        path = ROOT / "docs/openapi.yaml"
        check = contract_checker(path, json.loads(path.read_bytes())["info"]["version"])
        message = {"role": "user", "content": [{"type": "text", "text": "Hello"}]}
        payload = {"model": "fixture-chat", "messages": [message]}
        check("POST", "/v1/chat/completions", payload, "request")
        message["content"] = 42
        with self.assertRaisesRegex(RuntimeError, "messages"):
            check("POST", "/v1/chat/completions", payload, "request")
        error = {"errorCode": "PROVIDER_NOT_IN_EDITION", "errorMessage": "Unavailable", "data": {"edition": "demo"}}
        check("POST", "/admin/provider-accounts", error, 409)
        error["data"]["edition"] = False
        with self.assertRaisesRegex(RuntimeError, "edition"):
            check("POST", "/admin/provider-accounts", error, 409)


if __name__ == "__main__":
    unittest.main()
