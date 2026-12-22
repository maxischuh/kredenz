"""The ``kredenz-recipes`` file: what an agent hands over about existing and new recipes.

Pure format rules, shared by the upload and by the command line check. See
the kredenz-recipes skill for the instructions an agent works from.
"""
from decimal import Decimal, ROUND_HALF_UP
import json
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from app.modules.inventory.schemas import Category
from app.modules.recipes.schemas import DishType

FORMAT, VERSION = 'kredenz-recipes', 1
# Files prepared before the rename to Kredenz stay importable.
FORMATS = (FORMAT, 'mise-recipes')
LIMIT = Decimal('10000000')


def text(value: str) -> str:
    value = ' '.join(value.split())
    if not value:
        raise ValueError('Provide nonblank text')
    return value


def rounded(value: Decimal) -> Decimal:
    if not value.is_finite() or not 0 <= value < LIMIT:
        raise ValueError('Use a nonnegative number')
    return value.quantize(Decimal('0.0001'), ROUND_HALF_UP).normalize() + 0


Short = Annotated[str, Field(max_length=300), AfterValidator(text)]
Number = Annotated[Decimal, AfterValidator(rounded)]
Minutes = Annotated[int, Field(ge=0, le=100000)]


class Part(BaseModel):
    model_config = ConfigDict(extra='forbid')


class Servings(Part):
    amount: Number
    basis: Literal['stated', 'estimated']

    @field_validator('amount')
    @classmethod
    def positive(cls, value):
        if value == 0:
            raise ValueError('Servings must be positive')
        return value


class IngredientEntry(Part):
    line: Annotated[str, Field(min_length=1, max_length=1000)]
    group: Short | None = None
    name: Short | None = None
    amount: Number | None = None
    unit: Literal['g', 'ml', 'count'] | None = None
    section: Category = 'miscellaneous'
    to_taste: bool = False
    certain: bool
    # Grams actually eaten from this line, when that differs from the amount (frying oil, drained cans).
    eaten_g: Number | None = None

    @field_validator('line')
    @classmethod
    def one_line(cls, value):
        if not value.strip() or '\n' in value or '\r' in value or value.startswith('#'):
            raise ValueError('Use one source line without a heading marker')
        return value

    @model_validator(mode='after')
    def usable_when_certain(self):
        if self.certain and self.name is None:
            raise ValueError('A certain ingredient needs a name')
        if self.certain and not self.to_taste and (not self.amount or self.unit is None):
            raise ValueError('A certain ingredient needs an amount and unit, or to_taste')
        return self


class ProductEstimate(Part):
    """Estimated nutrients per 100 g of one product, as named in the ingredient lines."""
    name: Short
    kcal: Number
    protein_g: Number
    fibre_g: Number
    carbs_g: Number
    fat_g: Number
    piece_g: Number | None = None
    ml_g: Number | None = None
    # Share of the bought amount that is eaten: bones, peel, can liquid. 1 when omitted.
    edible: Annotated[Number, Field(le=1)] | None = None


class NewRecipe(Part):
    """Only for recipes that Mela does not have, such as cookbook pages."""
    source: Short
    url: Annotated[str, Field(max_length=2000)] | None = None
    description: Annotated[str, Field(max_length=5000)] | None = None
    instructions: list[Annotated[str, Field(max_length=5000), AfterValidator(text)]] = Field(min_length=1, max_length=100)
    notes: Annotated[str, Field(max_length=5000)] | None = None
    nutrition: Annotated[str, Field(max_length=2000)] | None = None
    prep_min: Minutes | None = None
    cook_min: Minutes | None = None
    total_min: Minutes | None = None


class RecipeEntry(Part):
    id: Annotated[str, Field(min_length=1, max_length=500)]
    title: Short
    dish_types: list[DishType] = Field(min_length=1, max_length=3)
    treat: bool
    good_leftover: bool | None
    cuisine: Annotated[str, Field(max_length=80), AfterValidator(text)] | None = None
    servings: Servings | None
    active_min: Minutes | None = None
    ingredients: list[IngredientEntry] = Field(min_length=1, max_length=200)
    parts: list[Annotated[str, Field(max_length=80), AfterValidator(text)]] = Field(default_factory=list, max_length=12)
    questions: list[Annotated[str, Field(max_length=500), AfterValidator(text)]] = Field(default_factory=list, max_length=12)
    new: NewRecipe | None = None

    @field_validator('dish_types', 'parts')
    @classmethod
    def unique(cls, values):
        if len(set(values)) != len(values):
            raise ValueError('Duplicate values')
        return values


class FormatError(ValueError):
    pass


def read_entries(data: bytes) -> list:
    """Return raw recipe entries; each one is validated separately so one mistake never blocks the rest."""
    try:
        document = json.loads(data.decode('utf-8-sig'), parse_float=Decimal)
    except (ValueError, UnicodeError, RecursionError):
        raise FormatError('INVALID_JSON') from None
    if not isinstance(document, dict) or document.get('format') not in FORMATS or document.get('version') != VERSION \
            or not isinstance(document.get('recipes'), list) or not document['recipes']:
        raise FormatError('INVALID_RECIPE_FILE')
    return document['recipes']


def read_products(data: bytes) -> list:
    """Return the optional raw product estimates of a file that ``read_entries`` accepted."""
    products = json.loads(data.decode('utf-8-sig'), parse_float=Decimal).get('products', [])
    if not isinstance(products, list):
        raise FormatError('INVALID_RECIPE_FILE')
    return products


def problems(error: ValidationError) -> list[str]:
    return ['.'.join(str(part) for part in item['loc']) + ': ' + item['msg'].removeprefix('Value error, ') for item in error.errors()]
