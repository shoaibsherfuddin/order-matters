"""Real suites in real processes."""

import filecmp
import json
import shlex
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from order_matters import cli
from order_matters.hunt import Found, SuiteError, explain, hunt, replay, shuffled
from order_matters.runner import run

SAMPLES = Path(__file__).parents[1] / "samples"
CACHE = "test_cache.py::test_the_cache_gives_the_same_price"
YEN = "test_currency.py::test_tea_in_yen"
TEA = "test_invoice.py::test_a_pot_of_tea_for_two"


@pytest.fixture
def suite(tmp_path):
    def make(text: str) -> Path:
        (tmp_path / "pytest.ini").write_text("[pytest]\n")
        (tmp_path / "test_it.py").write_text(text)
        return tmp_path

    return make


def test_the_failure_needs_both_earlier_tests_in_this_order():
    shop = SAMPLES / "shop"
    failing = run(shop, [CACHE, YEN, TEA]).failure
    assert failing is not None
    assert (failing.test, failing.error, failing.place) == (
        TEA,
        "AssertionError",
        "test_invoice.py:5",
    )
    for order in ([TEA], [CACHE, TEA], [YEN, TEA], [YEN, CACHE, TEA]):
        assert run(shop, order).failure is None


def test_the_hunt_reduces_the_order_to_the_cause():
    found = hunt(SAMPLES / "shop", seeds=range(1, 60))
    assert found is not None and found.kind == "order"
    assert len(found.original) > len(found.reduced)
    assert found.reduced[0] == CACHE
    assert set(found.reduced) == {CACHE, YEN, TEA}
    assert (
        found.original == shuffled(sorted(found.original_suite), found.seed)[: len(found.original)]
    )
    again = hunt(SAMPLES / "shop", seeds=[found.seed])
    assert again == found


def test_the_repaired_suite_has_no_order_problem():
    assert hunt(SAMPLES / "shop-fixed", seeds=range(1, 16)) is None


def test_the_two_samples_differ_in_one_line():
    shop, fixed = SAMPLES / "shop", SAMPLES / "shop-fixed"
    names = sorted(p.name for p in shop.iterdir() if p.is_file())
    assert names == sorted(p.name for p in fixed.iterdir() if p.is_file())
    _, different, _ = filecmp.cmpfiles(shop, fixed, names, shallow=False)
    assert different == ["pricing.py"]
    one, two = ((d / "pricing.py").read_text().splitlines() for d in (shop, fixed))
    assert [(a, b) for a, b in zip(one, two, strict=True) if a != b] == [
        ("    key = product", "    key = product, currency")
    ]


def test_shrinking_does_not_slide_to_another_failure_of_the_same_test(suite):
    folder = suite("""
state = set()
def test_a(): state.add("a")
def test_b(): state.add("b")
def test_c(): state.add("c")
def test_target():
    if {"a", "b", "c"} <= state:
        raise ValueError("all three")
    if "b" in state:
        raise ValueError("another problem")
def test_z(): state.clear()
""")
    names = [f"test_it.py::test_{x}" for x in ("a", "b", "c", "target")]
    done = run(folder, names)
    assert done.failure is not None
    assert "another" in run(folder, [names[1], names[3]]).failure.message
    assert explain(folder, 0, done.ran, done.failure, done.collected).reduced == tuple(names)


def test_a_failure_is_known_by_its_place_and_not_by_its_message(suite):
    folder = suite("""
import pytest
state = []
def check():
    if "a" in state: raise ValueError(f"{len(state)} earlier tests")
@pytest.fixture
def untidy():
    yield
    if "a" in state: raise RuntimeError("also in the teardown")
def test_a(): state.append("a")
def test_b(): state.append("b")
def test_target(untidy): check()
""")
    done = run(folder, [f"test_it.py::test_{x}" for x in ("b", "a", "target")])
    failure = done.failure
    assert failure is not None
    assert (failure.phase, failure.error, failure.place) == ("call", "ValueError", "test_it.py:5")
    assert failure.message == "2 earlier tests"
    assert explain(folder, 0, done.ran, failure, done.collected).reduced == done.ran[1:]


