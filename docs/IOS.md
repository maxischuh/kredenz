# iPhone app

A native app for iOS 26 and newer in `ios/`, next to the web app. It has the four tabs, the cooking view and personal settings. It uses the same API, texts, fonts and colors, and needs no change on the server.

## What stays on the web

Administration, file imports, sorting recipes by type, ingredient mapping, stores, components, editing stock and alternative weeks. The app opens the matching web page.

## Layout

| Path | Responsibility |
| --- | --- |
| ios/KredenzKit/ | Swift package without any interface: API client, offline storage, rules, texts. Tests run on the Mac |
| ios/Kredenz/Design/ | Fonts, colors, icons and shared controls |
| ios/Kredenz/Features/<name>/ | One folder per feature, named like `frontend/src/features` |
| ios/KredenzUITests/ | Flows in the Simulator against the synthetic test server |
| ios/Tools/ | Type generator and helpers for the UI tests |
| ios/Config/ | Build settings and Info.plist |

There are no third-party packages at run time.

## Shared with the web app

- **API types** come from `backend/openapi.json`. After a change, run `python3 ios/Tools/APITypes/generate.py`. `schemas.json` next to it lists the types the app uses. `--check` fails if the result is out of date.
- **Texts** are links to `frontend/src/i18n/{en,de}.json`. Texts only the iPhone needs are in `ios/KredenzKit/Sources/KredenzKit/Resources/Texts/`. Tests check that both languages are complete and every used key exists.
- **Rules** for arranging the week, settling shopping conflicts and reading ingredients exist in both clients. Both test them against `tests/fixtures/shared/`. Change the fixture first, then both clients.

## Connection

People enter the address they open in the browser. The app sends it as `Origin`, keeps the session cookie and the CSRF token like a browser, and listens for shopping changes over the same WebSocket. `Info.plist` allows plain HTTP to any address, because most servers at home have no certificate.

## Moving meals

Holding a meal in the week lifts it. The week then shows what letting go would do: days are measured once when the meal is lifted, and the middle of the card decides the day. `MealDragging.swift` uses its own gesture instead of the system's drag and drop, because the system shows no preview of a trade and flies the picture back after a drop. Everyone who cannot drag finds a menu for moving it on the meal's page.

## App icons

`ios/Tools/icons.py` builds all icons from the bowl in `frontend/public/icon.svg` and the bundled fonts, as layers for Liquid Glass. Each has colors for light, dark, and clear or tinted. After a change, run `python3 ios/Tools/icons.py`; it needs fontTools, Pillow and Xcode. `--out FOLDER` shows all looks without touching the app. A new icon also needs a case in `AppIconPicker.swift`, a name in both languages, and its place in the build setting `ASSETCATALOG_COMPILER_ALTERNATE_APPICON_NAMES`.

The Simulator of iOS 26.2 cannot show the system's message about a new icon and then refuses further changes until it restarts. `AppIconTests` skips itself there; use a newer one.

## Offline

Unlike the web app over plain HTTP, the app also starts without the server. SwiftData keeps the last copies and the waiting entries, separated by user and household. Entries follow the rules in [Shopping](SHOPPING.md): one operation ID each, sent in order, and a question when someone changed the same thing.

## Build

Open `ios/Kredenz.xcodeproj` in Xcode 27 or newer. The Simulator needs no account. For a real iPhone, create `ios/Config/Local.xcconfig`, which Git ignores:

```
DEVELOPMENT_TEAM = YOUR_TEAM_ID
KREDENZ_BUNDLE_ID = com.example.kredenz
```

With a free Apple ID an installation lasts seven days. TestFlight needs a membership in the Apple Developer Program.

## Tests

```sh
cd ios/KredenzKit && swift test
```

UI tests need the synthetic server on port 8001, and a week in its demo household:

```sh
cd frontend && ../backend/.venv/bin/python ../backend/tests/serve_e2e.py
python3 ios/Tools/demo_week.py
python3 ios/Tools/flaky_proxy.py
```

The proxy takes the connection away in `OfflineTests`. Run the tests with the Kredenz scheme. They vote and shop in the demo household; restart the server for a fresh one. GitHub runs the package tests and builds the app, but not the UI tests.
