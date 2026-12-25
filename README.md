# order-matters

**A test fails in one random order and passes in every other. Which of the tests before it is to blame?**

`order-matters` tries random orders of a pytest suite until one fails, and shrinks that order to the few tests that cause it:

```console
$ uv run order-matters hunt samples/shop
Seed 2: test_invoice.py::test_a_pot_of_tea_for_two fails after 14 earlier tests.
  AssertionError at test_invoice.py:5: assert 148500 == 900
...
It needs 2 earlier tests, marked with *.
From 15 tests to 3, in 18 runs:
    1. test_cache.py::test_the_cache_gives_the_same_price
    2. test_currency.py::test_tea_in_yen
    3. test_invoice.py::test_a_pot_of_tea_for_two

Replay it:
  order-matters replay failure.json
```

Three tests tell the story that fifteen were hiding. The first one leaves a cache switched on. The second asks for the price of tea in yen and tidies up after itself. The third wants the price in euros, and gets **yen from the cache**.

So the tests found a real bug in the shop, not just untidy tests. The cache does not know about currencies, and one line repairs it:

```diff
-    key = product
+    key = product, currency
```

In the normal order all 15 tests pass, because another test happens to switch the cache off in between.

## Run it

You need [uv](https://docs.astral.sh/uv/). The tea shop is invented.

```sh
git clone https://github.com/shoaibsherfuddin/order-matters && cd order-matters
uv run order-matters hunt samples/shop          # about 6 seconds, exits with 1
uv run order-matters replay failure.json        # the 3 tests again: still fails, 1
uv run order-matters replay failure.json --original                   # all 15: 1
uv run order-matters replay failure.json --suite samples/shop-fixed   # repaired: 0
uv run pytest
```

`hunt` also prints a plain `python -m pytest ...` line and the folder to run it in, so a colleague can see the failure without this tool.

| | Random orders that fail (seeds 1 to 200) |
| --- | --- |
| [`samples/shop`](samples/shop) | 32 of 200 |
| [`samples/shop-fixed`](samples/shop-fixed), the same suite with that one line repaired | 0 of 200 |

`uv run python scripts/how_often.py` counts them again.

## Use it for your suite

Install it in the environment that runs your tests, then:

```sh
order-matters hunt path/to/suite --seeds 100 --save failure.json
```

The file keeps the seed, both orders and the failure. `hunt` exits with 0 if no order failed, 1 if one did and 2 if it cannot judge.

`replay` exits with 1 as long as the failure is there and with 0 only if the whole order passes. If a test is missing or the order fails in a different way, that is no repair, and it exits with 2. For `git bisect run`, add `--bisect`: then it exits with 125 in that case, and git skips the commit.

## How it works

1. **The normal order must pass.** Otherwise the order is not the problem.
2. **A random order fails.** It is run twice more. If it does not fail each time, the tool reports chance and stops.
3. **Shrink.** Leave out half of the earlier tests, then quarters, down to single ones, and keep every shorter order that fails in the same way. Repeat until no single test can be left out.

Every run is a new process, so nothing is left over from the last one. The hash seed is fixed, so that the order of sets does not add chance.

**"In the same way"** means the same test, phase, type of error and line. Without the line, shrinking could slide to another failure of the same test and explain the wrong bug. The message may differ, because it often contains counts or times. `replay` compares the text of the line and not its number, so that an edit further up in the file does not look like a repair.

If the test also fails alone, there is nothing to shrink. The tool says that the test relies on one that normally runs before it, but not which one.

## What "shrunk" does not promise

- **It is not always the shortest order.** No *single* test can be left out, but another, shorter cause may exist. If `{0, 1}` or `{5, 6, 7}` can each cause a failure, the tool ends with three tests although two would do. [A test shows exactly this](tests/test_shrink.py). Being sure would mean trying up to 2ⁿ orders.
- **It leaves out tests and never swaps them.** The remaining ones stay in the order of the failure.
- **It names the tests, not the bug.** The rest is reading three tests instead of fifteen.
- It explains the first failure of a random order. Repair it and hunt again.
- No failure in 30 orders is not a proof. A cause that needs three tests in one exact order shows up in about one of six orders, or less if other tests tidy up in between.
- `pytest-xdist` and `pytest-randomly` may be installed and configured in the suite; they are told to leave the order alone. Other plugins that change the order while the tests run are not handled.
- Every attempt starts pytest, so a suite that takes a minute needs a minute for each attempt.

## Related work

The method is [delta debugging](https://www.st.cs.uni-saarland.de/papers/tse2002/) by Zeller and Hildebrandt, applied to a sequence of tests. [pytest-randomly](https://github.com/pytest-dev/pytest-randomly) shuffles tests, and [detect-test-pollution](https://github.com/asottile/detect-test-pollution) looks for one polluting test. The sample here needs two.

MIT license.
