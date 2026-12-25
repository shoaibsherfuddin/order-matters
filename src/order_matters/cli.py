"""The command line."""

import argparse
import json
import os
import shlex
import sys
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path

import order_matters
from order_matters.hunt import Found, SuiteError, hunt, replay
from order_matters.runner import Failure, in_order


def save(found: Found, suite: Path, path: Path) -> None:
    # An absolute path means nothing on another computer.
    data = {"suite": None if suite.is_absolute() else str(suite), **asdict(found)}
    path.write_text(json.dumps(data, indent=2) + "\n")


def load(path: Path) -> tuple[Found, Path | None]:
    try:
        data = json.loads(path.read_text())
        suite = data.pop("suite")
        data["failure"] = Failure(**data["failure"])
        for key in ("original", "reduced", "original_suite"):
            data[key] = tuple(data[key])
        return Found(**data), Path(suite) if suite else None
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        raise SuiteError(f"{path} is not a saved failure") from error


def show(found: Found, suite: Path, saved: Path | None) -> None:
    failure = found.failure
    print(f"Seed {found.seed}: {failure.test} fails after {len(found.original) - 1} earlier tests.")
    print(f"  {failure.error} at {failure.place}: {failure.message}\n")
    if found.kind == "unstable":
        print("The same order does not always fail. This is chance, not the order.")
        return
    print(f"The order with seed {found.seed}:")
    for i, test in enumerate(found.original, 1):
        print(f"  {i:>3}. {'*' if test in found.reduced else ' '} {test}")
    if found.kind == "alone":
        print(
            "\nIt also fails alone. It relies on something that another test normally does first."
        )
    else:
        count = len(found.reduced) - 1
        print(f"\nIt needs {count} earlier test{'s' * (count > 1)}, marked with *.")
    print(f"From {len(found.original)} tests to {len(found.reduced)}, in {found.runs} runs:")
    for i, test in enumerate(found.reduced, 1):
        print(f"  {i:>3}. {test}")
    if saved:
        print(f"\nReplay it:\n  order-matters replay {shlex.quote(str(saved))}")
    print(f"Or with pytest alone, in {os.path.normpath(suite / found.root)}:")
    print(f"  python -m pytest {shlex.join([*in_order(), *found.reduced])}")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="order-matters", description=order_matters.__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    find = commands.add_parser("hunt", help="try random orders and shrink the first failure")
    find.add_argument("suite", type=Path)
    find.add_argument("--first-seed", type=int, default=1)
    find.add_argument("--seeds", type=int, default=30, help="how many orders to try")
    find.add_argument("--save", type=Path, default=Path("failure.json"))
    again = commands.add_parser("replay", help="run a saved failure again")
    again.add_argument("file", type=Path)
    again.add_argument("--suite", type=Path, help="if it is not where it was")
    again.add_argument("--original", action="store_true", help="the long order, not the short one")
    again.add_argument(
        "--bisect", action="store_true", help="exit with 125 if it cannot be judged: git skips it"
    )
    args = parser.parse_args(argv)
    try:
        if args.command == "hunt":
            seeds = range(args.first_seed, args.first_seed + args.seeds)
            found = hunt(args.suite, seeds)
            if not found:
                print(f"No failure in {args.seeds} random orders. That is not a proof.")
                return 0
            try:
                save(found, args.suite, args.save)
            except OSError as error:  # The hunt may have taken long, so its result is not lost.
                show(found, args.suite, None)
                raise SuiteError(f"cannot write {args.save}: {error.strerror}") from error
            show(found, args.suite, args.save)
            return 2 if found.kind == "unstable" else 1
        found, suite = load(args.file)
        suite = args.suite or suite
        if suite is None:
            raise SuiteError("say with --suite where the tests are")
        order = found.original if args.original else found.reduced
        result = replay(found, suite, args.original)
        if result == "different":
            raise SuiteError(
                f"the order of {len(order)} tests still fails, but it fails differently"
            )
        what = "fails in the same way" if result == "same" else "does not fail any more"
        print(f"{found.failure.test} {what}, with {len(order)} tests.")
        return 1 if result == "same" else 0
    except SuiteError as error:
        print(f"order-matters: {error}", file=sys.stderr)
        return 125 if args.command == "replay" and args.bisect else 2
