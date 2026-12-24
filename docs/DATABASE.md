# Relational schema and migrations

Add tables incrementally per task. UUID primary keys, timestamptz instants, date calendar days, NUMERIC(14,4) quantities. Mutable records start at revision 1 with updated_at. Each household-scoped row carries household_id. Use composite foreign keys to unique (household_id,id) pairs to prevent cross-household references.

## Identity and library

| Table | Fields and invariants |
| --- | --- |
| users | id, login_normalized UNIQUE, disabled_at, ui_language NOT NULL DEFAULT 'de' CHECK (ui_language IN ('de','en')) |
| user_avatars | user_id UNIQUE, color NOT NULL DEFAULT 'orange' with a check for the palette, picture_id and picture both set or both NULL. No row means the default |
| households | id, name, IANA timezone initially Europe/Berlin |
| memberships | household_id, user_id, joined_at, left_at. Partial unique index for one active record per user and household |
| sessions | user_id, token_digest UNIQUE, expires_at, revoked_at |
| imports | actor_id, file_digest, started_at, completed_at, status, counts |
| import_items | import_id, entry_index, source_key, result, error_code. UNIQUE(import_id,entry_index) |
| recipes | source, source_key, current_version_id, archived_at. UNIQUE(household_id,source,source_key) |
| recipe_versions | recipe_id, digest, raw_ref, title, servings, prep_min, cook_min, total_min, nutrition_raw, instructions_raw, source_url. UNIQUE(household_id,recipe_id,digest) |
| recipe_overrides | recipe_id, field, value_json, based_on_version_id, needs_review. Unique per recipe and field |
| media | version_id, position, mime, storage_key, thumbnail_key, byte_size. Unique position per version |

Start with nullable current_version_id. Create version and set pointer in one transaction. Enforce that the target belongs to that recipe. Keep old versions readable for prior plans. Unknown values are NULL.

## Participation

| Table | Fields and invariants |
| --- | --- |
| rounds | week_start on local Monday, state draft/open/closed. Unique per household and week |
| round_members | round_id, membership_id, active. Unique pair |
| round_recipes | round_id, recipe_id, version_id, dish_type, position, wished. Pin version on inclusion |
| votes | round_id, membership_id, recipe_id, choice. Unique triple. FKs to round_members and round_recipes |
| plans | week_start, variant, state draft/confirmed/superseded, input_revision. At most one confirmed plan per household week |
| meals | plan_id, local_date, slot, recipe_version_id, locked, production_id. Multiple meals per day |
| diners | meal_id, nullable membership_id and guest_key, portions > 0. Exactly one identity per row, unique within meal |
| productions | recipe_version_id, planned_at, yield_portions > 0, optional actual_portions. Link dinner and later meals across weeks |
| availability | membership_id, local_date, active_minutes >= 0, available_from, available_until |

Plan changes create revisions. Preserve confirmed participation snapshots. Departing members lose access immediately. Avoid cascade deletion of historical meals. Reserve resources once on confirmation.

## Components and shopping

| Table | Fields and invariants |
| --- | --- |
| ingredients, aliases | canonical_name, state, default_unit, category. Resolve aliases by source language and state |
| nutrient_profiles | ingredient_id, source, source_version, basis_g, kcal, protein_g, fibre_g, carbs_g, fat_g, confirmed |
| components, recipe_components | component_version_id, recipe_version_id, output_quantity, unit, preparation_variant |
| component_inputs | component_version_id, ingredient_id, raw_line, purchase_qty, edible_qty, unit, confirmed |
| lots | ingredient_id or component_version_id, quantity, unit, status, prepared_at, opened_at, use_by, frozen_at, thawed_at |
| allocations | lot_id, production_id, quantity > 0. Active reservations cannot exceed stock |
| stores, sections, product_locations | store_id, label, sort_order, ingredient_id, section_id. Location overrides per store |
| shopping_items | list_id, ingredient_id, state, unit, required_qty, purchase_qty, checked, purchased_by, manual, revision |
| operations | actor_id, client_operation_id, request_digest, result. Unique per actor and operation |
| resources, steps, dependencies | Capacity, duration, resource units, predecessors, active cooks, yield |

Index household searches by household_id first then week, status or foreign key. Test constraints with invalid inserts and migrations with empty and populated test databases.

## Identity implementation

Migration 0002 adds identity tables and technical login_limits. Mutable identity records have revision and updated_at. Global users and sessions are not scoped to one household. Memberships have a unique (household_id,id) pair, a partial active-membership index, a user_id index, and role/date check constraints.

