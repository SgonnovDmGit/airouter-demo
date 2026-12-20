"""Compare the published demo indexes and optionally copy the pinned notices."""

import argparse
import json
from pathlib import Path
import re
import subprocess

from registry import DIGEST, DOCKER_HUB, GHCR, NOTICE, verify_public

REQUIRED_PLATFORMS = {("linux", "amd64"), ("linux", "arm64")}
RELEASE_TAG = re.compile(r"\d+\.\d+\.\d+(?:-admin\.\d+\.\d+\.\d+)?", re.ASCII)


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True).strip()


def describe(image):
    index = json.loads(docker("buildx", "imagetools", "inspect", image, "--format", "{{json .Manifest}}"))
    digest = index.get("digest")
    if not digest or not DIGEST.fullmatch(digest):
        raise ValueError(f"{image}: missing or invalid index digest")
    platforms = {tuple(entry.get("platform", {}).get(key) for key in ("os", "architecture"))
                 for entry in index.get("manifests", [])}
    if not REQUIRED_PLATFORMS <= platforms:
        missing = REQUIRED_PLATFORMS - platforms
        raise ValueError(f"{image}: missing {', '.join('/'.join(pair) for pair in sorted(missing))}")
    return digest


def copy_notices(image, path):
    if path.exists():
        raise ValueError(f"Refusing to overwrite {path}; choose an unused path")
    container = docker("create", image)
    try:
        docker("cp", f"{container}:{NOTICE}", str(path))
        if not path.is_file() or not path.stat().st_size:
            raise ValueError(f"Missing or empty notice: {path}")
    finally:
        docker("rm", container)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version", help="Published image tag: X.Y.Z or X.Y.Z-admin.A.B.C")
    parser.add_argument("--notices", type=Path, help="Copy notices to a new file (needs Docker Engine)")
    parser.add_argument("--anonymous", metavar="SHA256", help="Download both indexes and all blobs without credentials")
    parser.add_argument("--regctl", default="regctl")
    args = parser.parse_args()
    if not RELEASE_TAG.fullmatch(args.version):
        parser.error("Use a released X.Y.Z or X.Y.Z-admin.A.B.C tag, not edge, latest or a commit")
    primary, mirror = (f"{registry}:{args.version}" for registry in (DOCKER_HUB, GHCR))
    if args.anonymous:
        if not DIGEST.fullmatch(args.anonymous) or args.notices:
            parser.error("Use --anonymous sha256:<64 hex digits> without --notices")
        executable = str(Path(args.regctl).resolve()) if args.regctl != "regctl" else args.regctl
        verify_public(args.version, args.anonymous, executable)
        return
    digest, mirror_digest = describe(primary), describe(mirror)
    if digest != mirror_digest:
        raise SystemExit(f"Indexes differ: Docker Hub {digest}; GHCR {mirror_digest}")
    pin = f"{primary}@{digest}"
    print(f"Matched Linux amd64/arm64 index: {digest}")
    if args.notices:
        copy_notices(pin, args.notices)
        print(f"Notices copied to {args.notices}")
    print(f"image: {pin}")


if __name__ == "__main__":
    main()
