# Chain two AIRouter instances

Use Compose v2.24.4 or later for `!override`. The base file runs the parent
on `localhost:8080`; the chain file adds the child on `localhost:8081` with
its own PostgreSQL container and volume. Use a separate Compose project
name and keep these ports free. The parent calls the child at
`http://child:8080` inside the Compose network.

```sh
docker compose -p airouter-chain -f docker-compose.yml -f docker-compose.chain.yml up -d --wait
```

1. In the child's Administration panel, open **Consumers > New consumer**.
   Create a dedicated consumer for the parent and save its key from **New API
   key**. The panel shows the key only once. This is not an administrator key
   or the API key of the upstream provider.
2. In the child, connect and sync an upstream provider if needed. Open
   **Consumer access** for the new consumer. On **Consumer accounts** assign
   an upstream provider account; on **Models** grant an available chat model.
3. In the parent's panel, add a child AIRouter provider (`type_id: 7`,
   address `http://child:8080`). In **Provider accounts**, create an account
   for that provider and paste the key from step 1 into **Child AIRouter
   consumer key**. Run **Sync catalog** for that account. If you are connecting
   an existing remote child instead, use its HTTPS root address reachable from
   the parent container, not the parent's `localhost`.
4. In the parent, assign the child account and grant the imported model to a
   local consumer. Use the **parent's consumer key** in the
   [examples](../examples/README.md) and take `vendor` and `name` from the
   parent's catalog. Catalog sync verifies the connection without generating
   a reply. For an end-to-end check, send a chat request to the parent and
   check the request in both instances. A live upstream may charge for chat.

## Smoke without provider charges

You need Docker with Compose 2.24.4+, Python 3, Git, Bash and OpenSSL.
Compose pulls the public image from Docker Hub without a registry account.
The test uses a local provider simulator, not a paid provider key.
Keep ports 8080–8082 free.

Use a **fresh clone**, separate from any running installation. Run the
following in the same shell as the test. The generated values are for
this fixture only. Never replace an existing installation's `.env`.

```bash
git clone https://github.com/SgonnovDmGit/airouter-demo.git airouter-smoke
cd airouter-smoke
umask 077
export DB_USER=airouter DB_NAME=airouter
DB_PASSWORD=$(openssl rand -hex 32)
MASTER_KEY=$(openssl rand -base64 32)
ADMIN_API_KEY=$(openssl rand -hex 32)
export DB_PASSWORD MASTER_KEY ADMIN_API_KEY
```

Choose one scenario. Compose reads these settings directly from the
environment, so no `.env` file is needed. Use `python3` if your Python 3
executable is not named `python`.

To test failover on a **single AIRouter**, leave out the chain file:

```sh
docker compose -p airouter-smoke-single -f docker-compose.yml -f docker-compose.smoke.yml up -d --wait
python scripts/smoke.py --version 2.30.0 --single
docker compose -p airouter-smoke-single -f docker-compose.yml -f docker-compose.smoke.yml down
```

For the **two-instance** scenario, include the chain file:

```sh
docker compose -p airouter-smoke -f docker-compose.yml -f docker-compose.chain.yml \
  -f docker-compose.smoke.yml up -d --wait
python scripts/smoke.py --version 2.30.0
docker compose -p airouter-smoke -f docker-compose.yml -f docker-compose.chain.yml \
  -f docker-compose.smoke.yml down
```

Both runs check the edition boundary and verify the order of chat attempts:
the primary fixture returns `503` before the backup returns `200`. The
two-instance run then checks that the parent also reaches the backup
through the child. Add `--examples` after installing the Python dependencies
and Go to exercise both example clients.

`down` keeps the test databases. Use a fresh project name for a repeated
run. A PASS does not establish production performance or cover live
providers, browser sign-in, video or hardware sizing.
