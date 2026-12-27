# Operations: install, back up, restore, update, roll back

These procedures were exercised with synthetic data in an isolated Docker Compose project. Try a restore on your own host before you rely on your backups, never experiment on a live installation and never delete Docker volumes automatically.

## Install on a Docker host

1. Unpack the setup files and run `./generate_config.sh` as in the [README](../README.md#start); from source, run it in the repository. It writes `.env` with a random `POSTGRES_PASSWORD`, `WEB_PORT`, `KREDENZ_ALLOWED_ORIGINS` (the exact addresses people type) and `KREDENZ_COOKIE_SECURE` (`false` for plain HTTP). It never replaces an existing `.env`. Without the script, copy `.env.example` to `.env` and fill it in. `.env` is ignored by Git; never commit it.
2. `docker compose up -d` for the published image, `docker compose up --build -d` from source. The database healthcheck gates the one-shot `migrate` service, which gates Kredenz itself.
3. Check `docker compose ps -a`, `curl --fail http://127.0.0.1:${WEB_PORT}/api/v1/health/live` and `/health/ready`.
4. Create the first household and its users on the administration page ([README](../README.md#set-up-once)).
5. Open `http://<server-address>:<WEB_PORT>` from the home network. **Kredenz has no passwords: whoever reaches this address can open every user and administration.** Allow the port only from the home network or VPN in the server firewall, and never forward it in the router.

| Service | Image | Reaches | Job |
| --- | --- | --- | --- |
| `web` | `kredenz` | the database, the internet | interface and API; the only published port |
| `migrate` | `kredenz` | the database | brings the database up to date, then stops |
| `db` | `postgres` | nothing | keeps the data |
| `updater` (optional) | `kredenz` | Docker | installs updates from Administration, see [below](#update-with-a-button) |

`web` and `migrate` run without root and without Linux capabilities. `db` and `web` start again after a server restart (`restart: unless-stopped`), except containers someone stopped on purpose. `migrate` is meant to show as exited.

Put your own Compose changes into `docker-compose.override.yml`, because updates replace `docker-compose.yml`.

### Optional HTTPS

Browsers allow service workers only on HTTPS (or localhost). Over plain HTTP, an already open page keeps working and keeps your entries when it loses its connection, but the app cannot be opened or reloaded without a connection to the server. For that, use a reverse proxy with a certificate, forwarding `https://your-domain` to `http://127.0.0.1:${WEB_PORT}`. Set `WEB_BIND=127.0.0.1`, `KREDENZ_ALLOWED_ORIGINS=["https://your-domain"]` and `KREDENZ_COOKIE_SECURE=true`. Enable the WebSocket headers (`Upgrade` and `Connection`) for that rule; shopping synchronization uses a WebSocket on `/api/v1/households/{id}/shopping/notifications`.

Kredenz adds `nosniff`, frame denial, same-origin referrer, a restrictive permissions policy and a Content-Security-Policy limited to the app's own origin. It also compresses text responses (not the session endpoints, which carry the CSRF token) and caches hashed assets for a year; if your reverse proxy compresses too, exclude `/api/v1/me` and `/api/v1/sessions` there. Run the checks in the next section after changing the reverse proxy.

## What to back up

| Data | Where | Content |
| --- | --- | --- |
| PostgreSQL | volume `pgdata` | every household record, votes, plans, stock, sessions |
| Private files | volume `media` (mounted at `/data`) | original import files and sanitized photos, UID 10001, mode 0600 |
| Configuration | `.env` | secrets; store it separately from data backups, encrypted |

Store backups outside the Git working tree and off the disk that holds the live data; they contain private household data.

## Back up

```sh
./backup.sh
```

The script pauses Kredenz so that database and files agree, writes `mise.dump`, `media.tgz`, `.env` and `docker-compose.yml` to `backups/<time>/`, checks that both archives can be read and starts Kredenz again. Another folder can be given: `./backup.sh /volume2/backups/kredenz-today`. The folder is readable only by you and contains the database password. While it runs, the photos need their size on disk twice.

On a Synology, only an administrator may use Docker: run `sudo ./backup.sh` and `sudo ./update.sh`.

Keep at least one backup from before every update. (The Compose project, database and volumes are named `mise`; that is only the former name.)

## Restore into a clean installation

Restore into new, empty volumes, never over the only copy of live data. A line `COMPOSE_PROJECT_NAME=kredenz-restored` in `.env` gives an installation its own new volumes; for a rehearsal beside the live one, use another folder and another `WEB_PORT` too. Take `docker-compose.yml` from the backup, so that the release fits the data.

```sh
backup=backups/20260101-120000
docker compose up -d --wait db
docker compose exec -T db pg_restore -U mise -d mise --no-owner --exit-on-error < $backup/mise.dump
docker compose run --rm --no-deps -T --entrypoint tar web -xzp --strip-components 1 -C /data < $backup/media.tgz
docker compose up -d
```

`POSTGRES_PASSWORD` may differ from the original because `--no-owner` is used. Files keep UID 10001 and mode 0600. Old browser sessions in the dump remain valid until they expire. Verify by opening a user and a recipe photo; importing the same file again reports "unchanged".

## Update

```sh
./update.sh
```

The script asks GitHub for the newest release, downloads its image, runs `./backup.sh`, replaces the release files and starts the new version. `./update.sh --check` only tells you whether there is one, `./update.sh 0.2.0` installs a certain release. Betas are offered only if you already run one. Nothing changes when a download or the backup fails. Migrations run once before the new version starts; a failed migration keeps it from starting.

### Update with a button

Administration → Updates tells you whether there is a newer release; Kredenz asks GitHub only when you press "Check for updates". With the optional `updater` container it also installs it. `./generate_config.sh` asks whether you want that. To add it later, set this line in `.env` and run `docker compose up -d`:

```sh
COMPOSE_PROFILES=updater
```

The button runs the same `./update.sh`, with a backup before, in a container of its own named `mise-update`. That container stays until the next update, so `docker logs mise-update` shows what happened. Administration shows the end of that log if an update fails.

**What this means for security.** Whoever controls Docker controls the server. Kredenz itself never gets this access. Only `updater` does: it has no published port, only `web` reaches it, and the one thing it accepts is the request to install the newest release. But everyone who can open Kredenz can press the button, and a flaw in `updater` would weigh more than one in Kredenz. If that is too much for you, leave it off and use `./update.sh`.

To remove it, run `docker compose rm --stop --force updater`, empty the line in `.env` and run `docker compose up -d`. An installation built from source cannot use the button.

### Update from source or an old release

From source: `git pull`, `./backup.sh`, then `docker compose up --build -d --remove-orphans`.

From 0.1.0-beta.1, which had two images and no scripts, follow the [changelog](../CHANGELOG.md) once. `--remove-orphans` removes the former `api` container; volumes are never removed.

Settings keep their `MISE_` aliases and the Compose project, volumes and database keep the name `mise`, so older installations keep their data.

## Add Kredenz to an iPhone home screen

Open your personal link in Safari, then choose Share and Add to Home Screen. The icon opens that link without browser bars. If Kredenz was added before the icon existed, delete the old one and add it again, because iOS keeps the first icon and settings.

## Roll back

Most migrations are additive, but 0023 removes the former password columns, downgrades can delete data (0024 drops avatars) and data written by newer code may not fit an older schema. Prefer restoring the pre-update backup:

1. `docker compose down` (without `-v`).
2. Copy `docker-compose.yml` from the backup into the installation, or check out the previous release from source.
3. Add `COMPOSE_PROJECT_NAME=kredenz-restored` to `.env`, so that new volumes are used, and restore the backup as above.
4. Keep the former volumes until the rollback is confirmed.

For a schema-only step back when no new-version data exists: `docker compose run --rm migrate /app/.venv/bin/alembic downgrade <revision>` and run the old release.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| `required variable POSTGRES_PASSWORD is missing` | `.env` absent or empty; run `./generate_config.sh`. |
| `port is already allocated` | Another service uses `WEB_PORT`; choose a free one in `.env`. After an update from 0.1.0-beta.1, add `--remove-orphans`. |
| `service "migrate" didn't complete successfully` | `docker compose logs migrate`. Migrations have no statement timeout; Fix the cause and start again as in the update steps. |
| Ready returns 503, live returns 200 | Database unreachable; `docker compose ps db`, `docker compose logs db`. Recovers by itself when the database returns. |
| Choosing a user or any change returns 403 | `KREDENZ_ALLOWED_ORIGINS` must equal the browser origin exactly (scheme, host, port); apply with `docker compose up -d`. |
| "The browser did not save the choice" | `KREDENZ_COOKIE_SECURE=true` requires HTTPS; set `false` for plain HTTP on the home network. |
| Administration offers no "Update now" | `COMPOSE_PROFILES=updater` is missing in `.env`, or `updater` does not run: `docker compose logs updater`. Docker without root needs `KREDENZ_DOCKER_SOCKET`. |
| Shopping stays "offline" / no live updates | The reverse proxy must pass `Upgrade`/`Connection` headers. Test with the WebSocket upgrade check below. |
| Import fails for big files | Limits `KREDENZ_MAX_*` in `.env.example`; also any reverse-proxy body size limit. |
| Scheduling slow | Default reference scheduler is deterministic and bounded; the optional CP-SAT solver (`KREDENZ_INSTALL_SOLVER=true`) uses CPU up to its configured time limit per request. Leave it off on weak CPUs. |

WebSocket upgrade check (replace host and cookie; expects `101`, and `403` without the cookie):

```sh
curl -si --http1.1 -H 'Connection: Upgrade' -H 'Upgrade: websocket' -H 'Sec-WebSocket-Version: 13' \
  -H 'Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==' -H "Origin: https://your-domain" -H "Cookie: kredenz_session=…" \
  --max-time 3 https://your-domain/api/v1/households/<household>/shopping/notifications | head -1
```

## Resource notes

The Kredenz image (`python:3.12-slim` with the built interface, roughly 350 MB) and `postgres:16-alpine` run on ARM64 and x86-64. With the demo household on ARM64, limited to 256 MB for `web` and 128 MB for `db`, eight parallel clients read recipes for 25 seconds without a failed request; memory peaked at about 121 MB and 62 MB. Large recipe imports were not measured. A server with 1 GB of memory is enough. Check your server's architecture and available RAM before relying on the optional solver.
