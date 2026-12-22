"""Exact metric normalization; conversions across dimensions require confirmation."""
from dataclasses import dataclass
from decimal import Decimal, localcontext
from functools import wraps


def decimal_context(function):
    @wraps(function)
    def exact(*args, **kwargs):
        with localcontext() as context:
            context.prec = 40
            return function(*args, **kwargs)
    return exact


class InventoryConflict(ValueError):
    def __init__(self, code: str, **params):
        super().__init__(code)
        self.code, self.params = code, params


def nonnegative(value: Decimal, *, positive: bool = False) -> Decimal:
    if not isinstance(value, Decimal) or not value.is_finite() or value < 0 or (positive and value == 0):
        raise InventoryConflict('INVALID_QUANTITY')
    return value


@dataclass(frozen=True)
class Quantity:
    value: Decimal
    unit: str

    def __post_init__(self):
        nonnegative(self.value)
        if not self.unit or len(self.unit) > 20 or self.unit != self.unit.strip():
            raise InventoryConflict('INVALID_UNIT')

    def normalized(self) -> 'Quantity':
        target, factor = {'kg': ('g', Decimal(1000)), 'l': ('ml', Decimal(1000))}.get(self.unit, (self.unit, Decimal(1)))
        with localcontext() as context:
            context.prec = 40
            return Quantity(self.value * factor, target)


@dataclass(frozen=True)
class Conversion:
    """One ingredient/state's reviewed equivalence; never a global density."""
    source: Quantity
    target: Quantity
    confirmed: bool

    def __post_init__(self):
        nonnegative(self.source.value, positive=True)
        nonnegative(self.target.value, positive=True)
        if self.source.normalized().unit == self.target.normalized().unit:
            raise InventoryConflict('REDUNDANT_CONVERSION')


def convert(quantity: Quantity, unit: str, conversion: Conversion | None = None) -> Quantity | None:
    source = quantity.normalized()
    target = Quantity(Decimal(1), unit).normalized()
    with localcontext() as context:
        context.prec = 40
        if source.unit == target.unit:
            return Quantity(source.value / target.value, unit)
        if conversion is None or not conversion.confirmed:
            return None
        left, right = conversion.source.normalized(), conversion.target.normalized()
        if (source.unit, target.unit) == (left.unit, right.unit):
            return Quantity(source.value * right.value / left.value / target.value, unit)
        if (source.unit, target.unit) == (right.unit, left.unit):
            return Quantity(source.value * left.value / right.value / target.value, unit)
    return None


@decimal_context
def scaled_shares(amount: Decimal, weights: tuple[Decimal, ...], divisor: Decimal) -> tuple[Decimal, ...]:
    """Split a scaled total without accumulating independently rounded shares.

    Each boundary is calculated from cumulative weight, multiplying before
    division. Differences retain provenance while the last boundary equals the
    aggregate demand, including recurring decimal ratios.
    """
    nonnegative(amount)
    nonnegative(divisor, positive=True)
    cumulative, previous = Decimal(0), Decimal(0)
    shares = []
    for weight in weights:
        cumulative += nonnegative(weight)
        boundary = amount * cumulative / divisor
        shares.append(boundary - previous)
        previous = boundary
    return tuple(shares)
