"""Find recipes by words, type, cuisine and time. Titles come first, then categories, cuisine and ingredients.

Everything here is pure. Suggested types and cuisines exist only as rules, so filters run outside the database.
"""
from dataclasses import dataclass
from functools import lru_cache
import re
import unicodedata

from app.modules.recipes.cuisine import LABELS

_SPELLED = str.maketrans({'ä': 'ae', 'ö': 'oe', 'ü': 'ue'})


def _plain(text: str) -> str:
    return ''.join(char for char in unicodedata.normalize('NFKD', text.casefold()) if not unicodedata.combining(char))


@lru_cache(maxsize=16384)
def fold(text: str) -> str:
    """Lowercase without accents. Umlauts are found as "ä", "a" and "ae"."""
    plain, spelled = _plain(text), _plain(unicodedata.normalize('NFC', text).casefold().translate(_SPELLED))
    return plain if plain == spelled else plain+'\n'+spelled


def _contains(term: str, text: str) -> bool:
    # Short terms must start a word, or "ei" would find every "Reis" and "fein".
    return term in text if len(term) > 3 else re.search(r'(?<!\w)'+re.escape(term), text) is not None


@dataclass(frozen=True)
class Filters:
    text: str = ''
    dish_type: str | None = None
    cuisine: str | None = None
    max_min: int | None = None

    def __bool__(self):
        return bool(self.text.split() or self.dish_type or self.cuisine or self.max_min)


def find(pairs, known, filters: Filters) -> tuple[list, list]:
    """Return ``(title hits, other hits)`` as recipe IDs. Without words every fitting recipe is a title hit."""
    terms = [_plain(term) for term in filters.text.split()]
    titles, others = [], []
    for recipe, version in pairs:
        facts = known[recipe.id]
        if filters.dish_type and filters.dish_type not in facts.dish_types or filters.cuisine and filters.cuisine != facts.cuisine:
            continue
        if filters.max_min and (version.total_min is None or version.total_min > filters.max_min):
            continue
        title = fold(version.title)
        rest = [term for term in terms if not _contains(term, title)]
        if not rest:
            titles.append(recipe.id)
            continue
        words = [*(item for item in version.categories if isinstance(item, str)), LABELS.get(facts.cuisine, ''), version.ingredients_raw or '']
        body = fold('\n'.join(words))
        if all(_contains(term, body) for term in rest):
            others.append(recipe.id)
    return titles, others
