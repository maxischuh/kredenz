# Development and technical details

How Kredenz is built, run locally and verified. For installing and using it see the [README](../README.md).

## Stack

Python 3.12 with FastAPI, SQLAlchemy and PostgreSQL 16, and React with TypeScript and Vite. FastAPI serves the built interface. See [architecture](ARCHITECTURE.md). The native app in `ios/` has its own [guide](IOS.md). Engineering rules are in [CONTRIBUTING](../CONTRIBUTING.md).

## Compose startup

Requirements: Docker Engine and Docker Compose. `./generate_config.sh` creates `.env` with a random POSTGRES_PASSWORD.

```sh
docker compose config --quiet
docker compose up --build -d
docker compose ps -a
curl --fail http://127.0.0.1:8080/api/v1/health/live
curl --fail http://127.0.0.1:8080/api/v1/health/ready
```

Kredenz is published on port 8080 of every network interface; WEB_PORT changes the port and WEB_BIND=127.0.0.1 limits it to the host. The one image is built by the `Dockerfile` in the root: Node builds the interface, and KREDENZ_WEB_DIR tells the API to serve it. PostgreSQL is private at db:5432. The database healthcheck gates migrations, which gate Kredenz. Startup does not create demo users or households. `docker compose down` stops services without deleting the database volume. Never automatically delete volumes. The build context uses a positive list and excludes local secrets, data, exports, photos and environments.

See [operations](OPERATIONS.md) for install, optional HTTPS, backup, restore, update and rollback. Allow the port only from the home network or VPN. Do not expose the database port.

## First-user setup

Kredenz has no passwords. Open it, open "Administration", create a household and then its users. Each user gets a personal link such as `https://kredenz.example.net/?user=alex`; opening it goes straight to that person's view. Without a link the browser continues as the last user, or asks who you are.

