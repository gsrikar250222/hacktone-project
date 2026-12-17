"""The Python DARE engine must give exactly the same result as apps/api/tests/fixtures/js_engine/engine.js."""
import copy
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from app.engine import TruckParams, build_rescue_plan, replan_after_cancel, solve

FIX = Path(__file__).parent / "fixtures"
DATA = json.loads((FIX / "js_engine_demo.json").read_text())


def ids(plan):
    p = copy.deepcopy(plan)
    p.pop("solver", None)
    for ln in p["lines"]:
        ln["buyer"] = ln["buyer"]["id"]
    for r in p["rejected"]:
        r["buyer"] = r["buyer"]["id"]
    return json.loads(json.dumps(p))


def test_demo_headline_numbers():
    plan = build_rescue_plan(DATA["lot"], DATA["buyers"], DATA["baseline"])
    assert plan["net"] == 7656
    assert plan["baseline"] == 3000
    assert plan["extra"] == 4656
    assert [ln["buyer"]["name"] for ln in plan["lines"]] == [
        "Namma HoReCa Supply", "Sri Balaji Tomato Pulp Unit", "FreshMart Retail"]


def test_after_namma_horeca_cancels():
    namma = next(b for b in DATA["buyers"] if b["name"] == "Namma HoReCa Supply")
    out = replan_after_cancel(DATA["lot"], DATA["buyers"], namma["id"], DATA["baseline"])
    assert out["plan"]["net"] == 7440
    assert {"buyer": out["buyers"][2], "reason": "Cancelled by buyer"} in out["plan"]["rejected"]


def test_full_output_matches_js_initial():
    assert ids(build_rescue_plan(DATA["lot"], DATA["buyers"], DATA["baseline"])) == DATA["initial"]


def test_full_output_matches_js_after_cancel():
    plan = replan_after_cancel(DATA["lot"], DATA["buyers"], "b3", DATA["baseline"])["plan"]
    assert ids(plan) == DATA["afterCancelB3"]


@pytest.mark.parametrize("i", range(len(DATA["scenarios"])))
def test_full_output_matches_js_scenarios(i):
    s = DATA["scenarios"][i]
    assert ids(build_rescue_plan(s["lot"], DATA["buyers"], s["baseline"])) == s["plan"]


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_fixture_is_fresh():
    """Fails if apps/api/tests/fixtures/js_engine/engine.js changed without regenerating the fixture."""
    out = subprocess.run(["node", str(FIX / "gen_js_fixture.mjs")], capture_output=True, text=True, check=True)
    assert json.loads(out.stdout) == DATA


def test_ortools_never_worse_than_greedy_and_respects_trucks():
    lot, buyers = DATA["lot"], DATA["buyers"]
    greedy = solve(lot, buyers, 3)
    milp = solve(lot, buyers, 3, solver="ortools")
    assert milp["net"] >= greedy["net"]
    trucks = TruckParams(vehicleCapacityKg=250, truckFixedCost=400)
    plan = solve(lot, buyers, 3, solver="ortools", trucks=trucks)
    for ln in plan["lines"]:
        assert ln["trucks"] * 250 >= ln["kg"]
        assert ln["truckCost"] == ln["trucks"] * 400
    assert plan["net"] == plan["gross"] - plan["costs"]


def test_no_feasible_plan_when_everything_too_far():
    lot = {**DATA["lot"], "hoursLeft": 1}
    plan = build_rescue_plan(lot, DATA["buyers"], 3)
    assert plan["feasible"] is False
    assert plan["lines"] == []
    assert plan["unallocated"] == lot["qtyKg"]
    assert len(plan["rejected"]) == len(DATA["buyers"])


def test_engine_under_2s_for_50_buyers():
    import random
    import time
    rnd = random.Random(1)
    buyers = [{"id": f"x{i}", "name": f"B{i}", "type": "retail",
               "location": {"lat": 13 + rnd.random(), "lng": 78 + rnd.random()},
               "prices": {g: rnd.uniform(4, 14) for g in "ABC"}, "capacityKg": rnd.randint(100, 900),
               "receiveHours": rnd.randint(1, 5), "status": "confirmed"} for i in range(50)]
    t = time.perf_counter()
    solve({**DATA["lot"], "qtyKg": 8000}, buyers, 3, solver="ortools",
          trucks=TruckParams(vehicleCapacityKg=1000, truckFixedCost=600))
    assert time.perf_counter() - t < 2.0
