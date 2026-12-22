# Contributing

Read [development](docs/DEVELOPMENT.md) and [concepts](docs/CONCEPTS.md), then the specification of the area you change.

- Write documentation, identifiers, comments, tests, migrations and commits in English.
- Ship English by default and selectable German, and include both translations with every feature ([I18N](docs/I18N.md)).
- Support one or many participants. Never hardcode names, pairs, portions or appliances.
- Keep private exports, photos, credentials and database contents out of Git and logs. Use synthetic fixtures. External AI stays optional and off.
- Enforce household boundaries on the server and never expose private votes through the API.
- Flag missing nutrients and uncertain mappings, never invent expiry rules and explain infeasible plans.
- Treat [API.md](docs/API.md) as the contract and test the behaviour you change.

## License of contributions

Kredenz is licensed under the [GNU Affero General Public License v3.0](LICENSE). The project owner may also offer it under other terms, such as a hosted service or a commercial license.

By submitting a contribution you confirm that you wrote it or have the right to submit it. You license it under the AGPL-3.0, and you grant Maximilian Schuh a perpetual, worldwide, non-exclusive, royalty-free, irrevocable right to use, modify, distribute, sublicense and relicense it under any terms, including commercial ones. You keep the copyright to your work.
