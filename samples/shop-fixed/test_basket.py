import pytest

import pricing


def test_an_empty_basket_costs_nothing():
    assert pricing.invoice({}) == 0


def test_two_cakes_cost_twice_as_much():
    assert pricing.invoice({"cake": 2}) == 2 * pricing.invoice({"cake": 1})


def test_a_basket_is_the_sum_of_its_products():
    assert pricing.invoice({"cake": 1, "cup": 1}) == 380 + 1250


def test_an_unknown_product_is_an_error():
    with pytest.raises(KeyError):
        pricing.invoice({"coffee": 1})


@pytest.mark.parametrize("count", [1, 3, 10])
def test_honey_has_no_discount(count):
    assert pricing.invoice({"honey": count}) == 900 * count
