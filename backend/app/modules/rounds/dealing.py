"""Which cards a person still has to look at, so that a vote ends as soon as the week is covered.

Everything here is pure. ``votes`` maps a recipe to the choices of its voters, ``cards`` are the
recipes of one dish type in dealing order.

The first person likes a few dishes more than needed. The next one starts with exactly those,
because only they can still become matches, favourites first, and stops once enough are agreed. Dishes with a "no"
are never shown again. If too few are agreed, new cards follow until the dealt ones run out.

A wish, a dish somebody asked for by name, is shown to the others before all other cards, even if
the week is already covered.
"""
from dataclasses import dataclass

from app.modules.rounds.matching import SCORES


@dataclass(frozen=True)
class Swipes:
    """Fewest and most cards still to come: all liked, or none."""
    least: int
    most: int


def picks(missing: int, voters: int) -> int:
    """Dishes one person should like: half as many again, because others will drop some."""
    return missing if voters <= 1 else (missing*3+1)//2


def deal_size(missing: int, voters: int) -> int:
    """Two cards per dish to like."""
    return picks(missing, voters)*2


def estimate(needed_by_type, voters: int, available=None) -> Swipes:
    """The cards of a vote that has not started. ``available`` limits it to a small library."""
    least = most = 0
    for dish_type, needed in needed_by_type.items():
        limit = deal_size(needed, voters) if available is None else min(deal_size(needed, voters), available.get(dish_type, 0))
        least, most = least+min(picks(needed, voters), limit), most+limit
    return Swipes(least, most)


def found(cards, votes, voters) -> list:
    """Dishes everyone has voted on without a no."""
    return [card for card in cards if voters and all(votes.get(card, {}).get(voter) not in (None, 'no') for voter in voters)]


def due(cards, votes, voters, voter, needed: int, wished=frozenset()) -> list:
    """The cards this person still has to look at, most useful first."""
    voters = set(voters)
    missing = needed-len(found(cards, votes, voters))
    if voter not in voters:
        return []
    waiting, fresh, offered = [], [], 0
    for card in cards:
        choices = {person: choice for person, choice in votes.get(card, {}).items() if person in voters}
        if 'no' in choices.values():
            continue
        if voter in choices:
            offered += len(choices) < len(voters)
        elif choices:
            waiting.append((card not in wished, -sum(SCORES[choice] for choice in choices.values()), card))
        else:
            fresh.append(card)
    waiting = [card for *_, card in sorted(waiting, key=lambda item: item[:2])]
    if missing <= 0:
        return [card for card in waiting if card in wished]
    # Own likes that still wait for others count, so nobody keeps swiping while they are open.
    return waiting+(fresh if offered < picks(missing, len(voters)) else [])


def remaining(cards, votes, voters, voter, needed: int, wished=frozenset()) -> Swipes:
    trial, least = {card: dict(choices) for card, choices in votes.items()}, 0
    most = len(due(cards, trial, voters, voter, needed, wished))
    while following := due(cards, trial, voters, voter, needed, wished):
        trial.setdefault(following[0], {})[voter] = 'yes'
        least += 1
    return Swipes(least, most)
