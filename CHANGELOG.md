# Changelog

## Unreleased

- Add a recipe by pasting the address of its web page.
- Discover shows only as many cards as the week still needs, stops when it is covered and says when there is nothing left to decide.
- Everyone sees shared matches at once, sorted by main dishes, side dishes, breakfasts, snacks and desserts.
- Administration sets the dishes and portions of a normal week, now including side dishes, and shows how many cards that takes.
- A demo household with its own recipes and a second person who votes at random. It can be reset at any time.
- Every page shows the version, with a β while Kredenz is in beta.

API: `GET rounds/suggestion` is gone; `GET rounds/week` and `POST rounds/{id}/more` are new, and round views have a new shape.

## 0.1.0-beta.1

First public beta.

- Vote on dishes together, fill the week from the winners and shop from one list.
- Import recipes from Mela; corrections survive the next import.
- English and German, with the default language set in administration.
- Runs with Docker Compose on your own server, on amd64 and arm64.

Kredenz has no passwords: keep it in your home network or behind a VPN. Back up your data before every update.
