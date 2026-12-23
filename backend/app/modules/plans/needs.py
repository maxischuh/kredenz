"""The household's normal week: portions per meal and how many dishes of each type to cook."""
from dataclasses import dataclass
from decimal import Decimal, ROUND_DOWN

from sqlalchemy import select

from app.modules.accounts.models import Membership
from app.modules.plans.models import WeekNeeds
from app.modules.plans.schemas import NeedsView, SwipeRange
from app.modules.recipes.nutrition import decimal_string
from app.modules.rounds.dealing import estimate

# Adjustable starting point: a new main every day, breakfast at the weekend, one snack and one dessert.
DEFAULTS = {'mains': 7, 'sides': 0, 'breakfasts': 2, 'snacks': 1, 'desserts': 1}


@dataclass(frozen=True)
class Needs:
    members: tuple
    lunch: Decimal
    dinner: Decimal
    mains: int
    sides: int
    breakfasts: int
    snacks: int
    desserts: int
    revision: int

    def by_type(self):
        return {'main': self.mains, 'side': self.sides, 'breakfast': self.breakfasts, 'snack': self.snacks, 'dessert': self.desserts}


def read(db, household_id) -> Needs:
    row = db.scalar(select(WeekNeeds).where(WeekNeeds.household_id == household_id))
    members = tuple(db.scalars(select(Membership.id).where(Membership.household_id == household_id, Membership.left_at.is_(None)).order_by(Membership.joined_at, Membership.id)))
    everyone = Decimal(len(members))
    return Needs(members, everyone if row is None or row.lunch_portions is None else row.lunch_portions,
                 everyone if row is None or row.dinner_portions is None else row.dinner_portions,
                 *(getattr(row, name) if row else DEFAULTS[name] for name in DEFAULTS), row.revision if row else 0)


def view(needs: Needs) -> NeedsView:
    swipes = estimate(needs.by_type(), len(needs.members))
    return NeedsView(revision=needs.revision, members=len(needs.members), lunch_portions=decimal_string(needs.lunch), dinner_portions=decimal_string(needs.dinner),
                     mains=needs.mains, sides=needs.sides, breakfasts=needs.breakfasts, snacks=needs.snacks, desserts=needs.desserts,
                     swipes=SwipeRange(least=swipes.least, most=swipes.most))


def save(db, household_id, body, now) -> NeedsView:
    from app.modules.inventory.service import revision
    row = db.scalar(select(WeekNeeds).where(WeekNeeds.household_id == household_id))
    revision(row, body.expected_revision)
    # Portions equal to the household size keep following it when members change.
    everyone = Decimal(len(read(db, household_id).members))
    if row is None:
        row = WeekNeeds(household_id=household_id)
        db.add(row)
    else:
        row.revision += 1
    lunch, dinner = Decimal(body.lunch_portions), Decimal(body.dinner_portions)
    row.lunch_portions, row.dinner_portions = None if lunch == everyone else lunch, None if dinner == everyone else dinner
    for name in DEFAULTS:
        setattr(row, name, getattr(body, name))
    row.updated_at = now
    db.flush()
    return view(read(db, household_id))


def shares(total: Decimal, members) -> list[tuple]:
    """Split portions evenly without losing the rounding remainder."""
    if total <= 0 or not members:
        return []
    each = (total/len(members)).quantize(Decimal('0.0001'), ROUND_DOWN)
    amounts = [each]*(len(members)-1)
    amounts.append(total-sum(amounts, Decimal(0)))
    return [(member, amount) for member, amount in zip(members, amounts, strict=True) if amount > 0]
