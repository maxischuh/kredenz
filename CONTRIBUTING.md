# Contributing

Read [development](docs/DEVELOPMENT.md) and [concepts](docs/CONCEPTS.md), then the specification of the area you change.

- Write documentation, identifiers, comments, tests, migrations and commits in English.
- Ship German by default and selectable English, and include both translations with every feature ([I18N](docs/I18N.md)).
- Support one or many participants. Never hardcode names, pairs, portions or appliances.
- Keep private exports, photos, credentials and database contents out of Git and logs. Use synthetic fixtures. External AI stays optional and off.
- Enforce household boundaries on the server and never expose private votes through the API.
- Flag missing nutrients and uncertain mappings, never invent expiry rules and explain infeasible plans.
- Treat [API.md](docs/API.md) as the contract and test the behaviour you change.
