# Working on Kredenz

Kredenz is a self-hosted web app for planning a household's meals: a recipe library, voting, a weekly plan, cooking and a shared shopping list. A native iPhone app uses the same server. The rules in [CONTRIBUTING.md](CONTRIBUTING.md) apply to every change. This file adds what coding agents need to work here.

## Where things are

| Path | Content |
| --- | --- |
| `backend/app/modules/<name>/` | One domain each, usually `routes.py`, `service.py`, `schemas.py` and `models.py` |
| `backend/app/core/` | Settings, database session, identity, errors, clock |
| `backend/migrations/versions/` | Numbered Alembic migrations |
| `frontend/src/features/<name>/` | Views and their unit tests |
| `frontend/src/i18n/` | `en.json` and `de.json`, formatting and number input |
| `frontend/src/offline/` | Offline copies and synchronization |
| `frontend/e2e/` | Playwright tests |
| `ios/` | Native iPhone app: `KredenzKit/` holds the logic, `Kredenz/` the interface |
| `tests/fixtures/shared/` | Examples for rules that exist in both the web app and the iPhone app |
| `site/` | Public website, plain HTML in English and German |
| `docs/` | Specifications |

Read the specification before changing an area: [concepts](docs/CONCEPTS.md), [design](docs/DESIGN.md), [voting](docs/MATCHING.md), [planning](docs/OPTIMIZATION.md), [cooking](docs/MEAL_PREP.md), [shopping and offline use](docs/SHOPPING.md), [nutrition](docs/NUTRITION.md), [web import](docs/WEB_IMPORT.md), [Mela import](docs/MELA_IMPORT.md), [iPhone app](docs/IOS.md), [database](docs/DATABASE.md), [architecture](docs/ARCHITECTURE.md). Specifications describe intended behavior, so check the code as well.

## Commands

Backend, from `backend/` (Python 3.12, uv):

```sh
uv sync --frozen
uv run pytest -q
uv run pytest -q tests/test_rounds.py
```

Frontend, from `frontend/` (Node 26, npm):

```sh
npm ci
npm run typecheck
npm test -- --run
npm test -- --run src/i18n/i18n.test.ts
npm run build
npx playwright test
```

iPhone app, from the repository root (macOS with Xcode 27 or newer):

```sh
python3 ios/Tools/APITypes/generate.py --check
swift test --package-path ios/KredenzKit
```

If the build cannot find `SwiftDataMacros`, the command line uses the Command Line Tools instead of Xcode. Put `DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer` before the command.

The UI tests run in the Simulator and need a test server, see [iPhone app](docs/IOS.md#tests). CI builds them but does not run them.

- **PostgreSQL tests are skipped, and the run still succeeds,** unless `KREDENZ_TEST_POSTGRES_BIN` is the absolute path to the PostgreSQL 16 `bin` directory. This covers most API tests and all browser tests except the status project. Set it for both `pytest` and `playwright`, and never report a run with skipped tests as a full pass.
- Browser tests start their own servers from `backend/.venv`, so run `uv sync --frozen` first. Ports 8000, 8001, 4173, 4174 and 4175 must be free.
- Tests create disposable databases. Never point tests or migrations at a database with real data, and never delete Docker volumes.

[Development](docs/DEVELOPMENT.md) covers local servers, Compose, the optional solver and releases.

## When you change something

**API.** Update [API.md](docs/API.md), then regenerate the contract files and the types of the iPhone app. CI fails if they differ.

```sh
cd backend
uv run python -c 'import json; from pathlib import Path; from app.main import app; Path("openapi.json").write_text(json.dumps(app.openapi(), indent=2) + "\n")'
cd ../frontend
npm run api:types
cd ..
python3 ios/Tools/APITypes/generate.py
```

Never edit the generated files by hand.

**Household data.** Put routes below `/api/v1/households/{household_id}` and check membership on the server. There is [no login by design](docs/CONCEPTS.md#access), but anonymous callers still get 401 and non-members 404. `test_household_boundary.py` checks every such route.

**Errors.** Raise them with `fail()` from `app/core/errors.py` and a stable code. Add `errors.<CODE>` to both dictionaries; the interface never shows server messages.

**Interface text.** Add every key to `en.json` and `de.json` with the same variables and plural forms. Use the helpers in `i18n/format.ts` for numbers and dates. The iPhone app reads the same two files. See [I18N.md](docs/I18N.md).

**Rules in both apps.** Arranging the week, settling shopping conflicts and reading ingredients exist in the web app and the iPhone app. Change the example in `tests/fixtures/shared/` first, then both apps.

**Database.** Add a new numbered migration and describe it in [DATABASE.md](docs/DATABASE.md). Do not edit released migrations. Test with existing rows, not only an empty database.

**Layout.** Follow [DESIGN.md](docs/DESIGN.md). Check both languages, light and dark mode, 320 px width and a desktop window.

**Browser tests.** Add a new spec file to `testMatch` in `frontend/playwright.config.ts`, otherwise it never runs.

**Calculations.** Keep them free of network and database access, and pass the time in instead of reading the clock.

**Recipes.** To sort, enrich or add recipes, follow the [kredenz-recipes skill](.claude/skills/kredenz-recipes/SKILL.md).

## Before you finish

1. Run the tests for what you changed, plus `npm run typecheck` for frontend work and `git diff --check`.
2. Update the affected documentation in the same change.
3. Check the diff for private data. This repository is public: no names, addresses, credentials, real recipes from private collections, or details of anyone's devices or network, including in commit messages.
4. Say which checks you ran and which you did not.

Commit, push, tag or release only when asked. Pushing a version tag publishes a release, and changes to `site/` on `main` go live.
