"""How many of 200 random orders fail, in the sample suite and in its repaired copy?"""

import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from order_matters.hunt import shuffled
from order_matters.runner import run

SAMPLES = Path(__file__).parents[1] / "samples"

for name in ("shop", "shop-fixed"):
    tests = sorted(run(SAMPLES / name).collected)
    orders = [shuffled(tests, seed) for seed in range(1, 201)]
    with ThreadPoolExecutor(max(1, (os.cpu_count() or 2) - 2)) as pool:
        failures = [r.failure for r in pool.map(lambda o, n=name: run(SAMPLES / n, o), orders)]
    print(f"{name}: {sum(f is not None for f in failures)} of {len(orders)} random orders fail")
