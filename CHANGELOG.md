# Changelog

## 0.1.0-beta.5

- Administration tells you whether there is a newer release. With the optional `updater` container it also installs it, after a backup. It is off unless you turn it on, because that container controls Docker: [how and what to consider](https://github.com/maxischuh/kredenz/blob/main/docs/OPERATIONS.md#update-with-a-button).
- A native iPhone app with all four tabs and a cooking view. It opens without a connection, also over plain HTTP at home. Choose from eight app icons in the settings, each with a light, dark, clear and tinted look. It is not in the App Store yet; [build it yourself](https://github.com/maxischuh/kredenz/blob/main/docs/IOS.md#build).

API: `GET` and `POST /admin/updates` and `GET /admin/updates/newest` are new.

Updating from 0.1.0-beta.4: run `./update.sh` as usual. For the button, then add the line `COMPOSE_PROFILES=updater` to `.env` and run `docker compose up -d`. It installs releases after this one.

## 0.1.0-beta.4

- Search the library by dish or ingredient, and narrow it by type, cuisine and total time.
- Recipes have a cuisine such as Asian, Indian or Italian. Kredenz suggests it from clear signs; you can change it in the recipe or under "Sort recipes".
- Wish for a certain dish in Discover or on its recipe page. It counts as your favourite and is the next card everyone else sees.
- Kredenz stays useful without a connection: open the week, its recipes, the cards already dealt and the library, and record votes, cooked and eaten meals or extra shopping items. They are sent as soon as the server can be reached. If someone changed the same thing meanwhile, you decide.
- The week shows each planned recipe in the version that was planned.
- Rearranging the week is quick and works by touch: hold a meal and pull it to another day. The two days trade places, lunch follows its dinner, and nothing waits for the server.
- Dinner comes first. Lunch is what an earlier dinner leaves, so filling the week never cooks for a weekday lunch, and adding a lunch starts with leftovers.
- Ticks on the shopping list show who bought something, in that person's colour or with their picture. Everyone in a household has a different colour.
- Nothing on the shopping list moves or flashes while changes are being sent. Messages about the connection have a fixed place, and questions wait until you open them.
- Away from home, the app opens after a short wait instead of hanging.

API: `GET recipes` accepts `q`, `cuisine` and `max_min`. `POST rounds/wishes` and `GET plans/{id}/recipes` are new. `POST shopping-items/manual` accepts `client_operation_id`, so a retry never adds an item twice. Shopping items carry `purchased_by`, and `packages` now covers the whole amount, bought or not. `GET me` returns `taken_colors`, members carry their `avatar`, `GET members/{id}/picture` is new, and `PUT me/avatar` answers 409 `AVATAR_COLOR_TAKEN`.

Updating from 0.1.0-beta.3: run `./update.sh` as usual. If people in a household have the same avatar colour, the one who joined first keeps it and the others get a new one, which they can change in the settings.

## 0.1.0-beta.3

- Installing and updating need nothing but Docker: the image carries its own setup files, and `update.sh` no longer uses `curl`.
- Backups with many photos also work on a Synology, where the end of the archive could be lost. `backup.sh` noticed this and stopped, so `update.sh` did not update either.
- On a Synology, backups and `.env` are readable only by their owner.
- The shopping list stays still while it synchronizes, a tick no longer flips back for a moment, and it asks for a decision only if the item itself changed in the meantime, right at the item.
- The start page, settings and administration use the width of a desktop window.

Updating from 0.1.0-beta.2: run `./update.sh` as usual. On a Synology it first runs the old `backup.sh`, so replace that file with the one from this release, then run `sudo ./update.sh`.

## 0.1.0-beta.2

- Add a recipe by pasting the address of its web page.
- Discover shows only as many cards as the week still needs, stops when it is covered and says when there is nothing left to decide.
- Everyone sees shared matches at once, sorted by main dishes, side dishes, breakfasts, snacks and desserts.
- Administration sets the dishes and portions of a normal week, now including side dishes, and shows how many cards that takes.
- A demo household with its own recipes and a second person who votes at random. It can be reset at any time.
- Every page shows the version, with a β while Kredenz is in beta.
- One image, `kredenz`, replaces `kredenz-api` and `kredenz-web`. The database keeps its own container and is cut off from every other network.
- `generate_config.sh` creates the settings, `backup.sh` backs up and `update.sh` installs the newest release.

API: `GET rounds/suggestion` is gone; `GET rounds/week` and `POST rounds/{id}/more` are new, and round views have a new shape.

Updating from 0.1.0-beta.1: [back up as described there](https://github.com/maxischuh/kredenz/blob/v0.1.0-beta.1/docs/OPERATIONS.md#back-up), unpack `kredenz.tar.gz` and move its files, including `.env.example`, over your installation. Keep your `.env`, then run `docker compose up -d --remove-orphans`. Your data stays where it is.

## 0.1.0-beta.1

First public beta.

- Vote on dishes together, fill the week from the winners and shop from one list.
- Import recipes from Mela; corrections survive the next import.
- English and German, with the default language set in administration.
- Runs with Docker Compose on your own server, on amd64 and arm64.

Kredenz has no passwords: keep it in your home network or behind a VPN. Back up your data before every update.
