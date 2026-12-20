# AIRouter Demo API

Browse [Swagger UI](https://sgonnovdmgit.github.io/airouter-demo/) or give [the OpenAPI file](openapi.yaml) to your AI agent
to help build an integration. The default API base URL is
`http://localhost:8080`; use the deployed HTTPS address for a remote instance.

- **Public:** `GET /v1/health` requires no key. File links under `/v1/refs/`
  carry an access token in the URL; handle those links as credentials.
- **Consumer:** use `Authorization: Bearer <consumer-key>`. Start with
  `GET /v1/models` and pass the returned `vendor` and `name` as `vendor` and
  `model` in the chat request.
- **Admin:** use `X-Admin-Key`. Keep this key distinct from consumer and
  provider keys.

The OpenAPI snapshot inventories the Demo routes. Protected routes can
remain present even when an operation requires a provider outside Demo:
for example, creating an APIMart account returns
`409 PROVIDER_NOT_IN_EDITION`. A Full-only route not registered in Demo
does not appear in the snapshot and returns `404` in Demo.

The hosted reference is read-only. Send requests to your own instance.
JSON fields follow the selected server build; model-specific constraints and
conditional fields still depend on the requested operation. Try the [Python and Go examples](../examples/README.md)
for a complete chat round trip and [the fixture smoke](chain.md) for local
failover and chaining.
