"""The second person of the demo household. It votes by itself, at random, once it is its turn."""
from random import Random

from sqlalchemy import select

from app.modules.accounts.models import Membership, User
from app.modules.rounds.models import Vote

CHOICES, WEIGHTS = ('favorite', 'yes', 'maybe', 'no'), (15, 45, 15, 25)


def opinion(round_id, recipe_id) -> str:
    """A new vote brings new opinions; within one vote they stay the same."""
    return Random(f'{round_id}:{recipe_id}').choices(CHOICES, WEIGHTS)[0]


def answer(db, household, record, now):
    """Vote like a real second person: only after everyone else is done, and only on the cards still due."""
    if not household.demo:
        return
    from app.modules.rounds.service import table
    current = table(db, record)
    partners = set(db.scalars(select(Membership.id).join(User, User.id == Membership.user_id).where(
        Membership.id.in_(current.voters), User.demo == 'partner')))
    if any(current.due(voter) for voter in current.voters-partners):
        return
    for voter in partners:
        while due := current.due(voter):
            recipe_id = due[0][1]
            choice = opinion(record.id, recipe_id)
            current.votes.setdefault(recipe_id, {})[voter] = choice
            db.add(Vote(household_id=household.id, round_id=record.id, membership_id=voter, recipe_id=recipe_id, choice=choice, updated_at=now))
            record.revision += 1
    record.updated_at = now
    db.flush()
