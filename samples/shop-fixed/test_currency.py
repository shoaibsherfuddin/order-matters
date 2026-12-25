import pytest

import pricing


@pytest.fixture
def yen():
    pricing.set_currency("JPY")
    yield
    pricing.set_currency("EUR")


def test_the_shop_starts_with_euros():
    assert pricing.currency == "EUR"


def test_tea_in_yen(yen):
    assert pricing.price("tea") == 450 * 165


def test_an_unknown_currency_is_refused():
    with pytest.raises(ValueError):
        pricing.set_currency("GOLD")


def test_every_currency_has_a_rate():
    assert all(rate > 0 for rate in pricing.RATES.values())
