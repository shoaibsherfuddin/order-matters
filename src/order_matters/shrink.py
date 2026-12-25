"""Delta debugging for a sequence: leave out parts as long as it still fails."""

from collections.abc import Callable, Sequence
from typing import TypeVar

T = TypeVar("T")


def shrink(before: Sequence[T], fails: Callable[[list[T]], bool]) -> tuple[list[T], int]:
    """The shortened sequence, in the same order, and the number of runs.

    `before` must fail. No single element of the result can be left out. That does not make it the
    shortest one: two elements that are only superfluous together stay, and so does the cause that
    was met first if there are several.
    """
    left = list(before)
    known: dict[tuple[T, ...], bool] = {}

    def still_fails(candidate: list[T]) -> bool:
        key = tuple(candidate)
        if key not in known:
            known[key] = fails(candidate)
        return known[key]

    size = len(left)
    while size and left:
        shorter = False
        start = 0
        while start < len(left):
            candidate = left[:start] + left[start + size :]
            if still_fails(candidate):
                left = candidate
                shorter = True
            else:
                start += size
        if size == 1 and not shorter:
            break
        size = max(1, size // 2)
    return left, len(known)
