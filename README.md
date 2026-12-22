<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/header-dark.png">
  <img src="docs/assets/header-light.png" alt="Kredenz: vote on dishes, plan the week, shop once." width="880">
</picture>

# Kre·denz

**[kʁeˈdɛnts]** · *die*, German noun, feminine

1. **Sideboard**, credenza: where the dishes stand ready before a meal.
2. **Meal planner** for a household: everyone votes on dishes, the winners fill the week, and one shopping list comes out of it.

Kredenz runs on your own server and works with the recipes you already have in [Mela](https://mela.recipes). The app speaks English and German.

[Website](https://maxischuh.github.io/kredenz/) · [Releases](https://github.com/maxischuh/kredenz/releases) · Status: beta

## Start

You need Docker with Compose.

1. Copy `.env.example` to `.env` and set `POSTGRES_PASSWORD`. To reach Kredenz from other devices, add the address you will type to `KREDENZ_ALLOWED_ORIGINS`, for example `["http://192.168.1.10:8080"]`.
2. Run:

   ```sh
   docker compose up --build -d
   ```

3. Open `http://<server-address>:8080`.

## Set up once

1. Open **Administration**. Choose the default language, create your household, then add one user per person.
2. Give everyone their personal link, such as `http://192.168.1.10:8080/?user=alex`.
3. In the **Library**, choose **Import recipes** and upload your Mela export, or one of the [example files](examples/README.md) to look around first.
4. On an iPhone, open your link in Safari and choose Share → Add to Home Screen.

## Every week

1. **Discover**: start a round. Everyone swipes through the dishes on their own.
2. **Fill the week**: your matches become a draft. Adjust it and confirm.
3. **Shopping**: one list for the whole week, ticked off together.

## Good to know

- **There are no passwords.** Anyone who can reach Kredenz can open every user. Keep it in your home network or behind a VPN, never on the open internet.
- Your data stays on your server. Back it up before updating: see [operations](docs/OPERATIONS.md), which also covers HTTPS, restore and rollback.

## More

[Purpose](docs/PRODUCT.md) · [Features](docs/FEATURES.md) · [Concepts](docs/CONCEPTS.md) · [Ideas](docs/IDEAS.md)

[Operations](docs/OPERATIONS.md) · [Development](docs/DEVELOPMENT.md) · [Design](docs/DESIGN.md) · [API](docs/API.md) · [Contributing](CONTRIBUTING.md)

## License

Copyright © 2026 Maximilian Schuh. Kredenz is free software under the [GNU Affero General Public License v3.0](LICENSE): you may use, change and share it. If you offer a changed version to others, including over a network, you must give them its source code. The fonts and photos on the website keep their own licenses, listed there and in `site/fonts`.
