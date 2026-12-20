# AIRouter examples

Run AIRouter with [Docker Compose](../docker-compose.yml), then give a consumer
access to a chat model. Set `AIROUTER_CONSUMER_KEY` to that consumer's key, not the
administrator or provider key. The examples default to `http://localhost:8080/v1`.
Set `AIROUTER_BASE_URL` (including `/v1`) to use your own address.

## Python

```sh
cd examples/python
python -m pip install -r requirements.txt
python example.py catalog
python example.py chat --vendor VENDOR --model MODEL
```

The chat uses the OpenAI SDK with AIRouter's `vendor` in `extra_body`. Use the
catalog row's `vendor` and `name` as `VENDOR` and `MODEL`.

## Go

```sh
cd examples/go
go run . catalog
go run . -vendor VENDOR -model MODEL chat
```

Both `catalog` commands print model rows, including consumer prices where
available. Both `chat` commands print the assistant's reply. Calls to live
providers may cost money; use the [fixture smoke](../docs/chain.md) to try
catalog, chat, failover and chaining without a provider key or provider charges.
