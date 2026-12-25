"""Runs inside pytest: puts the tests in the wanted order and writes down the first failure."""

import json
import linecache
import os
from collections.abc import Generator
from pathlib import Path
from typing import Any

import pytest

VARIABLE = "ORDER_MATTERS_PLAN"  # A JSON file with "order" (or null) and "result", a path.


class Recorder:
    def __init__(self, order: list[str] | None, result: Path) -> None:
        self.order = order
        self.result = result
        self.collected: list[str] = []
        self.ran: list[str] = []
        self.failure: dict[str, str] | None = None
        self.root = "."  # The names of the tests are relative to this folder.

    def pytest_sessionstart(self, session: pytest.Session) -> None:
        self.root = os.path.relpath(session.config.rootpath)

    # The outermost wrapper has the last word, also after pytest has grouped tests by fixture.
    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_collection_modifyitems(self, items: list[pytest.Item]) -> Generator[None]:
        yield
        self.collected = [item.nodeid for item in items]
        if self.order is not None:
            known = {item.nodeid: item for item in items}
            missing = [name for name in self.order if name not in known]
            if missing:
                raise pytest.UsageError(f"{missing[0]} is not in the suite")
            items[:] = [known[name] for name in self.order]

    def pytest_runtest_logstart(self, nodeid: str) -> None:
        self.ran.append(nodeid)

    @pytest.hookimpl(wrapper=True)
    def pytest_runtest_makereport(
        self, item: pytest.Item, call: pytest.CallInfo[None]
    ) -> Generator[None, pytest.TestReport, pytest.TestReport]:
        report = yield
        if report.failed and self.failure is None:
            error, place, code, message = "strict xfail", "", "", ""
            if call.excinfo is not None:
                error = call.excinfo.typename
                message = (str(call.excinfo.value).splitlines() or [""])[0]
                for entry in call.excinfo.traceback:
                    path = Path(entry.path)
                    if path.is_relative_to(item.config.rootpath):
                        place = f"{path.relative_to(item.config.rootpath)}:{entry.lineno + 1}"
                        code = linecache.getline(str(path), entry.lineno + 1).strip()
            self.failure = {
                "test": item.nodeid,
                "phase": report.when or "",
                "error": error,
                "place": place,
                "code": code,
                "message": message,
            }
        return report

    def pytest_sessionfinish(self) -> None:
        data: dict[str, Any] = {
            "collected": self.collected,
            "ran": self.ran,
            "failure": self.failure,
            "root": self.root,
        }
        self.result.write_text(json.dumps(data))


def pytest_configure(config: pytest.Config) -> None:
    if plan := os.environ.get(VARIABLE):
        data = json.loads(Path(plan).read_text())
        config.pluginmanager.register(Recorder(data["order"], Path(data["result"])))
