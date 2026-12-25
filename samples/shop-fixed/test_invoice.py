import pricing


def test_a_pot_of_tea_for_two():
    assert pricing.invoice({"tea": 2}) == 900


def test_a_present():
    assert pricing.invoice({"cup": 1, "honey": 1}) == 2150