Sessions also store an independent random CSRF token, which is not sufficient for authentication. Raw session cookies are not stored. Migration 0023 drops login_limits, users.password_hash and memberships.role ([why](CONCEPTS.md#access)). Write dependencies commit before sending their responses and roll back on failure.

Migration 0024 adds user_avatars. The 256-pixel picture is stored in the row, so replacing or removing it is transactional and leaves no file behind; it is part of the database dump, not the media volume. picture_id changes with every upload.

## Import implementation

Migration 0004 adds imports, import_items, recipes, recipe_versions, recipe_overrides and media. Composite foreign keys enforce household ownership and the recipe identity of current/baseline versions. Recipe.current_version_id starts nullable, is assigned after the immutable version is flushed, and references the unique (household_id,recipe_id,id) version tuple. Multiple source versions and local serving corrections coexist. Current-pointer and cross-household constraint failures are tested with invalid writes. The shared declarative base and record mixin now live in core/models.py; accounts re-exports Base for compatibility.

Preflight completes before persistent import records. The request uses one outer transaction and per-recipe savepoints; failed entries do not undo other valid entries. New generated objects are tracked for rollback cleanup. A definitive failed commit checks references before deleting new files. On an indeterminate lost database acknowledgement, private objects are retained rather than risking deletion of successfully committed originals. Such unreferenced objects may need operational review after a crash; never delete existing files speculatively.

## Voting implementation

Migration 0005 adds rounds, round_members, round_recipes and votes. Composite foreign keys enforce household ownership and membership/recipe inclusion before a vote can exist. Round recipes pin a version belonging to that recipe. A Monday check and household/week uniqueness enforce the documented round identity. Vote choices have a database check; the unique round/member/recipe tuple prevents duplicate votes. Open/closed behavior and effective active participation are service invariants enforced inside the existing household write lock. Closed rounds preserve their effective member snapshot; ended memberships retain historical rows without retaining access.

## Weekly plan implementation

Migration 0006 aligns database revision defaults on all voting tables with the common record mixin; metadata comparison now checks server defaults. Migration 0007 adds plans, productions, meals and diners. Composite household foreign keys protect plan ancestry, round association, production reuse, pinned recipe versions and diner memberships. Production/meal source identity is either a recipe version or a manual title. Guest/member identity is exclusive and unique within each meal, with positive NUMERIC(14,4) portions. Plans have a partial household/week uniqueness constraint for confirmed state, Monday and positive input_revision checks, and an optional immutable confirmed_snapshot JSON object. Meal/production lookup indexes start with household_id. planned_at and actual_portions remain nullable until known; no cooking time or yield is invented.

## Nutrition implementation

Migration 0008 adds public food_datasets/food_entries and private ingredients, aliases, nutrient_profiles, recipe_ingredients, recipe_nutrition_preferences, nutrition_targets and nutrition_settings. An active-source partial unique index and local import lock serialize BLS activation; immutable file-pair identities make retries safe. Public food rows contain no household data. Private references use household/ingredient/version composite keys, including current profile pointers and source-choice baselines. Nutrient concentrations use NUMERIC(20,8) to retain verified BLS precision; edible/purchase/portion/target amounts use NUMERIC(14,4). Negative nutrient values and invalid profile references are database-rejected. Nullable values retain unknowns and source qualifiers live in provenance JSON.

The populated-0007 upgrade streams stored recipe source lines and backfills unconfirmed mappings without quantities/profiles. Later imports create lines in the recipe savepoint. Reimports preserve local mappings on unchanged source lines and retain changed local values unconfirmed. Exact-match reservation prevents positional reassignment from consuming a different unchanged source mapping. No source body or private profile is logged.

## Components, stock and shopping implementation

Migration 0009 adds components/component_versions/component_inputs, recipe_components, ingredient_conversions, lots/allocations, stores/sections/product_locations and shopping_lists/shopping_items. Immutable component versions pin output, variant, allergens and explicit reuse review. A composite household/version/source-line reference makes each recipe component replace one original line. RecipeIngredient.purchase_confirmed is independent of nutrition confirmation; populated upgrades preserve existing confirmed, known purchase mappings. Unknown state/mass/nutrients never become inferred shopping quantities.

Lot identity is ingredient XOR component version, with original unit, status, provenance/location, separate preparation/opening/cooling/freezing/thawing instants and best-before/use-by. Unknown/exclusive/not_required deadline policy is checked against nullable use_by. An optional household shopping_item_id records a purchase-credit transfer. Allocations pin lot/production/need, positive original-lot-unit quantity, active/manual state and revision. Fixed reservations survive recalculation. Triggers lock the lot and prevent concurrent active totals exceeding stock, including direct SQL; a reserved lot cannot shrink below its active total or change unit. Service writes additionally serialize through the household lock.

One consolidated shopping_list per household carries applied store, input digest, conflicts, component summaries and production provenance. Household/list/identity uniqueness preserves item IDs across recalculation, including archived generated rows and manual items. required_qty is net after stock; purchased_qty is retained credit, purchase_qty is the current rounded total target, and stock_qty is separately visible. Derived allocation/list quantities use unconstrained PostgreSQL NUMERIC to preserve the finite 40-digit Decimal results rather than fixed-scale rounding an allocation beyond stock. User-entered fields retain NUMERIC(14,4). Composite foreign keys reject cross-household references; product section references also enforce the selected store. Downgrading an empty schema and upgrading populated 0008 mappings are tested. Do not downgrade production with inventory or shopping data without a verified backup and an explicit recovery plan.


Migration 0010 persists shopping operations with actor ID, household/item composite reference, client UUID, canonical request digest and immutable original JSON response. A unique actor/client UUID constraint plus household/actor transaction locks makes concurrent replay atomic across API processes. No client-supplied actor or authentication token is stored. Back up before downgrade: reverting 0010 removes retry history, so old offline requests must not be replayed against a restored pre-operation database without reviewing/resetting client queues.

Migration 0011 adds plan_variants with source plan/revision, input digest, request settings, mode, immutable unchecked result and server-created meal inputs, plus an optional applied-plan reference. Both plan references include household_id. Deterministic result IDs reuse an identical comparison without duplicate rows. Applied-plan identity makes repeated application nonduplicating. Planner results are excluded from their own input digest; relevant source revisions, membership/votes and purchase credits are included. Preview calculations write no inventory or shopping rows.


## Cooking facts

Migration 0012 adds kitchen_resources, cook_availability, recipe_workflows, workflow_resources and plan_timing. Resources and cooks have independent identities; membership and resource references use household composite foreign keys. Workflow step/dependency arrays are one atomically revisioned reviewed snapshot, scoped to a pinned recipe version. workflow_resources protects every referenced physical resource relationally. Batch serving quantities use NUMERIC(14,4). Availability intervals and timing settings retain offset-aware instants in validated JSON snapshots; the pure scheduling adapter converts them conservatively to integer minutes. Plan timing records its reviewed plan revision, making later changes visibly stale. No migration seeds appliances, people or expiry rules.


Migration 0013 adds kitchen_storage, kitchen_allergens, diner_requirements and cooking_releases. Shared safety requirements separate member/guest identities and use household-scoped canonical allergen IDs. Recipe workflows add source_digest; pre-existing empty digests require renewed review. Cooking releases retain actor membership, original request digest, resulting full input digest, a schedule snapshot and a positive per-plan sequence, with composite household references and uniqueness. The sequence orders releases even under identical injected clocks. Fixed allocation rows protect approved physical lots; the original request digest preserves exact retry identity after those holds enter the resulting digest. Derived release snapshots are excluded from their own input digest. PlanTiming's ORM ownership moved to plans without changing its table; the neutral timing reader shares validated instants with shopping. No actual consumption or output ledger is implemented by release.

During 0013 upgrade, pre-registry workflow allergen labels are retained as household canonical allergen names, linked by new UUIDs, and explicitly marked unreviewed. A synthetic populated 0012→0013 test confirms the old text remains readable and no prior free-text review is silently promoted. Workflow GET reports needs_review for changed/empty source digests.


Migration 0014 adds kitchen_storage states, capabilities_confirmed (false by default) and capabilities_rule_source. Existing known free capacity does not acquire an assumed thermal capability. Revisioned plan_timing JSON adds per-step windows, per-meal output-readiness keys, phased locations and explicit fixed/proportional space rules. Schedule snapshots include the derived chronological storage allocations. Pure capacity checks use exact rational amounts and half-open event sweeps; derived display decimals carry approximation flags and do not replace the exact validation.


Migration 0015 adds meal_events and meals.event_id with a named household composite FK and unique (household_id,plan_id,event_id). Existing rows backfill event_id=id so existing stock need keys remain valid; no historical clone relationships are inferred. Future clones retain the event, and new meals create one server-side. The shopping calculation version changes to logical-meal-events-2. Actual consumption will reference this permanent event rather than one immutable plan snapshot row.

Migration 0016 adds immutable cooking_batches/cooking_inputs and meal_consumption plus revisioned finished_food and meal_outcomes. Household composite foreign keys protect physical inputs, actor membership, production/component identity, logical events and finished-food references. Batch input snapshots retain original histories even after physical lots change. Zero actual yield is valid; remaining recipe servings are separate from accumulated Production.actual_portions. The shared actor-wide operations ledger now has a kind discriminator, nullable shopping target for cooking actions and a database kind/target check, preserving existing shopping retries and actor UUID uniqueness. A direct household FK also protects non-shopping operations.

Lots add nullable transferred_quantity, backfilled from existing purchase-transfer quantity and required precisely for transferred lots. It preserves the original credit transfer while actual input consumption reduces physical quantity; ordinary lot edits still cannot recreate purchase credit. Actual component lots retain their batch provenance/preparation and cannot extend an original recorded use-by. Shopping digest semantics change to actual-physical-food-3 and include batch/finished-food/outcome/consumption revisions. Deduct explicit closed/consumed event demand, then eligible finished food, before expanding components/raw ingredients. All actions commit atomically under the existing household lock; actor-row locking serializes retries across households. Capacity triggers see released affected holds before physical quantities shrink. Downgrade refuses existing actual history rather than deleting it; use a verified pre-upgrade backup for recovery.

Migration 0017 adds food_changes with household composite food/actor FKs, a positive unique per-food revision, checked action, reason and immutable before/after snapshots. The operation kind check additionally permits food_update. Lifecycle changes and partial/full disposal atomically advance physical food revisions and record audit snapshots; terminal consumed/discarded food cannot be restored. Full disposal records zero remaining servings while the before snapshot preserves disposed quantity. Updates preserve original preparation/known transitions/deadline and recheck original input snapshots before making food available. Food revision, rather than logging timestamp, orders events under tied injected clocks. Downgrade refuses existing lifecycle audit/operations.

Migration 0018 adds canonical output_food_id/output_lot_id to cooking_batches, household FKs/unique constraints and an output-kind check. Backfill uses immutable cooking operation results. output_placements reference the batch and household storage, retain actual location/state/space units/time, explicit review/exemption, fixed/proportional mode and reviewed physical quantity. placement_changes preserve initial and later before/after snapshots with actor membership, household FKs and unique positive per-placement revision. Shared operations add output_placement. Migration refuses destructive downgrade with placement history/operations.

Existing capacity values are preserved but unconfirmed when actual output could already have been subtracted from the old free-space figure. New/increased/moved untracked stock likewise invalidates the reviewed budget; a decrease is conservative. Canonical tracked output is included directly in the same capacity budget as planned output. Source inventory planning reads skip zero stock, retain invalid fixed holds for review and use canonical placement rather than caller-editable provenance. The digest changes to placed-physical-food-4 and includes placement/storage revisions. Stock Need carries its stable event identity through component expansion so actual component use can be assigned to reviewed production batches without parsing key strings.

Migration 0019 pins component input profiles/edible masses and reviewed per-metric nutrient retention. Migration 0020 adds the per-member `share_with_planner` consent to nutrition_targets (default false). Migration 0021 adds component_workflows: one reviewed workflow per immutable component version with a source digest of its definition/input revisions, prepared step, explicit exclusive-or-not-required deadline, explicit storage review flag and JSONB steps. It records no allergen or capacity facts.

Migration 0022 adds ingredient_perishability: one reviewed row per household ingredient with perishable, shelf_life_days (present exactly for perishable ingredients) and mandatory provenance. Absence means unknown.

## Recipe facts and weekly needs

Migration 0025 adds recipe_facts, one row per recipe with dish_types, treat, origin (agent or user), good_leftover, cuisine, active_min, parts, questions, servings_estimated, the corrected title and the digest of the last agent entry. No row means the type is only suggested from the title; suggestions are never stored. It adds week_needs, one row per household whose null portions mean "number of active members", and recipe_ingredients.mapping_origin, which is `agent` until a person changes the line. Existing rows are not rewritten.

Migration 0026 adds installation, a table with exactly one row (id 1) for settings that apply to everyone: default_language, de or en. It starts as `en`, or as `de` when the database already has users, so an update changes nothing for them. The default of users.ui_language becomes `en`; stored preferences are not rewritten.

Migration 0027 adds round_recipes.dish_type and position, the type a recipe was dealt for and its place in the deck. Existing rounds receive the type their recipe has now and keep their order. It adds week_needs.sides (0), households.demo with at most one marked row, and users.demo (`person` or `partner`, one each).

Migration 0028 adds recipe_facts.own_cuisine, the cuisine a person chose (`none` for no particular one), which wins over the agent's label in cuisine; and round_recipes.wished, true once somebody asked for the dish by name. Existing rows keep null and false.

Migration 0029 lets operations record `shopping_manual`, an item added by hand under a client operation ID. Downgrading removes these retry records and keeps the items.

Migration 0030 adds shopping_items.purchased_by, the user who ticked an item, filled from the latest recorded tick where there is one. It also gives housemates different avatar colors; the one who joined first keeps theirs. Downgrading drops the column and leaves the colors.
