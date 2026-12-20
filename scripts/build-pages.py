"""Build a self-contained Swagger UI site from the committed API document."""

import argparse
import hashlib
from io import BytesIO
from pathlib import Path
import shutil
import tarfile
from urllib.request import urlopen


ROOT = Path(__file__).resolve().parents[1]
URL = "https://registry.npmjs.org/swagger-ui-dist/-/swagger-ui-dist-5.36.0.tgz"
SHA256 = "685a2b38b5d6eab2dbc096a8596db11cc7409cdb671d2e3bec8f9b017d0d566b"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path, help="New directory outside docs/")
    parser.add_argument("--archive", type=Path, help="Use a cached npm archive")
    args = parser.parse_args()
    if args.archive:
        data = args.archive.read_bytes()
    else:
        with urlopen(URL, timeout=45) as response:
            data = response.read()
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise SystemExit("Swagger UI archive checksum mismatch")
    dest = args.destination
    dest.mkdir(parents=True)
    with tarfile.open(fileobj=BytesIO(data), mode="r:gz") as package:
        for name in ("swagger-ui-bundle.js", "swagger-ui.css", "swagger-ui-bundle.js.LICENSE.txt", "LICENSE", "NOTICE"):
            with package.extractfile("package/" + name) as asset:
                (dest / name).write_bytes(asset.read())
    for name in ("index.html", "reference.js"):
        shutil.copyfile(ROOT / "docs/swagger" / name, dest / name)
    shutil.copyfile(ROOT / "docs/openapi.yaml", dest / "openapi.yaml")


if __name__ == "__main__":
    main()
