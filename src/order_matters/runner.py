"""Runs a suite in an exact order, each time in a new process."""

import json
import os
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass, field
from importlib.util import find_spec
from pathlib import Path

from order_matters.plugin import VARIABLE

LONGEST = 600  # Seconds for one run.


class SuiteError(Exception):
    pass


@dataclass(frozen=True)
class Failure:
    """Two failures are the same if everything but the message is equal."""

    test: str
    phase: str  # setup, call or teardown
    error: str
    place: str  # The last line of the suite's own code in the traceback.
    code: str  # The text of that line.
    message: str = field(compare=False, default="")

    def like(self, other: "Failure") -> bool:
        """The same failure, even if lines were added or removed above it."""

        def key(f: Failure) -> tuple[str, ...]:
            return f.test, f.phase, f.error, f.place.rpartition(":")[0], f.code

        return key(self) == key(other)


@dataclass(frozen=True)
class Run:
    collected: tuple[str, ...]
    ran: tuple[str, ...]
    failure: Failure | None  # The first one. Nothing runs after it.
    root: str  # The folder that the names of the tests start from, seen from the suite.


def in_order() -> list[str]:
    """Options that keep other plugins from changing the order.

    A plugin that is only blocked no longer knows its own options, and pytest then refuses a suite
    that has them in its configuration.
    """
    options = ["-n", "0"] if find_spec("xdist") else []
    if find_spec("pytest_randomly"):
        return [*options, "--randomly-seed=0", "--randomly-dont-reorganize"]
    return [*options, "-p", "no:randomly"]


def run(suite: Path, order: Sequence[str] | None = None) -> Run:
    if not suite.is_dir():
        raise SuiteError(f"{suite} is not a folder")
    with tempfile.TemporaryDirectory(prefix="order-matters-") as folder:
        plan, result = Path(folder, "plan.json"), Path(folder, "result.json")
        plan.write_text(json.dumps({"order": order, "result": str(result)}))
        # The same hash seed each time, so that the order of sets is not a second source of chance.
        environment = {
            **os.environ,
            VARIABLE: str(plan),
            "PYTHONHASHSEED": "0",
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        options = ["-x", "-q", "-p", "order_matters.plugin", "-p", "no:cacheprovider"]
        try:
            done = subprocess.run(
                [sys.executable, "-m", "pytest", *options, *in_order()],
                cwd=suite,
                env=environment,
                capture_output=True,
                text=True,
                timeout=LONGEST,
            )
        except subprocess.TimeoutExpired as error:
            raise SuiteError(f"a run took more than {LONGEST} s") from error
        data = json.loads(result.read_text()) if result.exists() else {}
        # With -x, pytest also exits with 1 if a file cannot be loaded. Then no test has failed.
        if done.returncode != (1 if data.get("failure") else 0) or not data:
            lines = [line for line in (done.stdout + done.stderr).splitlines() if line.strip()]
            raise SuiteError(f"pytest cannot run {suite.name}:\n" + "\n".join(lines[-8:]))
    failure = Failure(**data["failure"]) if data["failure"] else None
    return Run(tuple(data["collected"]), tuple(data["ran"]), failure, data["root"])
