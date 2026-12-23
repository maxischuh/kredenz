# Changelog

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
