# How a Demo update reaches users

Image publication and documentation deployment are separate. A server tag
by itself changes neither a running installation nor the public demo.

1. A maintainer selects a server tag and a panel ZIP with its expected SHA-256.
   Write the buyer-facing changes under `## [Image SERVER-admin.PANEL]` in
   [English](../../Changelog.md) and [Russian](../../Changelog.ru.md), newest
   first. Leave the date off the new heading until publication. Keep unrelated
   work under `## [Unreleased]`.
   [Release preparation](../../scripts/release.py) exports tracked build inputs
   from the resolved server commit and verifies the panel in a private directory.
   The optional SSH worker receives that directory, not the repository credentials.
2. [The generator](../../scripts/generate-openapi.py) compares registered Demo
   methods with the server route tests. [Wire bindings](../../scripts/openapi_wire.py)
   connect the tagged Markdown contracts to [Go JSON declarations](../../scripts/wire-types.go).
   A new route without a binding stops preparation. The report lists added,
   removed and changed operations and schemas. Custom encoders, conditional
   fields, authentication and error status changes also need human review.
3. [The Linux worker](../../scripts/release-worker.sh) builds one OCI archive
   for Linux amd64 and arm64. With `--archive`, the given archive replaces the
   build. An import may retain both `candidate` and the release tag. The
   [registry checks](../../scripts/registry.py) require all references to
   agree on index digest, size and media type before verifying the blobs.
   The coordinator verifies the index, manifests, configs, labels,
   layers and matching license notices. `--prepare-only` stops before
   building or exercising the image; this is not acceptance. Once an archive
   is available, preparation checks that both histories have matching tags
   and dates and exactly one nonempty section each for the selected image.
   It builds `github-release.md` beside `review/` from those two sections,
   linking instructions to that Git tag. A mismatch stops the run before
   registry writes. Check the text, edition limits and migration notes.
4. The worker loads the amd64 image from the archive and compares its ID
   before scanning and testing. [Fixture smoke](../../scripts/smoke.py) checks
   failover, Demo restrictions, Live JSON, chaining and examples. These
   checks do not imply native ARM execution.
5. A normal probe stops here. `--publish` requires the reviewed digest,
   archive and OpenAPI file. [Registry checks](../../scripts/registry.py)
   reject conflicts and skip identical tags. One publisher must own the
   tag: a registry lookup and a push are not an atomic operation. A rerun
   uses the same archive, not a rebuild. Anonymous downloads verify all
   layers from Docker Hub and, when requested, GHCR.
6. The maintainer reviews the staged Compose, server and panel versions in
   both READMEs, notices, OpenAPI, smoke instructions and bilingual notes
   together. Publication dates undated entries in the staged copies only;
   a repeat preserves existing dates. Confirm the actual publication date
   when applying the files. Use the draft as the GitHub Release body.
   Nothing is applied or committed automatically. [Pages](../../.github/workflows/pages.yml)
   deploys only the [Swagger UI assets](../../scripts/build-pages.py)
   and the committed [snapshot](../openapi.yaml) when the relevant files
   change on `main`. No registry credentials are needed to browse them.

On a failed check keep the previous Compose pin. After an installation
upgrade, follow the [database-aware rollback procedure](../updating.md).
