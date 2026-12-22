<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/header-dark.png">
  <img src="docs/assets/header-light.png" alt="Kredenz: vote on dishes, plan the week, shop once." width="880">
</picture>

# Kredenz

Meal planning for a household, on your own server. Kredenz turns your [Mela](https://mela.recipes) recipes into a week you agreed on and one shopping list. German by default, English for anyone who prefers it.

## Start

You need Docker with Compose.

1. Copy `.env.example` to `.env` and set `POSTGRES_PASSWORD`. To reach Kredenz from other devices, add the address you will type to `KREDENZ_ALLOWED_ORIGINS`, for example `["http://192.168.1.10:8080"]`.
2. Run:

   ```sh
   docker compose up --build -d
   ```

3. Open `http://<server-address>:8080`.

## Set up once

1. Open **Verwaltung** (Administration), create your household, then one user per person.
2. Give everyone their personal link, such as `http://192.168.1.10:8080/?user=alex`.
3. In the **Bibliothek** (Library), choose **Rezepte importieren** (Import recipes) and upload your Mela export.
4. On an iPhone, open your link in Safari and choose Share → Add to Home Screen.

## Every week

1. **Entdecken** (Discover): start a round. Everyone swipes through the dishes on their own.
2. **Woche füllen** (Fill the week): your matches become a draft. Adjust it and confirm.
3. **Einkauf** (Shopping): one list for the whole week, ticked off together.

## Good to know

- **There are no passwords.** Anyone who can reach Kredenz can open every user. Keep it in your home network or behind a VPN, never on the open internet.
- Your data stays on your server. Back it up before updating: see [operations](docs/OPERATIONS.md), which also covers HTTPS, restore and rollback.

## More

[Purpose](docs/PRODUCT.md) · [Features](docs/FEATURES.md) · [Concepts](docs/CONCEPTS.md) · [Ideas](docs/IDEAS.md)

[Operations](docs/OPERATIONS.md) · [Development](docs/DEVELOPMENT.md) · [Design](docs/DESIGN.md) · [API](docs/API.md) · [Contributing](CONTRIBUTING.md)
