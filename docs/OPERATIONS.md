# Operations: install, back up, restore, update, roll back

These procedures were exercised with synthetic data in an isolated Docker Compose project. Try a restore on your own host before you rely on your backups, never experiment on a live installation and never delete Docker volumes automatically.

## Install on a Docker host

1. Download `docker-compose.yml` and `.env` as in the [README](../README.md#start), or copy the repository to the host and create `.env` from `.env.example`. Set a long random `POSTGRES_PASSWORD`, a free `WEB_PORT`, and `KREDENZ_ALLOWED_ORIGINS` to the exact addresses users type, for example `["http://192.168.1.10:8080"]`. Keep `KREDENZ_COOKIE_SECURE=false` for plain HTTP. `.env` is ignored by Git; never commit it.
2. `docker compose up -d` for the published images, `docker compose up --build -d` from source. The database healthcheck gates the one-shot `migrate` service, which gates the API; the web container waits for a healthy API.
3. Check `docker compose ps -a`, `curl --fail http://127.0.0.1:${WEB_PORT}/api/v1/health/live` and `/health/ready`.
4. Create the first household and its users on the administration page ([README](../README.md#set-up-once)).
5. Open `http://<server-address>:<WEB_PORT>` from the home network. Only the web container is published; do not publish the API (8000) or PostgreSQL (5432). **Kredenz has no passwords: whoever reaches this address can open every user and administration.** Allow the port only from the home network or VPN in the server firewall, and never forward it in the router.

`db`, `api` and `web` start again after a server restart (`restart: unless-stopped`), except containers someone stopped on purpose. `migrate` runs only with `docker compose up`.

### Optional HTTPS

Browsers allow service workers only on HTTPS (or localhost). Over plain HTTP, the shopping list still works and keeps changes while an already open page loses its connection, but the app cannot be opened or reloaded without a connection to the server. For that, use a reverse proxy with a certificate, forwarding `https://your-domain` to `http://127.0.0.1:${WEB_PORT}`. Set `WEB_BIND=127.0.0.1`, `KREDENZ_ALLOWED_ORIGINS=["https://your-domain"]` and `KREDENZ_COOKIE_SECURE=true`. Enable the WebSocket headers (`Upgrade` and `Connection`) for that rule; shopping synchronization uses a WebSocket on `/api/v1/households/{id}/shopping/notifications`.

The web container adds `nosniff`, frame denial, same-origin referrer, a restrictive permissions policy and a Content-Security-Policy limited to the app's own origin, and hides the Nginx version. It also compresses text responses (not the session endpoints, which carry the CSRF token) and caches hashed assets for a year; if your reverse proxy compresses too, exclude `/api/v1/me` and `/api/v1/sessions` there. Run the checks in the next section after changing the reverse proxy.

## What to back up

| Data | Where | Content |
| --- | --- | --- |
| PostgreSQL | volume `pgdata` | every household record, votes, plans, stock, sessions |
| Private files | volume `media` (mounted at `/data`) | original import files and sanitized photos, UID 10001, mode 0600 |
| Configuration | `.env` | secrets; store it separately from data backups, encrypted |

Store backups outside the Git working tree and off the disk that holds the live data; they contain private household data.

## Back up

Stop writers so the database dump and the files agree, dump, archive and restart.

```sh
mkdir -p ../kredenz-backup
docker compose stop web api
docker compose exec -T db pg_dump -U mise -d mise -Fc > ../kredenz-backup/mise.dump
docker run --rm --entrypoint tar -v mise_media:/data:ro -v "$PWD/../kredenz-backup:/backup" mise-api -czf /backup/media.tgz -C /data .
docker compose start api web
```

(The Compose project is named `mise`, so the volume is `mise_media` and an API image built from source is `mise-api`. With the published images, write `maxischuh/kredenz-api:<version>` instead of `mise-api` here and below. Check with `docker volume ls` and `docker images`. Any local image with `tar` works.) Keep at least one backup from before every update. `pg_dump` is consistent while running; stopping `api` only protects files that an import is writing.

## Restore into a clean installation

Restore into new, empty volumes (for a rehearsal use another project name, `docker compose -p mise-restore …`, and adjust the volume and image names), never over the only copy of live data.

```sh
docker compose up -d db
docker compose exec -T db pg_restore -U mise -d mise --no-owner --exit-on-error < ../kredenz-backup/mise.dump
docker volume create mise_media
docker run --rm --entrypoint tar -v mise_media:/data -v "$PWD/../kredenz-backup:/backup:ro" mise-api -xzpf /backup/media.tgz -C /data
docker compose up -d
```

Verified result: the restored stack reports migration head, opens the original user, shows the same recipes, reimport reports "unchanged", file ownership stays UID 10001 and mode 0600, and the WebSocket still upgrades. `POSTGRES_PASSWORD` may differ from the original because `--no-owner` is used. Old browser sessions in the dump remain valid until they expire.

## Update

1. Back up (above).
2. Get the new release and review [DATABASE.md](DATABASE.md) for new migrations. With the published images, replace `docker-compose.yml` with the one from the new release and keep your `.env`. From source, use `git pull`.
3. `docker compose up -d`, from source `docker compose up --build -d`. The `migrate` service applies Alembic migrations once before the new API starts; a failed migration keeps the API from starting.
4. Run the health checks and open a personal link.

Settings keep their `MISE_` aliases and the Compose project, volumes and database keep the name `mise`, so older installations keep their data.

## Add Kredenz to an iPhone home screen

Open your personal link in Safari, then choose Share and Add to Home Screen. The icon opens that link without browser bars. If Kredenz was added before the icon existed, delete the old one and add it again, because iOS keeps the first icon and settings.

## Roll back

Most migrations are additive, but 0023 removes the former password columns, downgrades can delete data (0024 drops avatars) and data written by newer code may not fit an older schema. Prefer restoring the pre-update backup:

1. `docker compose down` (without `-v`).
2. Put back the `docker-compose.yml` of the previous release, or check it out from source.
3. Restore the pre-update backup into new volumes as above, point `docker compose` at them (new project name with `-p`), and start the stack.
4. Keep the failed stack's volumes until the rollback is confirmed.

For a schema-only step back when no new-version data exists: `docker compose run --rm migrate /app/.venv/bin/alembic downgrade <revision>` and run the old release.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| `required variable POSTGRES_PASSWORD is missing` | `.env` absent or empty; Compose refuses to start without it (intended). |
| `service "migrate" didn't complete successfully` | `docker compose logs migrate`. Migrations have no statement timeout; Fix the cause and start again as in the update steps. |
| Ready returns 503, live returns 200 | Database unreachable; `docker compose ps db`, `docker compose logs db`. Recovers by itself when the database returns. |
| Choosing a user or any change returns 403 | `KREDENZ_ALLOWED_ORIGINS` must equal the browser origin exactly (scheme, host, port); apply with `docker compose up -d api`. |
| "The browser did not save the choice" | `KREDENZ_COOKIE_SECURE=true` requires HTTPS; set `false` for plain HTTP on the home network. |
| Shopping stays "offline" / no live updates | The reverse proxy must pass `Upgrade`/`Connection` headers. Test with the WebSocket upgrade check below. |
| Import fails for big files | Limits `KREDENZ_MAX_*` in `.env.example`; also any reverse-proxy body size limit. |
| Scheduling slow | Default reference scheduler is deterministic and bounded; the optional CP-SAT solver (`KREDENZ_INSTALL_SOLVER=true`) uses CPU up to its configured time limit per request. Leave it off on weak CPUs. |

WebSocket upgrade check (replace host and cookie; expects `101`, and `403` without the cookie):

```sh
curl -si --http1.1 -H 'Connection: Upgrade' -H 'Upgrade: websocket' -H 'Sec-WebSocket-Version: 13' \
  -H 'Sec-WebSocket-Key: dGVzdA==' -H "Origin: https://your-domain" -H "Cookie: kredenz_session=…" \
  --max-time 3 https://your-domain/api/v1/households/<household>/shopping/notifications | head -1
```

## Resource notes

Images are portable (`python:3.12-slim`, `node` build stage, `nginx:stable-alpine`, `postgres:16-alpine`); built on ARM64 and x86-64. Expect roughly 320 MB (api) and 100 MB (web) image sizes plus the database. Check your server's architecture and available RAM before relying on the optional solver.
