"""Prepare one manual AIRouter Demo update. Only --publish writes to registries."""

import argparse
from datetime import date
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import tarfile
import tempfile

from registry import DIGEST, DOCKER_HUB, GHCR, NOTICE, Registry, inspect_layout, publish, verify_public


ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
VERSION = r"[0-9]+\.[0-9]+\.[0-9]+"
PIN = re.compile(re.escape(DOCKER_HUB) + rf":{VERSION}-admin\.{VERSION}@sha256:[a-f0-9]{{64}}")


def run(*cmd, **kwargs):
    return subprocess.run(cmd, check=True, **kwargs)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def credential(name):
    if os.getenv(name):
        return os.environ[name]
    path = ROOT / ".env"
    if path.exists():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            key, sep, value = line.partition("=")
            if sep and key.strip().removeprefix("export ") == name and value.strip():
                return value.strip().strip("'\"")
    raise ValueError(f"Missing {name}")


def stage_server(args, work, revision):
    src = work / "src"
    src.mkdir()
    # Export only tracked build inputs at the selected commit, not a working tree.
    with tempfile.TemporaryFile() as archive:
        run("git", "-C", args.server_repo, "archive", revision, "cmd/airouter", "internal",
            "go.mod", "go.sum", "migrations", "tests", "scripts/demo-admin-web.py",
            "scripts/demo-admin-web.pin", "scripts/demo-image-scan.sh", "scripts/demo-image-smoke.sh",
            "scripts/demo-third-party-licenses.sh", "Dockerfile.demo", ".dockerignore",
            stdout=archive)
        archive.seek(0)
        with tarfile.open(fileobj=archive) as tar:
            for member in tar:
                if member.isdir():
                    continue
                dest = (src / member.name).resolve()
                if not member.isfile() or not dest.is_relative_to(src):
                    raise ValueError("Unexpected entry in server archive")
                dest.parent.mkdir(parents=True, exist_ok=True)
                with tar.extractfile(member) as source, dest.open("xb") as output:
                    shutil.copyfileobj(source, output)
    main = (src / "cmd/airouter/main.go").read_text(encoding="utf-8")
    if not re.search(rf'(?m)^\s*version\s*=\s*"{re.escape(args.server)}"', main):
        raise ValueError("Server source version does not match the selected tag")
    assets = args.assets
    if assets is None:
        assets = work / "assets"
        assets.mkdir()
        name = f"admin-web-v{args.admin}.zip"
        run("gh", "release", "download", "v" + args.admin, "--repo", args.admin_repo,
            "--pattern", name, "--pattern", name + ".sha256", "--dir", assets,
            env=dict(os.environ, GH_TOKEN=credential("GH_TOKEN")))
    run(sys.executable, src / "scripts/demo-admin-web.py", "--version", args.admin,
        "--sha256", args.sha256, "--from-dir", assets, cwd=src)
    (src / "scripts/demo-admin-web.pin").write_text(
        json.dumps({"version": args.admin, "sha256": args.sha256}) + "\n", encoding="ascii")


def stage_contract(args, work, revision):
    demo = work / "demo"
    demo.mkdir()
    candidate = demo / "openapi.yaml"
    run(sys.executable, SCRIPTS / "generate-openapi.py", args.server_repo, revision,
        "--version", args.server, "--output", candidate)
    run(sys.executable, "-m", "openapi_spec_validator", candidate)
    previous = json.loads((ROOT / "docs/openapi.yaml").read_bytes())
    current = json.loads(candidate.read_bytes())

    def operations(doc):
        return {f"{m.upper()} {p}": op for p, ms in doc["paths"].items() for m, op in ms.items()}

    for title, old, new in (("Operations", operations(previous), operations(current)),
                            ("Schemas", previous["components"]["schemas"], current["components"]["schemas"])):
        print(title, "added:", sorted(new.keys() - old.keys()), "removed:", sorted(old.keys() - new.keys()),
              "changed:", sorted(key for key in old.keys() & new.keys() if old[key] != new[key]))
    for pattern in ("docker-compose*.yml", "scripts/smoke.py", "scripts/mock-upstream.py",
                    "examples/python/example.py", "examples/go/*.go", "examples/go/go.mod"):
        for file in ROOT.glob(pattern):
            dest = demo / file.relative_to(ROOT)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(file, dest)
    shutil.copyfile(SCRIPTS / "release-worker.sh", work / "worker.sh")
    return candidate


