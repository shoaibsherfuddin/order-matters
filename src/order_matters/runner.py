"""Runs a suite in an exact order, each time in a new process."""

import json
import os
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass, field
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
    message: str = field(compare=False, default="")


@dataclass(frozen=True)
class Run:
    collected: tuple[str, ...]
    ran: tuple[str, ...]
    failure: Failure | None  # The first one. Nothing runs after it.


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
        options = "-x -q -p order_matters.plugin -p no:cacheprovider -p no:randomly -p no:xdist"
        try:
            done = subprocess.run(
                [sys.executable, "-m", "pytest", *options.split()],
                cwd=suite,
                env=environment,
                capture_output=True,
                text=True,
                timeout=LONGEST,
            )
        except subprocess.TimeoutExpired as error:
            raise SuiteError(f"a run took more than {LONGEST} s") from error
        if done.returncode not in (0, 1) or not result.exists():
            lines = [line for line in (done.stdout + done.stderr).splitlines() if line.strip()]
            raise SuiteError(f"pytest cannot run {suite.name}:\n" + "\n".join(lines[-8:]))
        data = json.loads(result.read_text())
    failure = Failure(**data["failure"]) if data["failure"] else None
    return Run(tuple(data["collected"]), tuple(data["ran"]), failure)
