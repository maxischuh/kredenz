# Architecture

## Layout

One repository with a modular backend and web client. The stack is Python 3.12, FastAPI, Pydantic, synchronous SQLAlchemy 2, psycopg 3, Alembic and pytest. Use React, strict TypeScript, Vite, Vitest, Playwright and a supported Node LTS release. Pin dependencies with lockfiles.

| Path | Responsibility |
| --- | --- |
| backend/pyproject.toml and adjacent uv.lock | Dependencies and test configuration |
| backend/app/main.py | Application factory, routers, error handling |
| backend/app/core/ | Environment settings, database session, identity |
| backend/app/modules/<name>/ | models.py, schemas.py, service.py and routes.py per domain |
| backend/migrations/versions/ | Ordered Alembic migrations |
| backend/tests/ | Unit, HTTP and PostgreSQL integration tests |
| frontend/src/features/<name>/ | Views, components and tests |
| frontend/src/i18n/ | Bundled dictionaries and formatters following [I18N.md](I18N.md) |
| frontend/src/api/ | OpenAPI-derived types and shared HTTP client |
| frontend/e2e/ | Browser flows against isolated test database |
| ios/ | The native iPhone app, see [IOS.md](IOS.md) |
| tests/fixtures/shared/ | Rules that the web and the iPhone app both test against |
| tests/fixtures/ | Small synthetic inputs and expected results |
| data/ | Ignored imports and media |

Routers validate requests and identity. Services enforce domain rules. Pure computations accept explicit inputs without network or database access. Use one transaction per write and roll back completely on conflicts. Inject a clock for tests.

## Runtime

One image contains the API and the built interface; `app/core/web.py` serves both on one origin, so versions cannot diverge and no web server needs its own configuration. Compose starts it twice: as the one-shot `migrate` service after DB readiness, and as `web`, published on a port of the home server; an HTTPS reverse proxy is optional. PostgreSQL stays a separate container on an internal network, because it has its own versions, upgrades and data. `web` and `migrate` run without root and capabilities. The optional `updater` (`app/updater.py`) alone holds Docker's socket, because Kredenz has no passwords; it accepts one request without parameters and runs `update.sh` in a separate container, which survives the replacement of `web` and `updater`. Use Vite proxy locally. Prefer an existing VPN for remote access. No automatic port forwarding.

Store relational data in PostgreSQL. Persist originals, images and thumbnails outside the web root and serve through authorized endpoints. Back up DB and media together before upgrades. Test recovery in isolation including a recipe photo and votes. Never automatically delete volumes.

Defer a separate worker until long imports or optimization require one. Persist job input revision, progress, errors and retry state. Never apply stale results over newer plans.

## Clients

Keep /api/v1 stable for other clients. The [iPhone app](IOS.md) is one of them: people update it on their own, so an older app must keep working with a newer server. Cache the app shell and both dictionaries with the service worker. Scope private IndexedDB records to user and household. Keep each user's pending offline changes on the device across user switches and show them in settings.
