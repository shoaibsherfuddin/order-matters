import pricing


def test_the_cache_gives_the_same_price():
    before = pricing.price("cake")
    pricing.switch_cache(True)
    assert pricing.price("cake") == before
    assert pricing.price("cake") == before


def test_the_cache_can_be_switched_off():
    pricing.switch_cache(True)
    pricing.switch_cache(False)
    assert not pricing.cache_is_on
