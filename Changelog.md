# What's new in AIRouter Demo

[Русский](Changelog.ru.md) · [Quick start](README.md#quick-start-with-a-hosted-provider) · [All releases](https://github.com/SgonnovDmGit/airouter-demo/releases)

## [Unreleased]

## [Image 2.30.0-admin.1.30.0] — 2026-12-22

### Added

- **Explore six music editing operations** in [Swagger UI](https://sgonnovdmgit.github.io/airouter-demo/). Compare requests and responses for covers, vocals, backing tracks, remastering, passage replacement and stem separation. Browse all 232 operations without an API key.
- **In Full**, you can edit music with Suno and Lyria on supported routes. For example, Lyria on APIMart lets you replace a passage without changing the track length, or separate vocals, bass, drums and other instruments. The built-in Demo providers do not process music.

### Changed

- The quick start now begins with a fresh clone. You can also [test failover without a provider key](docs/chain.md#smoke-without-provider-charges) using the public Docker Hub image.
- **Upgrading from 2.28.2?** Keep your existing provider settings and keys. AIRouter updates the database schema automatically the first time you start the new version. [How to update AIRouter](docs/updating.md).

## [Image 2.28.2-admin.1.30.0] — 2026-12-20

### Added

- First public release for Linux amd64 and arm64. Docker Compose starts AIRouter with the embedded admin panel and PostgreSQL.
- Reproduce a provider failure at no cost and see both attempts in the [request journal](docs/failover.png): the primary returns 503 and the backup answers with 200.
- Explore 226 Public, Consumer and Admin operations in Swagger UI, download the OpenAPI schemas, or try the [Python and Go examples](examples/README.md).
- Manual release checks compare the API with the selected server build and prepare the image reference, licenses and update notes together.