def test_replay_runs_what_was_asked_for_and_compares_the_failure():
    shop = SAMPLES / "shop"
    failure = run(shop, [CACHE, YEN, TEA]).failure
    assert failure is not None
    found = Found("order", 1, failure, original=(TEA,), reduced=(CACHE, YEN, TEA), runs=1)
    assert replay(found, shop)
    assert not replay(found, shop, original=True)
    assert not replay(replace(found, failure=replace(failure, place="elsewhere.py:1")), shop)


def test_a_test_that_relies_on_an_earlier_one_is_told_apart(suite):
    folder = suite("""
state = []
def test_first(): state.append(1)
def test_second(): assert state
""")
    found = hunt(folder, seeds=range(1, 20))
    assert found is not None and found.kind == "alone"
    assert found.reduced == ("test_it.py::test_second",)


def test_chance_is_not_blamed_on_the_order(suite, tmp_path):
    folder = suite("""
from pathlib import Path
def test_a(): pass
def test_every_second_time():
    count = Path(__file__).with_name("count")
    n = int(count.read_text()) if count.exists() else 0
    count.write_text(str(n + 1))
    assert n % 2 == 0
""")
    found = hunt(folder, seeds=range(1, 5))
    assert found is not None and found.kind == "unstable"


@pytest.mark.parametrize(
    "text", ["def test_x(): assert False", "import nothing_like_this", "x = 1", "def test_x(:"]
)
def test_a_suite_that_is_broken_anyway_is_refused(suite, text):
    with pytest.raises(SuiteError):
        hunt(suite(text), seeds=[1])


def test_fixtures_cannot_change_the_order(suite):
    """Without care, pytest groups tests that share a parametrized module fixture."""
    folder = suite("""
import pytest
@pytest.fixture(scope="module", params=[1, 2])
def n(request): return request.param
def test_a(n): pass
def test_b(n): pass
""")
    order = [f"test_it.py::test_{x}" for x in ("a[1]", "b[2]", "b[1]", "a[2]")]
    assert run(folder, order).ran == tuple(order)


def test_the_commands_and_their_exit_codes(tmp_path, capsys):
    saved = tmp_path / "failure.json"
    shop = str(SAMPLES / "shop")
    assert cli.main(["hunt", shop, "--save", str(saved)]) == 1
    out = capsys.readouterr().out
    assert "needs 2 earlier tests" in out
    assert json.loads(saved.read_text())["suite"] is None  # The path was absolute.

    assert cli.main(["replay", str(saved), "--suite", shop]) == 1
    assert "fails in the same way" in capsys.readouterr().out
    assert cli.main(["replay", str(saved), "--suite", shop, "--original"]) == 1
    assert cli.main(["replay", str(saved), "--suite", str(SAMPLES / "shop-fixed")]) == 0
    assert "does not fail like that" in capsys.readouterr().out

    command = next(line for line in out.splitlines() if "-m pytest" in line).strip()
    words = shlex.split(command)[1:]
    plain = subprocess.run([sys.executable, *words], cwd=shop, capture_output=True, text=True)
    assert plain.returncode == 1
    assert "1 failed, 2 passed" in plain.stdout


def test_what_cannot_be_judged_exits_with_2(tmp_path, capsys):
    saved = tmp_path / "failure.json"
    assert cli.main(["hunt", str(tmp_path / "none")]) == 2
    assert cli.main(["replay", str(saved)]) == 2
    for text in ("{", "[]", json.dumps({"suite": "x"})):
        saved.write_text(text)
        assert cli.main(["replay", str(saved)]) == 2
    assert capsys.readouterr().err.count("order-matters:") == 5


def test_a_saved_failure_whose_tests_are_gone_is_an_error(suite, tmp_path):
    found = hunt(SAMPLES / "shop", seeds=range(1, 60))
    assert found is not None
    with pytest.raises(SuiteError, match="not in the suite"):
        replay(found, suite("def test_x(): pass"))
