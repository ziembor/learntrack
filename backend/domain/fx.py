"""Currency normalization into a base currency.

Rates follow the ECB convention: ``rates[ccy]`` = units of ``ccy`` per 1 EUR.
EUR itself must be present with rate 1.
"""

from __future__ import annotations

from collections.abc import Mapping
from decimal import ROUND_HALF_EVEN, Decimal

CENT = Decimal("0.01")


class UnknownCurrencyError(KeyError):
    pass


def normalize(amount: Decimal | float | str, ccy: str, base: str, rates: Mapping[str, Decimal | float | str]) -> Decimal:
    """Convert ``amount`` in ``ccy`` into ``base`` using EUR-pivot ``rates``."""
    amt = Decimal(str(amount))
    if ccy == base:
        return amt.quantize(CENT, ROUND_HALF_EVEN)
    try:
        from_rate = Decimal(str(rates[ccy]))
        to_rate = Decimal(str(rates[base]))
    except KeyError as exc:
        raise UnknownCurrencyError(str(exc)) from exc
    if from_rate <= 0 or to_rate <= 0:
        raise ValueError("exchange rates must be positive")
    return (amt / from_rate * to_rate).quantize(CENT, ROUND_HALF_EVEN)
