"""Money rules. Amounts are integers in the minor unit of their currency."""
from decimal import ROUND_HALF_UP, Decimal

EXPONENT = {"USD": 2, "EUR": 2, "JPY": 0}
RATES = {"USD": Decimal("1"), "EUR": Decimal("0.92"), "JPY": Decimal("151.2")}


def convert(usd_cents: int, currency: str) -> int:
    """Convert a USD price to the minor unit of `currency`, rounding half up."""
    amount = Decimal(usd_cents) / 100 * RATES[currency]
    scaled = amount * (10 ** EXPONENT[currency])
    return int(scaled.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def discount(subtotal: int, percent: int) -> int:
    """Discount on an order subtotal, rounding half up."""
    value = Decimal(subtotal) * percent / 100
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
