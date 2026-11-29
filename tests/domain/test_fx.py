from decimal import Decimal as D

import pytest

from backend.domain.fx import UnknownCurrencyError, normalize

RATES = {"EUR": D("1"), "PLN": D("4.25"), "USD": D("1.10")}


@pytest.mark.parametrize(
    ("amount", "ccy", "base", "expected"),
    [
        ("100", "EUR", "PLN", "425.00"),
        ("425", "PLN", "EUR", "100.00"),
        ("110", "USD", "EUR", "100.00"),
        ("110", "USD", "PLN", "425.00"),
        ("99.999", "PLN", "PLN", "100.00"),
        ("0", "USD", "PLN", "0.00"),
    ],
)
def test_normalize(amount, ccy, base, expected):
    assert normalize(D(amount), ccy, base, RATES) == D(expected)


def test_unknown_currency():
    with pytest.raises(UnknownCurrencyError):
        normalize(D("1"), "GBP", "PLN", RATES)
