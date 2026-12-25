"""Tries random orders until one fails, makes sure that the order is to blame, and shrinks it."""

import random
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from order_matters.runner import Failure, Run, SuiteError, run
from order_matters.shrink import shrink

__all__ = ["Found", "SuiteError", "explain", "hunt", "replay", "shuffled"]

Kind = Literal["order", "alone", "unstable"]
AGAIN = 2  # So often a failure must repeat before the order is blamed.


@dataclass(frozen=True)
class Found:
    # "alone": the test also fails without any other, so it relies on one that normally runs first.
    # "unstable": the same order does not always fail, so the order is not the reason.
    kind: Kind
    seed: int
    failure: Failure
    original: tuple[str, ...]  # Up to the failing test.
    reduced: tuple[str, ...]
    runs: int  # To confirm and shrink the failure, without the search for it.
    original_suite: tuple[str, ...] = ()
    root: str = "."  # See Run.


def shuffled(tests: Sequence[str], seed: int) -> tuple[str, ...]:
    order = list(tests)
    random.Random(seed).shuffle(order)
    return tuple(order)


def hunt(suite: Path, seeds: Iterable[int]) -> Found | None:
    normal = run(suite)
    if normal.failure:
        raise SuiteError(f"{normal.failure.test} already fails in the normal order")
    tests = sorted(normal.collected)
    for seed in seeds:
        first = run(suite, shuffled(tests, seed))
        if first.failure:
            return explain(suite, seed, first, normal.collected)
    return None


def explain(suite: Path, seed: int, first: Run, collected: tuple[str, ...]) -> Found:
    failure, original = first.failure, first.ran
    assert failure is not None

    def fails(earlier: Sequence[str]) -> bool:
        return run(suite, [*earlier, failure.test]).failure == failure

    def found(kind: Kind, reduced: tuple[str, ...], runs: int) -> Found:
        return Found(kind, seed, failure, original, reduced, runs, collected, first.root)

    *earlier, _ = original
    for i in range(AGAIN):
        if not fails(earlier):
            return found("unstable", original, i + 1)
    left, runs = shrink(earlier, fails)
    return found("order" if left else "alone", (*left, failure.test), AGAIN + runs)


def replay(
    found: Found, suite: Path, original: bool = False
) -> Literal["same", "gone", "different"]:
    """What became of the saved failure. Only an order that passes means that it is gone."""
    failure = run(suite, found.original if original else found.reduced).failure
    if failure is None:
        return "gone"
    return "same" if failure.like(found.failure) else "different"
