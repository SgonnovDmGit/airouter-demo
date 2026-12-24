"""Registry operations shared by release preparation and anonymous verification."""

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile


DOCKER_HUB = "docker.io/sgonnov/airouter-demo-release"
GHCR = "ghcr.io/sgonnovdmgit/airouter-demo-release"
PLATFORMS = {"linux/amd64", "linux/arm64"}
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
NOTICE = "/usr/share/doc/airouter/THIRD_PARTY_LICENSES"


class Registry:
    def __init__(self, directory, executable="regctl"):
        self.directory = Path(directory).resolve()
        self.executable = executable
        self.env = dict(os.environ, DOCKER_CONFIG=str(self.directory),
                        REGCTL_CONFIG=str(self.directory / "regctl.json"))

    def run(self, *args, password=None, allow_missing=False):
        result = subprocess.run(
            [self.executable, *args], cwd=self.directory, env=self.env, capture_output=True,
            input=(password + "\n").encode() if password else b"", timeout=1800,
        )
        if result.returncode:
            message = result.stderr.decode(errors="replace").lower()
            if allow_missing and ("manifest unknown" in message or "manifest_unknown" in message
                                  or "not found [http 404]" in message):
                return None
            status = re.search(r"\b[45]\d\d\b", message)
            detail = "HTTP " + status[0] if status else "registry operation failed"
            if "unauthorized" in message:
                detail = "unauthorized"
            raise RuntimeError(f"regctl {' '.join(args[:3])}: {detail}")
        return result.stdout

    def digest(self, image, allow_missing=False):
        raw = self.run("image", "digest", image, allow_missing=allow_missing)
        if raw is None:
            return None
        digest = raw.decode().strip()
        if not DIGEST.fullmatch(digest):
            raise ValueError(f"{image}: invalid index digest")
        return digest

    def pull(self, image, expected):
        if self.digest(image) != expected:
            raise ValueError(f"{image}: unexpected tag digest")
        source = image.split(":")[0] + "@" + expected
        self.run("image", "copy", source, "ocidir://download:accepted")
        digest, _ = inspect_layout(self.directory / "download")
        if digest != expected or self.digest(image) != expected:
            raise ValueError(f"{image}: anonymous copy changed the digest")
        print(f"PASS anonymous linux/amd64 + linux/arm64: {image}@{digest}")


def inspect_layout(layout, labels=None):
    def blob(descriptor, *, layer=False):
        digest = descriptor["digest"]
        if not DIGEST.fullmatch(digest):
            raise ValueError("Invalid blob digest")
        path = layout / "blobs" / "sha256" / digest[7:]
        checksum = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                checksum.update(chunk)
        if checksum.hexdigest() != digest[7:] or path.stat().st_size != descriptor["size"]:
            raise ValueError(f"Corrupt blob: {digest}")
        if not layer:
            return json.loads(path.read_bytes())

    # regctl can keep the archive's "candidate" tag alongside the release tag.
    refs = json.loads((layout / "index.json").read_bytes())["manifests"]
    if len({(ref["digest"], ref["size"], ref.get("mediaType")) for ref in refs}) != 1:
        raise ValueError("Expected one distinct OCI index")
    index = refs[0]
    configs = {}
    for entry in blob(index)["manifests"]:
        image = blob(entry)
        config = blob(image["config"])
        platform = config["os"] + "/" + config["architecture"]
        if platform in configs or platform != entry["platform"]["os"] + "/" + entry["platform"]["architecture"]:
            raise ValueError(f"Unexpected or repeated platform {platform}")
        if labels:
            settings = config["config"]
            if not labels.items() <= settings.get("Labels", {}).items():
                raise ValueError(f"{platform}: unexpectedly labelled candidate")
            if settings.get("User") != "airouter" or not settings.get("Healthcheck", {}).get("Test"):
                raise ValueError(f"{platform}: unexpected runtime user or missing health check")
        configs[platform] = image["config"]["digest"]
        for layer in image["layers"]:
            blob(layer, layer=True)
    if configs.keys() != PLATFORMS:
        raise ValueError(f"Unexpected platforms: {sorted(configs)}")
    return index["digest"], configs


def verify_public(tag, expected, executable="regctl", targets=(DOCKER_HUB, GHCR)):
    for target in targets:
        with tempfile.TemporaryDirectory() as tmp:
            Registry(tmp, executable).pull(f"{target}:{tag}", expected)


def publish(registry, source, tag, digest, targets):
    if registry.digest(source) != digest:
        raise ValueError("The local candidate changed")
    destinations = [f"{target}:{tag}" for target in targets]

    def unused(dest):
        current = registry.digest(dest, allow_missing=True)
        if current and current != digest:
            raise ValueError(f"Refusing to replace existing tag: {dest}")
        return current is None

    # Preflight all destinations before writing even one. Recheck before each copy.
    pending = [dest for dest in destinations if unused(dest)]
    for dest in pending:
        if unused(dest):
            registry.run("image", "copy", source.rsplit(":", 1)[0] + "@" + digest, dest)
    for dest in destinations:
        if registry.digest(dest) != digest:
            raise ValueError(f"{dest}: published digest differs")
