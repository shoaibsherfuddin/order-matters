"""Tries random orders until one fails, makes sure that the order is to blame, and shrinks it."""

import random
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from order_matters.runner import Failure, SuiteError, run
from order_matters.shrink import shrink

__all__ = ["Found", "SuiteError", "explain", "hunt", "replay", "shuffled"]

AGAIN = 2  # So often a failure must repeat before the order is blamed.


@dataclass(frozen=True)
class Found:
    # "alone": the test also fails without any other, so it relies on one that normally runs first.
    # "unstable": the same order does not always fail, so the order is not the reason.
    kind: Literal["order", "alone", "unstable"]
    seed: int
    failure: Failure
    original: tuple[str, ...]  # Up to the failing test.
    reduced: tuple[str, ...]
    runs: int  # To confirm and shrink the failure, without the search for it.
    original_suite: tuple[str, ...] = ()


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
            return explain(suite, seed, first.ran, first.failure, normal.collected)
    return None


def explain(
    suite: Path, seed: int, original: tuple[str, ...], failure: Failure, collected: tuple[str, ...]
) -> Found:
    def fails(earlier: Sequence[str]) -> bool:
        return run(suite, [*earlier, failure.test]).failure == failure

    *earlier, _ = original
    for i in range(AGAIN):
        if not fails(earlier):
            return Found("unstable", seed, failure, original, original, i + 1, collected)
    left, runs = shrink(earlier, fails)
    kind: Literal["order", "alone"] = "order" if left else "alone"
    reduced = (*left, failure.test)
    return Found(kind, seed, failure, original, reduced, AGAIN + runs, collected)


def replay(found: Found, suite: Path, original: bool = False) -> bool:
    """Whether the saved failure still happens."""
    return run(suite, found.original if original else found.reduced).failure == found.failure
