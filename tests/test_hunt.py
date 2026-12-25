"""Real suites in real processes."""

import filecmp
import json
import shlex
import shutil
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
    assert explain(folder, 0, done, done.collected).reduced == tuple(names)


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
    assert explain(folder, 0, done, done.collected).reduced == done.ran[1:]


def test_replay_runs_what_was_asked_for_and_compares_the_failure():
    shop = SAMPLES / "shop"
    failure = run(shop, [CACHE, YEN, TEA]).failure
    assert failure is not None
    found = Found("order", 1, failure, original=(TEA,), reduced=(CACHE, YEN, TEA), runs=1)
    assert replay(found, shop) == "same"
    assert replay(found, shop, original=True) == "gone"
    for change in ({"place": "elsewhere.py:5"}, {"code": "assert False"}, {"error": "KeyError"}):
        other = replace(found, failure=replace(failure, **change))
        assert replay(other, shop) == "different"


def copy_of_the_shop(tmp_path, name="copy"):
    ignore = shutil.ignore_patterns("__pycache__")
    return Path(shutil.copytree(SAMPLES / "shop", tmp_path / name, ignore=ignore))


@pytest.fixture
def saved(tmp_path):
    failure = run(SAMPLES / "shop", [CACHE, YEN, TEA]).failure
    assert failure is not None
    path = tmp_path / "failure.json"
    cli.save(Found("order", 1, failure, (CACHE, YEN, TEA), (CACHE, YEN, TEA), 1), Path("x"), path)
    return path


def test_a_line_added_above_the_failure_does_not_hide_it(tmp_path, saved, capsys):
    shop = copy_of_the_shop(tmp_path)
    test = shop / "test_invoice.py"
    test.write_text("# A comment.\n" + test.read_text())
    assert cli.main(["replay", str(saved), "--suite", str(shop)]) == 1
    assert "fails in the same way" in capsys.readouterr().out


def test_another_failure_is_not_taken_for_a_repair(tmp_path, saved, capsys):
    shop = copy_of_the_shop(tmp_path)
    test = shop / "test_currency.py"
    test.write_text("raise_it = 1 / 0\n" + test.read_text())
    assert cli.main(["replay", str(saved), "--suite", str(shop)]) == 2  # Cannot be collected.
    test.write_text((SAMPLES / "shop/test_currency.py").read_text().replace("==", "!="))
    capsys.readouterr()
    assert cli.main(["replay", str(saved), "--suite", str(shop)]) == 2
    assert "fails differently" in capsys.readouterr().err


def test_bisect_skips_a_commit_that_cannot_be_judged(tmp_path, saved):
    shop = copy_of_the_shop(tmp_path)
    arguments = ["replay", str(saved), "--bisect", "--suite"]
    assert cli.main([*arguments, str(shop)]) == 1
    assert cli.main([*arguments, str(SAMPLES / "shop-fixed")]) == 0
    (shop / "test_invoice.py").unlink()
    assert cli.main([*arguments, str(shop)]) == 125


def plain_command(out):
    """Runs the printed command where the output says."""
    lines = out.splitlines()
    i = next(i for i, line in enumerate(lines) if line.startswith("Or with pytest alone, in "))
    folder = lines[i].removeprefix("Or with pytest alone, in ").removesuffix(":")
    words = shlex.split(lines[i + 1])[1:]
    return subprocess.run([sys.executable, *words], cwd=folder, capture_output=True, text=True)


def test_the_plain_command_works_for_a_suite_inside_a_project(tmp_path, capsys):
    (tmp_path / "pyproject.toml").write_text("[tool.pytest.ini_options]\n")
    shop = copy_of_the_shop(tmp_path, "tests")
    (shop / "pytest.ini").unlink()
    saved = tmp_path / "failure.json"
    assert cli.main(["hunt", str(shop), "--save", str(saved)]) == 1
    plain = plain_command(capsys.readouterr().out)
    assert "1 failed, 2 passed" in plain.stdout
    assert str(tmp_path) not in saved.read_text()


@pytest.mark.parametrize(
    ("plugin", "options"), [("xdist", "-n 2"), ("pytest_randomly", "--randomly-seed=3")]
)
def test_options_of_other_plugins_in_the_suite_do_no_harm(tmp_path, capsys, plugin, options):
    pytest.importorskip(plugin)
    shop = copy_of_the_shop(tmp_path)
    (shop / "pytest.ini").write_text(f"[pytest]\naddopts = {options}\n")
    assert cli.main(["hunt", str(shop), "--save", str(tmp_path / "failure.json")]) == 1
    out = capsys.readouterr().out
    assert "needs 2 earlier tests" in out
    assert "1 failed, 2 passed" in plain_command(out).stdout


def test_the_result_is_shown_even_if_it_cannot_be_saved(tmp_path, capsys):
    where = str(tmp_path / "missing" / "failure.json")
    assert cli.main(["hunt", str(SAMPLES / "shop"), "--save", where]) == 2
    printed = capsys.readouterr()
    assert "needs 2 earlier tests" in printed.out and "Replay it" not in printed.out
    assert "cannot write" in printed.err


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
    assert "does not fail any more" in capsys.readouterr().out

    plain = plain_command(out)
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
