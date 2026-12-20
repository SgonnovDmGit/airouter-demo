import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from openapi_wire import attach
from registry import DOCKER_HUB, GHCR, publish
from release import ROOT, main, update_versions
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
