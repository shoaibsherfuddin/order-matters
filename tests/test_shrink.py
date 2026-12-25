"""The algorithm alone, without running any tests."""

from itertools import combinations

from hypothesis import given
from hypothesis import strategies as st

from order_matters.shrink import shrink


def test_two_causes_are_found_in_their_order():
    needed = ["c", "k"]
    left, runs = shrink(list("abcdefghijklmnop"), lambda s: [x for x in s if x in needed] == needed)
    assert left == needed
    assert runs <= 30


def test_nothing_is_kept_if_nothing_is_needed():
    assert shrink([1, 2, 3], lambda s: True)[0] == []


@given(
    st.integers(1, 9),
    st.lists(st.frozensets(st.integers(0, 8), min_size=1, max_size=4), min_size=1, max_size=3),
)
def test_no_single_test_can_be_left_out_of_the_result(size, causes):
    before = list(range(size))

    def fails(order):
        return any(cause <= set(order) for cause in causes)

    if not fails(before):
        return
    left, _ = shrink(before, fails)
    assert fails(left)
    assert left == sorted(left)
    assert not any(fails(left[:i] + left[i + 1 :]) for i in range(len(left)))


def test_the_result_is_not_always_the_shortest():
    """A limit of the method, as the README describes it: 3 tests are left, and 2 are enough."""

    def fails(order):
        return {0, 1} <= set(order) or {5, 6, 7} <= set(order)

    left, _ = shrink(list(range(8)), fails)
    assert left == [5, 6, 7]
    shortest = next(c for n in range(9) for c in combinations(range(8), n) if fails(c))
    assert shortest == (0, 1)


@given(st.integers(1, 6), st.sets(st.frozensets(st.integers(0, 5)), max_size=40))
def test_it_also_holds_if_leaving_out_a_test_can_repair_the_order(size, failing):
    """Any set of orders may fail. No order is run twice."""
    before = list(range(size))
    seen = []

    def fails(order):
        seen.append(tuple(order))
        return len(order) == size or frozenset(order) in failing

    left, runs = shrink(before, fails)
    assert len(seen) == len(set(seen)) == runs
    assert fails(left)
    assert not any(fails(left[:i] + left[i + 1 :]) for i in range(len(left)))


def test_a_second_pass_is_made_when_the_first_one_opened_the_way():
    # 0 can only be left out after 1 is gone.
    assert shrink([0, 1, 2], lambda s: s in ([0, 1, 2], [0, 2], [2]))[0] == [2]


def test_no_order_is_run_twice():
    seen = []

    def fails(order):
        seen.append(tuple(order))
        return order in ([0, 1, 2, 3], [0, 1, 3], [1, 3])

    left, runs = shrink([0, 1, 2, 3], fails)
    assert left == [1, 3]
    assert len(seen) == len(set(seen)) == runs
