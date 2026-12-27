<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/header-dark.png">
  <img src="docs/assets/header-light.png" alt="Kredenz: vote on dishes, plan the week, shop once." width="880">
</picture>

# Kre·denz

**[kʁeˈdɛnts]** · *die*, German noun, feminine

1. **Sideboard**, credenza: where the dishes stand ready before a meal.
2. **Meal planner** for a household: everyone votes on dishes, the winners fill the week, and one shopping list comes out of it.

Kredenz runs on your own server and works with [your own recipes](https://maxischuh.github.io/kredenz/recipes.html): paste a web address or import a collection, for example from [Mela](https://mela.recipes). The app speaks English and German.

[Website](https://maxischuh.github.io/kredenz/) · [Releases](https://github.com/maxischuh/kredenz/releases) · Version 0.1.0 *β*

## Start

You need a computer that stays on, with Docker and Compose. An old laptop or a used mini computer is enough: see [hardware for little money](https://maxischuh.github.io/kredenz/hardware.html).

1. Get the setup files. They come out of the [Kredenz image](https://hub.docker.com/r/maxischuh/kredenz) itself, for x86-64 or ARM64:

   ```sh
   docker run --rm maxischuh/kredenz:0.1.0-beta.4 setup | tar -xz
   cd kredenz
   ```

2. Create the settings. The script asks for the port and the address people will open, and creates a random database password:

   ```sh
   ./generate_config.sh
   ```

3. Start it. Docker also downloads PostgreSQL:

   ```sh
   docker compose up -d
   ```

4. Open the address the script printed.

Later, `./update.sh` backs up your data and installs the newest release. If you want, Administration gets [a button for that](docs/OPERATIONS.md#update-with-a-button). `./backup.sh` only backs up.

To build Kredenz from source instead, see [development](docs/DEVELOPMENT.md#compose-startup).

**Rather not run a server?** A hosted version does not exist yet. [Vote on whether it should, and what it may cost](https://github.com/maxischuh/kredenz/discussions/2). The poll shows totals, not who voted.

## Set up once

1. Open **Administration**. Choose the default language, create your household, then add one user per person. Under **Normal week**, set how many main dishes, side dishes and portions you need.
2. Give everyone their personal link, such as `http://192.168.1.10:8080/?user=alex`.
3. In the **Library**, choose **Import recipes** and paste the web address of a recipe, upload your Mela export, or one of the [example files](examples/README.md). To look around first, start the **Demo** in Administration: it brings its own recipes and a second person who votes at random.
4. On an iPhone, open your link in Safari and choose Share → Add to Home Screen.

## Every week

1. **Discover**: everyone swipes on their own, only until the week is covered. If there are too few matches, a few new cards follow.
2. **Fill the week**: your matches become a draft. Adjust it and confirm.
3. **Shopping**: one list for the whole week, ticked off together.

## Good to know

- **There are no passwords.** Anyone who can reach Kredenz can open every user. Keep it in your home network or behind a VPN, never on the open internet.
- Your data stays on your server. Keep copies of `backups/` on another disk: see [operations](docs/OPERATIONS.md), which also covers HTTPS, restore and rollback.

## More

[Purpose](docs/PRODUCT.md) · [Features](docs/FEATURES.md) · [Concepts](docs/CONCEPTS.md) · [Ideas](docs/IDEAS.md)

[Operations](docs/OPERATIONS.md) · [Development](docs/DEVELOPMENT.md) · [iPhone app](docs/IOS.md) · [Design](docs/DESIGN.md) · [API](docs/API.md) · [Contributing](CONTRIBUTING.md)

## License

Copyright © 2026 Maximilian Schuh. Kredenz is free software under the [GNU Affero General Public License v3.0](LICENSE): you may use, change and share it. If you offer a changed version to others, including over a network, you must give them its source code. The fonts, photos and device frames on the website keep their own licenses, listed there, in `site/fonts` and in `site/images`.
