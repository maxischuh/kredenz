"""Pure unanimous evaluation of one recipe for an explicit set of voters."""
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal, Mapping

Choice = Literal['yes', 'favorite', 'maybe', 'no']
# 'review' only remains in snapshots of weeks confirmed before maybe became a weak yes.
Status = Literal['manual', 'rejected', 'pending', 'review', 'matched']
SCORES = {'favorite': Decimal(100), 'yes': Decimal(80), 'maybe': Decimal(40)}


@dataclass(frozen=True)
class Evaluation:
    status: Status
    score: Decimal | None = None


def evaluate(voter_ids, votes: Mapping[object, Choice]) -> Evaluation:
    voters = set(voter_ids)
    if not voters:
        return Evaluation('manual')
    choices = [votes.get(voter) for voter in voters]
    if 'no' in choices:
        return Evaluation('rejected')
    if None in choices:
        return Evaluation('pending')
    if any(choice not in SCORES for choice in choices):
        raise ValueError('Unsupported vote choice')
    return Evaluation('matched', sum((SCORES[choice] for choice in choices), Decimal(0)) / len(voters))


def order_recipe_ids(round_id, voter_id, recipe_ids):
    """Stable personal presentation order without changing deck membership or scores."""
    from random import Random
    ordered=sorted(recipe_ids,key=str)
    Random(f'{round_id}:{voter_id}').shuffle(ordered)
    return ordered
