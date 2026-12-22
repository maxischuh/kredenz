"""Apply estimated product values to agent-mapped recipe lines. A person's mapping always wins."""
from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import json

from sqlalchemy import select

from app.modules.nutrition.calculations import METRICS
from app.modules.nutrition.models import Ingredient, NutrientProfile, RecipeIngredient

SOURCE = 'estimate'
LABEL = 'Estimate'


def _number(value) -> str | None:
    return None if value is None else format(Decimal(value).normalize(), 'f')


def grams(item, weights: dict) -> Decimal | None:
    """Eaten mass of one line for the whole recipe; None when it cannot be told."""
    if item.eaten_g is not None:
        return item.eaten_g
    if item.to_taste:
        return Decimal(0)
    if not item.amount or item.unit is None:
        return None
    factor = {'g': '1', 'ml': weights.get('ml_g') or '1', 'count': weights.get('piece_g')}[item.unit]
    if factor is None:
        return None
    share = weights.get('edible')
    return (item.amount*Decimal(factor)*Decimal(1 if share is None else share)).quantize(Decimal('0.0001'), ROUND_HALF_UP)


def weights_of(product) -> dict:
    return {key: _number(getattr(product, key)) for key in ('piece_g', 'ml_g', 'edible')}


class Estimates:
    """Household profiles for estimated products, created once per distinct set of values."""

    def __init__(self, db, household_id, products: dict, now):
        self.db, self.household_id, self.now = db, household_id, now
        self.products = products
        self.ingredients = {}
        self.profiles = {row.id: row for row in db.scalars(select(NutrientProfile).where(NutrientProfile.household_id == household_id))}

    def _ingredient(self, ingredient_id):
        if ingredient_id not in self.ingredients:
            self.ingredients[ingredient_id] = self.db.get(Ingredient, ingredient_id)
        return self.ingredients[ingredient_id]

    def profile(self, ingredient_id, key):
        """Return the profile and weights for one mapped line, or (None, {}) without any estimate."""
        ingredient = self._ingredient(ingredient_id)
        current = self.profiles.get(ingredient.current_profile_id)
        product = self.products.get(key)
        weights = weights_of(product) if product else (current.provenance if current else {})
        # Label or database values a person chose for this ingredient beat any estimate.
        if current and current.source != SOURCE:
            return (current if current.confirmed else None), weights
        if product is None:
            return current, weights
        values = {metric: getattr(product, metric) for metric in METRICS}
        version = hashlib.sha256(json.dumps({**{metric: _number(value) for metric, value in values.items()}, **weights}, sort_keys=True).encode()).hexdigest()
        if current and current.source_version == version:
            return current, weights
        row = next((row for row in self.profiles.values() if row.ingredient_id == ingredient_id and row.source == SOURCE and row.source_version == version), None)
        if row is None:
            row = NutrientProfile(household_id=self.household_id, ingredient_id=ingredient_id, source=SOURCE, source_version=version, source_label=LABEL,
                                  basis_g=Decimal(100), confirmed=True, provenance=weights, updated_at=self.now, **values)
            self.db.add(row)
            self.db.flush()
            self.profiles[row.id] = row
        ingredient.current_profile_id, ingredient.revision, ingredient.updated_at = row.id, ingredient.revision+1, self.now
        return row, weights

    def apply(self, version, items, key_of) -> bool:
        """Fill edible mass and profile of the lines an agent mapped; report whether anything changed."""
        from app.modules.inventory.models import RecipeComponent
        rows = defaultdict(list)
        for row in self.db.scalars(select(RecipeIngredient).where(RecipeIngredient.household_id == self.household_id,
                                   RecipeIngredient.recipe_version_id == version.id).order_by(RecipeIngredient.position)):
            rows[row.raw_line.strip()].append(row)
        replaced = set(self.db.scalars(select(RecipeComponent.source_line_id).where(RecipeComponent.household_id == self.household_id,
                                                                                  RecipeComponent.recipe_version_id == version.id)))
        changed = False
        for item in items:
            matching = rows[item.line.strip()]
            if not matching:
                continue
            row = matching.pop(0)
            if row.id in replaced or row.mapping_origin != 'agent':
                continue
            profile, weights = self.profile(row.ingredient_id, key_of(item.name)) if row.ingredient_id and item.name else (None, {})
            eaten = grams(item, weights)
            # Nothing eaten needs no profile; anything else stays open until both facts exist.
            known = eaten is not None and (eaten == 0 or profile is not None)
            target = (profile.id if known and profile else None, eaten if known else None, known)
            if (row.profile_id, row.edible_g, row.confirmed) == target:
                continue
            row.profile_id, row.edible_g, row.confirmed = target
            row.revision, row.updated_at, changed = row.revision+1, self.now, True
        return changed