def worker(host, work, action, *args):
    if not host:
        run("bash", "worker.sh", action, *args, cwd=work)
        return
    # Use a trusted SSH config alias. Neither GitHub nor registry credentials go to the worker.
    ssh = ["ssh", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes", host]
    remote = subprocess.check_output([*ssh, "umask 077; mktemp -d /tmp/airouter.XXXXXXXX"], text=True).strip()
    if not re.fullmatch(r"/tmp/airouter\.[A-Za-z0-9]{8}", remote):
        raise ValueError("Unexpected remote staging directory")
    print("Private worker directory:", remote)
    with tempfile.TemporaryFile() as stream:
        with tarfile.open(fileobj=stream, mode="w:gz") as tar:
            for name in (["worker.sh", "src"] if action == "build" else ["worker.sh", "src", "demo", "tested.tar"]):
                tar.add(work / name, arcname=name)
        stream.seek(0)
        run(*ssh, f"cd {remote} && tar xzf -", stdin=stream)
    run(*ssh, f"cd {remote} && bash worker.sh {action} " + " ".join(args))
    if action == "build":
        with (work / "candidate.tar").open("xb") as output:
            run(*ssh, f"cat {remote}/candidate.tar", stdout=output)


def update_versions(text, server, admin):
    pattern = rf"(?m)^(\[\*\*[^`\n]+)`{VERSION}`([^`\n]+)`{VERSION}`(\*\*\]\(docker-compose\.yml\))"
    updated, count = re.subn(pattern, rf"\g<1>`{server}`\g<2>`{admin}`\g<3>", text)
    if count != 1:
        raise ValueError("Expected one server and panel version line linked to Compose in each README")
    return updated


def release_notes(logs, tag, digest, published=None):
    """Use only the matching image sections, never unrelated Unreleased notes."""
    project = "https://github.com/SgonnovDmGit/airouter-demo"
    root = f"{project}/blob/{tag}/"
    hub = "https://hub.docker.com/r/" + DOCKER_HUB.removeprefix("docker.io/")
    headings = r"(?m)^## \[Image ([^\]]+)\](?: — (\d{4}-\d{2}-\d{2}))?$"
    sections = []
    history = None
    dated = {}
    for name, title, link, archive in (
        ("Changelog.md", "What's new", "[Run with Docker Compose](README.md#quick-start-with-a-hosted-provider)",
         "GitHub's Source code archives contain setup files and examples, not the AIRouter executable."),
        ("Changelog.ru.md", "Что нового", "[Запустить через Docker Compose](README.ru.md#быстрый-старт-с-облачным-провайдером)",
         "В архивах Source code на GitHub лежат файлы для запуска и примеры, а не исполняемый файл AIRouter."),
    ):
        text = logs[name]
        entries = re.findall(headings, text)
        if history is not None and entries != history:
            raise ValueError("English and Russian image tags or dates differ")
        history = entries
        matches = [m for m in re.finditer(headings, text) if m[1] == tag]
        if len(matches) != 1:
            raise ValueError(f"Expected one '## [Image {tag}]' section in {name}")
        match = matches[0]
        body = re.split(r"(?m)^## ", text[match.end():], maxsplit=1)[0].strip()
        if not body:
            raise ValueError(f"Empty release notes for {tag} in {name}")
        if published and not match[2]:
            text = text[:match.end()] + f" — {published.isoformat()}" + text[match.end():]
        dated[name] = text
        # Relative links on a GitHub Release must refer to the selected tag, not main.
        section = f"**{link}** · [Docker Hub]({hub})\n\n## {title}\n\n{body}\n\n{archive}"
        sections.append(re.sub(r"\]\((?![a-zA-Z]+:|#)", "](" + root, section))
    sections.append(f"`{DOCKER_HUB}:{tag}` · `linux/amd64` / `linux/arm64`\n\nOCI index: `{digest}`")
    return dated, "\n\n---\n\n".join(sections) + "\n"


def review_files(work, tag, digest, spec, notices, published=None):
    review = work / "review"
    (review / "docs").mkdir(parents=True)
    compose, count = PIN.subn(f"{DOCKER_HUB}:{tag}@{digest}", (ROOT / "docker-compose.yml").read_text())
    if count != 1:
        raise ValueError("Expected exactly one pinned Docker Hub image")
    (review / "docker-compose.yml").write_text(compose, encoding="utf-8", newline="\n")
    shutil.copyfile(spec, review / "docs/openapi.yaml")
    shutil.copyfile(notices, review / "THIRD_PARTY_LICENSES")
    server, admin = tag.split("-admin.")
    for name in ("README.md", "README.ru.md"):
        updated = update_versions((ROOT / name).read_text(encoding="utf-8"), server, admin)
        (review / name).write_text(updated, encoding="utf-8", newline="\n")
    chain = (ROOT / "docs/chain.md").read_text(encoding="utf-8")
    chain, count = re.subn(r"scripts/smoke\.py --version " + VERSION, f"scripts/smoke.py --version {server}", chain)
    if count != 2:
        raise ValueError("Review smoke instructions before changing the image pin")
    (review / "docs/chain.md").write_text(chain, encoding="utf-8", newline="\n")
    logs = {name: (ROOT / name).read_text(encoding="utf-8") for name in ("Changelog.md", "Changelog.ru.md")}
    logs, notes = release_notes(logs, tag, digest, published)
    for name, text in logs.items():
        (review / name).write_text(text, encoding="utf-8", newline="\n")
    (work / "github-release.md").write_text(notes, encoding="utf-8", newline="\n")
    return review


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("server")
    parser.add_argument("admin")
    parser.add_argument("--sha256", required=True, help="Trusted SHA-256 of the admin ZIP")
    parser.add_argument("--server-repo", type=Path, required=True, help="Local repository with the server tag")
    panel = parser.add_mutually_exclusive_group(required=True)
    panel.add_argument("--assets", type=Path, help="Local ZIP and .sha256 directory")
    panel.add_argument("--admin-repo", help="Owner/repository for gh release download")
    parser.add_argument("--worker", help="SSH config alias for a trusted Linux Docker builder")
    parser.add_argument("--regctl", default="regctl")
    parser.add_argument("--archive", type=Path, help="Check an existing OCI archive instead of rebuilding")
    parser.add_argument("--prepare-only", action="store_true", help="Check inputs and schemas without Docker")
    parser.add_argument("--publish", metavar="DIGEST", help="Publish a previously reviewed --archive at this digest")
    parser.add_argument("--reviewed-spec", type=Path, help="OpenAPI snapshot reviewed during the probe")
    parser.add_argument("--with-ghcr", action="store_true", help="Also require a public GHCR mirror")
    args = parser.parse_args()
    if not all(re.fullmatch(VERSION, v) for v in (args.server, args.admin)) or not re.fullmatch("[a-f0-9]{64}", args.sha256):
        parser.error("Expected X.Y.Z versions and 64 lowercase SHA-256 hex digits")
    if args.worker is not None and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", args.worker):
        parser.error("Use an SSH config alias")
    if args.admin_repo is not None and not re.fullmatch(r"[\w.-]+/[\w.-]+", args.admin_repo):
        parser.error("Use owner/repository for --admin-repo")
    if args.publish is not None and (not DIGEST.fullmatch(args.publish) or not args.archive
                                     or not args.reviewed_spec or args.prepare_only):
        parser.error("--publish needs --archive, --reviewed-spec and sha256:<digest>; preparation cannot publish")
    if args.assets:
        args.assets = args.assets.resolve()
    if args.regctl != "regctl":
        args.regctl = str(Path(args.regctl).resolve())
    args.server_repo = args.server_repo.resolve()
    revision = subprocess.check_output(["git", "-C", args.server_repo, "rev-parse", "--verify",
                                        f"refs/tags/v{args.server}^{{commit}}"], text=True).strip()
    tag = f"{args.server}-admin.{args.admin}"
    scratch = ROOT / ".scratch"
    scratch.mkdir(exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix=tag + "-", dir=scratch))
    print("Private candidate:", work, flush=True)
    stage_server(args, work, revision)
    spec = stage_contract(args, work, revision)
    if args.publish and sha(spec) != sha(args.reviewed_spec):
        raise ValueError("OpenAPI changed since review. Review the generated snapshot before publication.")
    if args.prepare_only and not args.archive:
        return
    archive = args.archive.resolve() if args.archive else work / "candidate.tar"
    if not args.archive:
        worker(args.worker, work, "build", tag, revision, args.admin)
    reg = Registry(work, args.regctl)
    source = "ocidir://candidate:" + tag
    reg.run("image", "import", source, str(archive))
    labels = {"org.opencontainers.image.revision": revision, "org.opencontainers.image.version": tag,
              "io.airouter.admin.version": args.admin}
    digest, configs = inspect_layout(work / "candidate", labels)
    if reg.digest(source) != digest or (args.publish and digest != args.publish):
        raise ValueError("OCI index does not match the reviewed digest")
    print("Verified both platforms:", digest)
    for arch in ("amd64", "arm64"):
        reg.run("image", "get-file", "--platform", "linux/" + arch, source, NOTICE, arch + ".licenses")
    notices = work / "amd64.licenses"
    if not notices.stat().st_size or sha(notices) != sha(work / "arm64.licenses"):
        raise ValueError("Missing or differing third-party notices")
    review = review_files(work, tag, digest, spec, notices, date.today() if args.publish else None)
    print("Review files:", review)
    print("GitHub Release draft:", work / "github-release.md")
    if args.prepare_only:
        print("Offline checks only. No image scan or smoke.")
        return
    local = "airouter-candidate:" + secrets.token_hex(10)
    reg.run("image", "export", source, "tested.tar", "--platform", "linux/amd64", "--name", local)
    worker(args.worker, work, "verify", tag, revision, args.admin, local, configs["linux/amd64"])
    if not args.publish:
        print("Probe passed. For publication repeat with --archive", archive, "--publish", digest,
              "--reviewed-spec", review / "docs/openapi.yaml")
        return
    if credential("DOCKERHUB_USERNAME").lower() != "sgonnov":
        raise ValueError("Docker Hub namespace mismatch")
    targets = (DOCKER_HUB, GHCR) if args.with_ghcr else (DOCKER_HUB,)
    with tempfile.TemporaryDirectory() as auth:
        reg.env.update(DOCKER_CONFIG=auth, REGCTL_CONFIG=str(Path(auth) / "regctl.json"))
        reg.run("registry", "login", "docker.io", "-u", "sgonnov", "--pass-stdin", password=credential("DOCKERHUB_TOKEN"))
        if args.with_ghcr:
            reg.run("registry", "login", "ghcr.io", "-u", "SgonnovDmGit", "--pass-stdin", password=credential("GH_TOKEN"))
        publish(reg, source, tag, digest, targets)
    verify_public(tag, digest, args.regctl, targets)
    print("Publication verified. Review and apply only the files under", review)


if __name__ == "__main__":
    main()
