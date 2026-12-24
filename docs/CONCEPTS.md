# Concepts

The ideas the data model and behaviour are built on.

## Four different groups of people

Household membership, voting eligibility, meal demand (who eats, how much) and available cooks are separate. Someone can live in the household without voting this week, eat without cooking, or join as a guest without an account.

## Production and consumption

A **meal** is something eaten on a day. A **production** is something cooked once. Several meals can draw on one production, across week boundaries, so Sunday's dinner and Monday's lunch are bought and cooked once. Shopping follows productions, never the number of dates.

## Private, then shared

Everyone chooses on their own. A dish shows as a match as soon as everyone likes it; everything else stays hidden while someone is still choosing. A "no" always wins; a "maybe" is a weak yes.

A refused dish is quietly dropped, and Kredenz never says who refused it. Dishes others liked come first, which keeps voting short; Kredenz does not say so on the card. In a household of two, a dish that never becomes a match still lets you guess.

## Drafts, confirmation and release

Planning produces drafts. Confirming keeps a snapshot that later edits cannot rewrite. Releasing a plan for cooking is a separate, deliberate step with its own checks.

## Never invent facts

- Unknown servings, quantities, nutrients and working times stay unknown and are flagged.
- Estimates are labeled, and a person's correction always wins over an import or an estimate.
- Shelf life comes only from reviewed rules. Processing or combining food never resets an expiry date.
- Source recipe text stays unchanged and in its original language.

## Explicit stock

The plan, the release and what physically happened are separate records. Stock changes because someone recorded it, not because time passed. Exact decimal arithmetic is used, and unresolved quantities are shown separately instead of being guessed ([shopping](SHOPPING.md), [preparation](MEAL_PREP.md)).

## Explain what does not work

An infeasible week reports why (no match, review needed, time, equipment, expiry, locked meal) and what would fix it, instead of silently dropping a constraint.

## Offline without surprises

Shopping changes and records of cooking and eating carry an operation ID and the revision they were based on. Retries are harmless, and real conflicts are shown to a person. Changing the plan itself needs a connection, because it affects everyone's amounts.

## AI stays outside

Kredenz calls no AI service. An agent may prepare a recipe file, which Kredenz validates like any other input.

## Access

There are no passwords. A session only records which user a browser chose, so **the network is the access control**: anyone who can reach the address can open every user and administration. This suits a home network or VPN and is not safe on the public internet. The server still checks household membership on every request and never returns another person's votes, which keeps the API ready for real authentication.
