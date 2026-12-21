# AIRouter Demo

[Русский](README.ru.md) · **[API documentation (Swagger UI)](https://sgonnovdmgit.github.io/airouter-demo/)** · [OpenAPI source](https://raw.githubusercontent.com/SgonnovDmGit/airouter-demo/main/docs/openapi.yaml)

**One integration for different AI APIs, on infrastructure you control.**

[**Server `2.30.0` · Admin `1.30.0`**](docker-compose.yml) · [What's new](Changelog.md) · Go · Flutter Web · PostgreSQL

Connect your app to AIRouter instead of integrating each provider separately. Chat, video, speech, images, and embeddings for search all go through the same gateway. Each task has a consistent contract, and AIRouter handles the differences between provider APIs. Add models and providers without rewriting the integration in each app.

[Quick start](#quick-start-with-a-hosted-provider) · [Try failover without a provider key](docs/chain.md#smoke-without-provider-charges) · [Discuss deployment and licensing](mailto:support@digitalmechanics.dev)

- **Fault tolerance.** An account ban, API outage, or network proxy failure can leave your users without an answer. AIRouter can reroute a chat request to the same model over a configured backup route. If a provider can't accept a video job, AIRouter can also send it to the next eligible route.
- **Predictable generation.** AIRouter tells your app which video and image settings are available before it submits a request. For video, choose whether AIRouter can substitute supported values and report the changes, or must honor your settings exactly.
- **Scale across environments.** Connect other AIRouter instances as model sources. Apps keep one endpoint while each environment manages its own keys and routes.

**One request, two routes.** In this [local test](docs/chain.md#smoke-without-provider-charges), the primary returned HTTP 503. The backup answered the same request with HTTP 200. The journal shows both attempts and a $0 charge.

![AIRouter request journal: Primary failed with HTTP 503; Backup served the request at zero cost](docs/failover.png)

## What This Changes for Your Product

**Chat and embeddings.** Use text, PDFs, screenshots, tools, streamed replies and structured outputs where the model and route support them. The same gateway turns text into vectors for semantic search and RAG.

**Video: one editor for Kling, Veo, Seedance, and other models.** AIRouter reports known model settings: resolutions, aspect ratios, durations, audio modes, and requirements for frames and references. Populate your app's controls from the catalog instead of hard-coding options per provider. Your app follows the same flow: job ID and price or estimate → status → link to the finished MP4.

If a requested duration is unavailable, for example, AIRouter can substitute a supported value and report the change. Choose strict mode to prevent those substitutions. If a change to duration, resolution, or sound affects the price, you can request confirmation before generation.

**Transcription: accept the recording the browser produced.** Chrome can record WebM/Opus, Safari can record MP4/AAC. Submit the recording and its MIME type to the same transcription endpoint. A compatible route returns text in the same response shape. You don't have to make users export WAV just to fit one integration.

**Speech: request WAV or MP3 without hard-coding the file extension.** AIRouter returns audio with its reported MIME type and tells you if the requested format wasn't applied. A WAV-only route doesn't get presented as MP3 just because you asked for it.

**Images: generate or edit through the same contract.** The catalog reports known sizes, aspect ratios, quality settings, editing support, and available formats. Show your users the relevant options, then read the MIME type of the result, such as PNG or WebP. Some models also support GIF or SVG.

## Run AI on Your Infrastructure

**Access and spend per app.** Give each team or app its own key and list of allowed models. In the Administration panel, see which route handled a request, how much it used, and what it cost. Track provider costs separately from charges to each app.

**Network failover.** Configure multiple outbound HTTP or SOCKS5 proxies in priority order for a provider account. AIRouter checks proxy availability and can switch a chat request to another configured proxy if one fails, without changing the model or provider account.

**Scale without adding another integration.** For example, connect a team's AIRouter with local models to your organization's central AIRouter. The central gateway adds the models that the team makes available; the team still manages its own provider keys and routing rules. Apps keep calling the central gateway.

## Why Buy the Full Edition

**Use the demo** to test the integration, backup routes, and cost tracking with the demo's set of providers. **Use the Full edition to test your own provider and model stack.** It adds direct OpenAI and Anthropic integrations, a wider choice of video models and routes across families such as Kling, Veo, and Seedance, more speech and image models, and music generation and editing with Suno and Lyria. Your app keeps the same contracts. **Both editions are self-hosted.**

**See AIRouter in use:** [D'Lemma](https://dlemma.tech/) is a SaaS product that uses AIRouter to work with AI models.

| What you need | Demo | Full edition |
|---|---|---|
| Chat and document analysis | Chat through DeepSeek, SiliconFlow or ProxyAPI; files, tools and streaming depend on the selected model and route | More chat models and routes, including direct OpenAI and Anthropic integrations |
| Video generation | Try the job-to-result flow with supported ProxyAPI video models | More video models and routes through integrations such as APIMart, RunAPI and OpenRouter |
| Transcription and speech | Try transcription through ProxyAPI and speech through ProxyAPI or SiliconFlow | More speech and transcription options, including routes through RunAPI and Yandex SpeechKit |
| Image generation and editing | Generate images through SiliconFlow or ProxyAPI; editing depends on the selected model | More models and formats for generation and image editing |
| Music and songs | Explore the API in Swagger UI; the demo providers do not process music | Generate and edit songs with Suno and Lyria. Depending on the route, add vocals, remaster audio, replace a passage or split a track into stems |
| Fault tolerance, access and usage | Failover between eligible routes when configured; key and model access per app; usage and charges per consumer | Same controls, with more upstreams to choose from |
| Scaling across environments | Connect other AIRouter instances as model sources | Same connection model |
| Built-in provider integrations | DeepSeek, SiliconFlow, ProxyAPI | Also AI Tunnel, Anthropic, APIMart, BotHub, Cloud.ru, GigaChat, OpenAI, OpenRouter, RunAPI, Together AI and Yandex |

Availability of specific models, including those in the Kling, Veo, and Seedance families, depends on your providers, keys, and enabled routes. Supported inputs, output formats, and combinations of settings depend on the model and route.

For chat, you can also connect your own local models through an OpenAI- or Anthropic-compatible endpoint.

### Ongoing Development and Support

We maintain AIRouter, release updates and keep adding provider integrations. We test what those providers actually support: what models can take as input, which settings they honor and what they return.

If you're considering the full edition and need something AIRouter doesn't cover yet, tell us about your use case. We can consider adding a provider you already use or support for a less common modality. We'll discuss scope and terms with you before committing to the work.

If you also need **search and answers grounded in your own documents**, ask us about **AIContext**. It's a separate RAG service that indexes documents and retrieves relevant passages for the model to use in its answers. On request, we can recommend other products from our portfolio to fit your needs. Additional components are priced separately from AIRouter.

## Full Edition Pricing

**One Full edition license lets you deploy as many AIRouter instances as you need.** The price doesn't depend on the number of instances.

| Customer | First year | Renewal for the next year |
|---|---:|---:|
| First customer | $30,000 | $30,000 |
| Subsequent customers | $50,000 | $30,000 |

Access opens immediately after purchase. The first paid year starts on the first day of the following month and lasts 12 calendar months. The days before it starts do not count toward the paid year.

**Interested in buying the Full edition?** Email [support@digitalmechanics.dev](mailto:support@digitalmechanics.dev) to discuss purchase terms. Follow the [Digital Mechanics news channel](https://t.me/digitalmechlab) for updates. Provider charges are separate.

## Quick Start with a Hosted Provider

This quick start checks your installation with a chat request. To try the media APIs, choose a model for the task from your synced catalog and use the corresponding OpenAPI operation. You need Docker with Compose, a browser, and a key for DeepSeek, SiliconFlow or ProxyAPI. Run the commands on the AIRouter host in a Bash-compatible shell with `curl` and `openssl`.

To try chat and failover without a provider key or charges, use the [local smoke test](docs/chain.md#smoke-without-provider-charges).

### 1. Start the demo

For a **new installation**, clone the repository with Git and create `.env`. Already running AIRouter? [Update without replacing your keys](docs/updating.md).

```bash
git clone https://github.com/SgonnovDmGit/airouter-demo.git
cd airouter-demo
cp .env.example .env
openssl rand -hex 32
openssl rand -base64 32
```

Set `DB_USER` and `DB_NAME` to `airouter`. Use the first generated value for `DB_PASSWORD` and the second for `MASTER_KEY`. Save both securely; losing `MASTER_KEY` makes stored provider keys unreadable. Leave `ADMIN_API_KEY` unset to use the generated admin key.

The pinned release image can be pulled without a registry account.

```bash
docker compose up -d --wait
docker compose logs airouter
```

On the first start with an empty database, AIRouter prints an **administrator key** and a **consumer key**. Save them separately. The startup banner is not printed again on the same database. Do not share the log.

### 2. Connect a model

If AIRouter is running on your computer, open [localhost:8080](http://localhost:8080/). If it is running on a remote server, use the HTTPS address you configured for AIRouter. Add a server profile with that URL (without `/admin`) and sign in with the **administrator key**.

Add an account for one of the supported providers, enter your provider key and synchronize its models. The catalog starts empty. Grant the `demo` consumer access to a text chat model.

### 3. Send a request

Set `AIROUTER_CONSUMER_KEY` in your shell to the **consumer key**, not the administrator or provider key. Check which models that key can use:

```bash
curl -fsS http://localhost:8080/v1/models \
  -H "Authorization: Bearer $AIROUTER_CONSUMER_KEY"
```

Copy `vendor` and `name` from the text chat model's entry into `vendor` and `model` below. This request may incur a charge from your provider.

```bash
curl -fsS http://localhost:8080/v1/chat/completions \
  -H "Authorization: Bearer $AIROUTER_CONSUMER_KEY" \
  -H "Content-Type: application/json" \
  --data '{
    "vendor": "VENDOR_FROM_CATALOG",
    "model": "NAME_FROM_CATALOG",
    "messages": [{"role": "user", "content": "Say hello in one sentence."}]
  }'
```

Look for the reply in `choices[0].message.content`. Check the request and its recorded usage and cost in the Administration panel.

## Technical Information

- **Run it on your computer or on a server.** Deploy AIRouter on a local machine, your own server, or a cloud VM with Docker. By default, `localhost:8080` is reachable from the machine running AIRouter. To access the panel and API from other machines, run an HTTPS reverse proxy on the server to accept requests on your domain and forward them to `127.0.0.1:8080`. The container port stays closed to external traffic.
- **Minimum system requirements: 2 vCPUs and 4 GiB of RAM.** This covers AIRouter and PostgreSQL together; it does not include running AI models locally. You need Docker with Compose and Linux container support (`amd64` or `arm64`), persistent storage, and access to the image registry and your chosen providers. Compose starts PostgreSQL 18 alongside AIRouter, so you don't need a separate database installation.
- **Container image.** Compose pins a verified release from [`sgonnov/airouter-demo-release` on Docker Hub](https://hub.docker.com/r/sgonnov/airouter-demo-release) by tag and digest.
- Keep `.env`, startup logs and access keys private. Back up the database and `MASTER_KEY` together; store the key securely.
- The server does not send usage telemetry.

## API and Examples

Explore the Public, Consumer and Admin APIs in [Swagger UI](https://sgonnovdmgit.github.io/airouter-demo/) without installing Docker or signing in. Give the [OpenAPI contract](docs/openapi.yaml) to your AI agent to help build the integration.

The [Python and Go examples](examples/README.md) cover the model catalog, prices, and chat. Use them with the [smoke test](docs/chain.md) to try failover or routing through a second AIRouter instance. The Python chat example uses the OpenAI SDK with the AIRouter address as its `base_url` and passes `vendor` explicitly.

## Licenses

The repository's documentation, Compose files, tools, and examples are available under [MIT](LICENSE). The [AIRouter binary is licensed separately](NOTICE): the demo is free for evaluation and non-commercial self-hosting, and the Full edition is available under a commercial license. Third-party notices are included in [THIRD_PARTY_LICENSES](THIRD_PARTY_LICENSES) and in the image at `/usr/share/doc/airouter/THIRD_PARTY_LICENSES`.

## Support Development

If the demo saved you time and you'd like to help keep AIRouter going, you can make a donation.

- **Boosty** — [Make a donation](https://boosty.to/sgonnovdm/donate)
- **TON** — `UQA-0I3SN2vw8F2ZzEoOTXT36-ToF0mu4Yp4_6pVmsR_dI0S`