**Anyone who can reach the address can open every user and the administration page.** Keep Kredenz on the home network or behind a VPN. See [access](CONCEPTS.md#access).

Set KREDENZ_COOKIE_SECURE=false for plain HTTP (home network or local development), true for HTTPS; without the variable it is true. KREDENZ_ALLOWED_ORIGINS is an exact JSON origin list, such as `["http://127.0.0.1:8080"]`; adjust it for a different port or the deployment HTTPS origin. Apply Compose configuration changes with `docker compose up -d`. The [API contract](API.md) documents sessions and CSRF.

## Local development

Use Python 3.12, uv, Node 26 LTS and npm. Dependencies are locked in backend/uv.lock and frontend/package-lock.json.

```sh
cd backend
uv sync --frozen
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

API processes read POSTGRES_HOST, POSTGRES_PORT, POSTGRES_DB, POSTGRES_USER and POSTGRES_PASSWORD separately. Defaults are localhost:5432, database/user mise and an empty password. Compose reads .env; local processes need their own environment. Run `uv run alembic upgrade head` only against an explicitly chosen development database. For Vite HTTP use `KREDENZ_ALLOWED_ORIGINS='["http://127.0.0.1:5173"]' KREDENZ_COOKIE_SECURE=false`.

```sh
cd frontend
npm ci
npm run dev
```

Vite binds to 127.0.0.1:5173 and proxies to the API on 8000. Without a local DB, liveness stays 200 and readiness is 503. With a DB, readiness executes SELECT 1 using two-second connection and statement timeouts. The client refreshes status every five seconds.

## Private Mela storage and import API

Compose persists originals, sanitized images and thumbnails in the private media volume at /data. Local API processes default to the repository data/ directory; KREDENZ_DATA_DIR overrides the local path. Keep it outside the web root and Git. The database and media must be backed up together. Never remove the media volume during updates.

POST /api/v1/households/{household_id}/imports accepts one multipart file field with a .melarecipe or .melarecipes collection. It requires the existing session cookie, exact Origin and X-CSRF-Token. The report distinguishes created, updated, unchanged, failed and warnings by entry number. Global archive failures create no import rows. Raw originals are protected and source fields remain in their original language.

Limits in .env.example are configurable bytes/counts. Defaults are 500 MiB upload, 500 MiB expansion, 2,000 entries, 20 MiB per entry, 20 megapixels per image and 1 MiB for ordinary JSON requests. Bodies are streamed to these limits. A reverse proxy in front needs matching body limits and a read timeout of about 10 minutes, because an import answers only when it is complete; introduce a job worker before increasing long-running workloads significantly. Corrupt or unsupported images retain the recipe and original with a warning. Raster display copies support JPEG, PNG, WebP and GIF, contain no original metadata and never invoke external interpreters. Unknown yields/times remain flagged for review.

## Mobile library

Open your personal link; the library is the first view. Language, household and user are under settings (⚙). Expand “Import recipes” and paste the web address of a recipe, or choose a file and start the import. The progress display separates upload from processing; the report lists per-entry outcomes. Tap a recipe for original instructions, authorized photos and serving corrections. German input accepts a comma; English input accepts a point. Switching languages preserves the exact numerical draft. Reimporting preserves saved corrections; conflicting new source yields require review.

Library/detail hash links support reload and browser back/forward. Their household IDs confer no authority: the server checks every request. Missing photos use a neutral placeholder; missing or ambiguous nutrients receive no invented score. The ⚙ control opens settings. The system-status disclosure opens live diagnostics.

“Sort recipes” lists every recipe with its type, unreviewed ones first. To prepare a whole collection or a cookbook with an agent such as Claude Code, use the [`kredenz-recipes` skill](../.claude/skills/kredenz-recipes/SKILL.md) and upload the resulting JSON file in the same import form. Kredenz itself never calls an AI service.

## Weekly voting

Open Discover. It shows this week, from Friday on the next one, and says what the week needs. "Start choosing" deals the cards for everyone; each person votes independently with swipe gestures or the four labeled buttons. The heading shows the type of dish and how many cards are left. The last vote can be undone, and every choice can be changed until the week is confirmed. When enough dishes match, "Fill the week" creates a draft plan. With too few, "Show new cards" continues the same round. While others are still choosing, the page updates by itself. The sliders button changes who takes part. There is one round per household and week. The rules are in [MATCHING.md](MATCHING.md#how-many-cards).

Administration sets the amounts of a normal week for each household and shows how many cards they take.

## Demo

"Start demo" in Administration creates a marked household with the 42 recipes in `backend/app/modules/demo/recipes.json` and two users. Open it as `demo`. The other one votes by itself, at random, as soon as the person has no cards left; `demo/partner.py` contains the odds. Everything else is ordinary Kredenz, so the demo needs no special cases elsewhere. "Reset demo" deletes the household's rows and files and sets it up again; "End demo" also removes the two users. Only the marked household is ever deleted, and demo users cannot join real households. To change the recipes, edit the JSON file; `test_demo.py` checks it.

## Weekly planning

Open Week and create a Monday-based draft. Optionally select the matching vote for that week; manual selection is visibly identified. Add meals, select the people eating, enter their portions and add accountless guests. Choose an existing cooking batch to link dinner and packed lunches, including a previous Sunday's batch. Source recipes remain pinned; manual meals explicitly show unavailable ingredient/nutrition/preparation data.

The plan shows consumption totals and proposed production separately. Confirm only after resolving blocking conflicts. Editing or locking a confirmed meal creates a new draft and keeps the accepted plan until replacement confirmation. Historic production figures are labeled as recorded at confirmation; a shared batch can have a different live total after another week adds demand. Cooking-resource and food-safety approval is a separate later step and is not claimed by manual week confirmation.

## Local nutrition data and corrections

The app needs no external AI or runtime food service. Download the BLS 4.0/2025-DE package from the [official source](https://blsdb.de/download), keep its workbooks outside Git and read the supplied license. Copy the data and component workbooks into the container's temporary directory, then run local administration:

```sh
docker compose cp /local/path/BLS_4_0_Daten_2025_DE.xlsx web:/tmp/bls-data.xlsx
docker compose cp /local/path/BLS_4_0_Components_DE_EN.xlsx web:/tmp/bls-components.xlsx
docker compose exec web /app/.venv/bin/python -m app.cli import-bls --data /tmp/bls-data.xlsx --components /tmp/bls-components.xlsx --version 4.0
```

The local equivalent is `uv run python -m app.cli import-bls …` in backend with explicit development DB settings. Identical retries report unchanged. New datasets activate the current catalog without overwriting referenced profile history. The reader validates version, exact component/unit mappings and safe bounded XML. Original qualifiers remain unknown, never zero. Attribution: Max Rubner-Institut (2025), Bundeslebensmittelschlüssel (BLS), Version 4.0, Deutsche Nährstoffdatenbank, CC BY 4.0. Selected metric/provenance modifications are documented in the UI and NUTRITION.md.

In recipe details open the nutrition review. Select local foods, a confirmed household ingredient or a product label/custom profile. Review food state and edible mass; enter purchase quantity separately when needed. Changes require explicit reconfirmation. Coverage is per nutrient; a missing fibre value does not remove a valid protein density. Conflicting Mela/calculated values require source selection. Source text stays unchanged, and reimports preserve local corrections with review for changed fields.

The weekly plan's personal nutrition disclosure reports planned intake only. Empty days and missing values stay visible. Optional daily targets belong to the caller and have no defaults. Density tags/thresholds are configurable per household. Historical serving-basis changes are flagged, not silently rescaled. See [nutrition](NUTRITION.md), [API](API.md) and [concepts](CONCEPTS.md).

## Verification

```sh
cd backend
uv run pytest -q
# Enable actual PostgreSQL tests using local PostgreSQL 16 binaries:
KREDENZ_TEST_POSTGRES_BIN=/absolute/path/to/postgresql16/bin uv run pytest -q
```

Integration tests create fresh temporary clusters and databases; they never reset existing data. Without explicit PostgreSQL binaries those tests are skipped.

```sh
cd frontend
npm ci
npm run typecheck
npm test -- --run
npm run build
npx playwright install chromium
npx playwright test
# Include account workflows using a disposable PostgreSQL cluster:
KREDENZ_TEST_POSTGRES_BIN=/absolute/path/to/postgresql16/bin npx playwright test
```

Status browser tests use API 8000 with an intentionally unavailable database and Vite 4173. Account tests use separate API 8001 and Vite 4174 with independent caches and synthetic users. Ports must be free. Test servers stop their temporary clusters afterward. Without KREDENZ_TEST_POSTGRES_BIN only the status browser project runs. At root also run `docker compose config --quiet` with a synthetic password and `git diff --check`.

For isolated container acceptance from a clean checkout:

```sh
export POSTGRES_PASSWORD='synthetic-compose-acceptance-only'
export WEB_PORT=18080
docker compose -p kredenz-check config --quiet
docker compose -p kredenz-check up --build -d
curl -i http://127.0.0.1:18080/api/v1/health/live
curl -i http://127.0.0.1:18080/api/v1/health/ready
docker compose -p kredenz-check stop db
# Expect live 200 and ready 503, including the client status after refresh.
curl -i http://127.0.0.1:18080/api/v1/health/live
curl -i http://127.0.0.1:18080/api/v1/health/ready
docker compose -p kredenz-check start db
# Wait for database readiness, then expect ready 200 again.
curl -i http://127.0.0.1:18080/api/v1/health/ready
docker compose -p kredenz-check down
```

## API types

After changing the API, export OpenAPI in backend and regenerate client types:

```sh
uv run python -c 'import json; from pathlib import Path; from app.main import app; Path("openapi.json").write_text(json.dumps(app.openapi(), indent=2) + "\n")'
cd ../frontend
npm run api:types
```

## Specifications

[Purpose](PRODUCT.md) · [Features](FEATURES.md) · [Concepts](CONCEPTS.md) · [Design](DESIGN.md) · [Localization](I18N.md) · [Voting](MATCHING.md) · [Planning](OPTIMIZATION.md) · [Preparation](MEAL_PREP.md) · [Shopping](SHOPPING.md) · [Mela](MELA_IMPORT.md) · [Web import](WEB_IMPORT.md) · [Nutrition](NUTRITION.md) · [Architecture](ARCHITECTURE.md) · [Database](DATABASE.md) · [API](API.md)

## Offline behaviour and optional solver

The production service worker caches only the public shell and bundled de/en resources. If the server has not answered after one second, it opens the saved shell. Private copies and waiting entries are scoped to user and household in IndexedDB and stay on the device when another person is chosen. `api/client.ts` decides which reads are copied, `offline/connection.ts` whether the server can be reached, `offline/actions.ts` in which order entries are sent, and `offline/projection.ts` how they already count on screen. [Shopping](SHOPPING.md#everything-else-offline) describes the behaviour.

If a macOS Vite development process blocks in native FSEvents, start it with KREDENZ_VITE_POLLING=1. Browser test servers already use this polling fallback; production builds have no development file watcher. Browser tests also start a built preview on port 4175 to verify cold offline reload and public-only caching in both languages.


Optional CP-SAT scheduling: the portable reference scheduler remains the default. For local comparison use `uv sync --project backend --extra solver`, then `uv run --project backend --extra solver pytest -q backend/tests/test_planner_cp_sat.py`. For a container image set `KREDENZ_INSTALL_SOLVER=true` before building Compose; leave it false on unsupported architectures or when the extra dependency is unwanted. Explicit plan timing can select `solver: "cp_sat"` and a 1–60 second limit. The result reports solver status/limit, including incomplete search. Both schedulers still require the independent food-safety release checks; equipment feasibility alone grants no approval.

## Releasing

Versions follow [Semantic Versioning](https://semver.org); a beta is written `0.1.0-beta.1`.

1. Set the new version in `frontend/package.json` (`npm version --no-git-tag-version`), `backend/app/main.py` and `backend/pyproject.toml` (Python writes it `0.1.0b1`). Regenerate `backend/openapi.json` and both lock files. Point the install command in `README.md` and both website pages at the new version; the workflow checks this.
2. Add a section to [CHANGELOG.md](../CHANGELOG.md) whose heading is exactly the version.
3. Commit to `main`, then immediately tag that commit, because the README and the website already point at the new release. Name the tag `v<version>` and push the tag.

The release workflow checks that the versions match, runs all tests, builds the image for amd64 and arm64 and creates the GitHub release. Running it by hand on a branch builds everything and publishes nothing.

The image goes to Docker Hub as `kredenz` when the repository has the variable `DOCKERHUB_USERNAME` and the secret `DOCKERHUB_TOKEN`, an access token with read, write and delete permission. `.github/bundle.sh` collects the setup files in `kredenz.tar.gz`. They go into the image, where `setup` prints them for new installations and `update.sh`, and into the release. Without them the release is created from source only. To publish the image for an existing release later, set both and run the workflow again on its tag.

After each release the README also replaces the page on Docker Hub, with links made absolute by `.github/dockerhub-readme.sh`; the token needs its delete permission only for this. To refresh the page without a release, run the workflow “Docker Hub page” by hand.

The website in `site/` is plain HTML and is published by the pages workflow when it changes on `main`. The address in the legal notice comes from the repository secrets `IMPRINT_STREET`, `IMPRINT_TOWN` and `IMPRINT_EMAIL`; without them nothing is published. List new pages in `site/sitemap.xml`, except those marked `noindex`.
