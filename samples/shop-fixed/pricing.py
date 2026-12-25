"""Prices of an invented tea shop, in the currency that is set at the moment."""

RATES = {"EUR": 1, "JPY": 165, "SEK": 11}
CENTS = {"tea": 450, "cake": 380, "honey": 900, "cup": 1250}

currency = "EUR"
cache_is_on = False
_cache = {}


def set_currency(name):
    global currency
    if name not in RATES:
        raise ValueError(f"no rate for {name}")
    currency = name


def switch_cache(on):
    global cache_is_on
    cache_is_on = on
    _cache.clear()


def price(product):
    if not cache_is_on:
        return CENTS[product] * RATES[currency]
    key = product, currency
    if key not in _cache:
        _cache[key] = CENTS[product] * RATES[currency]
    return _cache[key]


def invoice(basket):
    return sum(price(product) * count for product, count in basket.items())
