"""DARE what-if simulator.

Runs the real planner on copies of a lot's real planning inputs with one or more stated changes, and reports
how the farmer's net would move. Nothing is saved, no buyer is contacted and no capacity is reserved.

Rules (the same ones the planner follows):
  * Only real records are used: open offers from buyers this lot's FPO verified, stored mandi prices,
    the FPO's cost settings and real transport quotes. A scenario can *remove* a buyer, *lower* the farmer's
    price floor, *wait*, *re-sort* or *sell less*; it can never add a buyer, a price or a quantity.
  * Waiting does not forecast prices: the mandi baseline and every offer price stay as they are today, offers
    that expire during the wait drop out, and the spoilage clock runs down.
  * CP-SAT scenarios go through the independent validator; a scenario that fails validation shows no lines.
"""
from __future__ import annotations

import copy
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from ..engine.greedy import grade_quantities
from ..models import RescueCase
from . import plans as plan_svc

MAX_SCENARIOS = 6
SIM_TIME_LIMIT_S = 3.0
DISCLAIMER = ("Simulation only. Uses today's real offers and mandi price; nothing is booked and no buyer is told. "
              "Prices are not forecast.")


class GradeSplitIn(BaseModel):
    A: float = Field(ge=0, le=100)
    B: float = Field(ge=0, le=100)
    C: float = Field(ge=0, le=100)

    @model_validator(mode="after")
    def _sum(self):
        if abs(self.A + self.B + self.C - 100) > 0.5:
            raise ValueError("A + B + C must add up to 100")
        return self


class Scenario(BaseModel):
    label: str | None = Field(default=None, max_length=80)
    waitHours: float = Field(default=0, ge=0, le=72, description="Sell this many hours later")
    gradeSplit: GradeSplitIn | None = Field(default=None, description="Grade split after sorting")
    qtyKg: float | None = Field(default=None, gt=0, description="Sell only this much (cannot exceed what is left)")
    excludeBuyerIds: list[str] = Field(default_factory=list, max_length=20, description="Buyers that drop out")
    minPricePerKg: float | None = Field(default=None, ge=0, le=1000, description="Farmer's price floor")
    requireQuotedTransport: bool | None = None

    def changes(self) -> list[str]:
        out = []
        if self.waitHours:
            out.append(f"Sell {self.waitHours:g} h later (offers expiring before then drop out; prices unchanged)")
        if self.gradeSplit:
            out.append(f"Grade split A {self.gradeSplit.A:g}% / B {self.gradeSplit.B:g}% / C {self.gradeSplit.C:g}%")
        if self.qtyKg is not None:
            out.append(f"Sell only {self.qtyKg:g} kg")
        if self.excludeBuyerIds:
            out.append(f"{len(self.excludeBuyerIds)} buyer(s) drop out")
        if self.minPricePerKg is not None:
            out.append(f"Price floor ₹{self.minPricePerKg:g}/kg")
        if self.requireQuotedTransport is not None:
            out.append("Only quoted trucks" if self.requireQuotedTransport else "Estimated trucks allowed")
        return out or ["No change (today's plan)"]


class WhatIfIn(BaseModel):
    scenarios: list[Scenario] = Field(default_factory=list, max_length=MAX_SCENARIOS)
    includeDefaults: bool = Field(default=True, description="Add 'wait 12 h' and 'best buyer drops out'")


def _shift(h: float | None, by: float) -> float | None:
    return None if h is None else round(h - by, 3)


def apply(inp: dict, sc: Scenario) -> tuple[dict, list[str]]:
    """Return a modified deep copy of planning inputs, plus notes on anything the scenario could not do."""
    out = copy.deepcopy({k: v for k, v in inp.items() if k != "settings"})
    out["settings"] = inp["settings"]
    notes: list[str] = []
    lot = out["lot"]
    residual = int(lot["qtyKg"])

    split = sc.gradeSplit.model_dump() if sc.gradeSplit else lot["gradeSplit"]
    qty = residual
    if sc.qtyKg is not None:
        if sc.qtyKg > residual:
            notes.append(f"Only {residual} kg is left to sell; used {residual} kg")
        qty = min(int(sc.qtyKg), residual)
    if sc.gradeSplit or sc.qtyKg is not None:
        lot["gradeSplit"] = split
        lot["qtyKg"] = qty
        lot["supply"] = {g: int(v) for g, v in grade_quantities(qty, split).items()}

    if sc.waitHours:
        w = sc.waitHours
        lot["hoursLeft"] = max(round(lot["hoursLeft"] - w, 1), 0)
        for c in out["candidates"]:
            c["expiresH"] = _shift(c.get("expiresH"), w)
            c["windowStartH"] = _shift(c.get("windowStartH"), w)
            c["windowEndH"] = _shift(c.get("windowEndH"), w)
            if c.get("expiresH") is not None and c["expiresH"] <= 0 and not c.get("excluded"):
                c["excluded"] = f"Offer expires before {w:g} h from now"
        for q in out["extra"].get("quotes", []):
            q["expiresH"] = _shift(q.get("expiresH"), w)
        if lot["hoursLeft"] <= 0:
            notes.append("The lot would spoil before then")

    known = {c["buyerId"] for c in out["candidates"]}
    for bid in sc.excludeBuyerIds:
        if bid not in known:
            notes.append(f"Buyer {bid} has no open offer for this lot; ignored")
    for c in out["candidates"]:
        if c["buyerId"] in sc.excludeBuyerIds and not c.get("excluded"):
            c["excluded"] = "Drops out in this scenario"

    if sc.minPricePerKg is not None:
        for c in out["candidates"]:
            ok = {g: v for g, v in (c.get("prices") or {}).items() if v >= sc.minPricePerKg}
            if not ok and not c.get("excluded"):
                c["excluded"] = "pays below the price floor in this scenario"
            elif ok:
                c["prices"] = ok

    if sc.requireQuotedTransport is not None and out["solver"] == "cpsat":
        out["extra"]["allow_estimates"] = not sc.requireQuotedTransport
    if out["solver"] == "cpsat":
        out["extra"]["time_limit_s"] = SIM_TIME_LIMIT_S
    return out, notes


def summarise(res: dict, inp: dict) -> dict[str, Any]:
    validated = res.get("validation", {"ok": True}).get("ok", True) if res.get("solver") == "cpsat" else True
    show = validated or not res["lines"]
    net_paise = res.get("netPaise")
    if net_paise is None:
        net_paise = int(round(res["net"] * 100))
    return {
        "feasible": bool(res["feasible"]) and show,
        "netPaise": net_paise if show else None,
        "net": res["net"] if show else None,
        "baselinePaise": res.get("baselinePaise", int(round(res["baseline"] * 100))),
        "extraVsMandiPaise": (net_paise - res.get("baselinePaise", int(round(res["baseline"] * 100)))) if show else None,
        "mandiKg": res.get("mandiKg", 0), "unsoldKg": res["unallocated"],
        "soldKg": sum(ln["kg"] for ln in res["lines"]) if show else 0,
        "hoursLeft": inp["lot"]["hoursLeft"], "qtyKg": inp["lot"]["qtyKg"],
        "transportBasis": res.get("transportBasis"),
        "validated": validated,
        "lines": [{"buyerId": ln["buyer"]["buyerId"], "buyerName": ln["buyer"]["name"], "kg": ln["kg"],
                   "netPaise": ln.get("netPaise", int(round(ln["net"] * 100))),
                   "transportBasis": ln.get("transportBasis", "estimate")} for ln in res["lines"]] if show else [],
        "rejected": [{"buyerId": r["buyer"]["buyerId"], "buyerName": r["buyer"]["name"], "reason": r["reason"]}
                     for r in res["rejected"]],
    }


def explain(base: dict, sim: dict) -> list[str]:
    """Plain-language reasons the result moved: buyers gained or lost, more mandi, more unsold."""
    out = []
    b_buyers = {ln["buyerId"]: ln for ln in base["lines"]}
    s_buyers = {ln["buyerId"]: ln for ln in sim["lines"]}
    for bid in b_buyers.keys() - s_buyers.keys():
        why = next((r["reason"] for r in sim["rejected"] if r["buyerId"] == bid), "not used")
        out.append(f"{b_buyers[bid]['buyerName']} no longer takes produce ({why})")
    for bid in s_buyers.keys() - b_buyers.keys():
        out.append(f"{s_buyers[bid]['buyerName']} now takes {s_buyers[bid]['kg']:g} kg")
    if sim["mandiKg"] > base["mandiKg"]:
        out.append(f"{sim['mandiKg'] - base['mandiKg']:g} kg more goes to the local mandi")
    if sim["unsoldKg"] > base["unsoldKg"]:
        out.append(f"{sim['unsoldKg'] - base['unsoldKg']:g} kg more cannot be sold before spoilage")
    if not sim["validated"]:
        out.append("This scenario's plan failed independent validation, so it is not shown")
    return out


def default_scenarios(base: dict) -> list[Scenario]:
    out = [Scenario(label="Wait 12 hours", waitHours=12)]
    if base["lines"]:
        top = max(base["lines"], key=lambda ln: ln["netPaise"])
        out.append(Scenario(label=f"{top['buyerName']} drops out", excludeBuyerIds=[top["buyerId"]]))
    return out


async def what_if(case: RescueCase, body: WhatIfIn, solver: str | None = None) -> dict:
    inp = await plan_svc.planning_inputs(case, solver)
    base_inp, _ = apply(inp, Scenario())
    base = summarise(plan_svc.run_engine(base_inp), base_inp)
    scenarios = list(body.scenarios)
    if body.includeDefaults:
        scenarios += default_scenarios(base)
    scenarios = scenarios[:MAX_SCENARIOS]
    rows = []
    for i, sc in enumerate(scenarios):
        sim_inp, notes = apply(inp, sc)
        sim = summarise(plan_svc.run_engine(sim_inp), sim_inp)
        delta = (sim["netPaise"] - base["netPaise"]) if sim["netPaise"] is not None and base["netPaise"] is not None else None
        rows.append({"id": f"s{i + 1}", "label": sc.label or "; ".join(sc.changes()), "changes": sc.changes(),
                     "notes": notes, "result": sim, "deltaNetPaise": delta,
                     "verdict": _verdict(delta, sim), "why": explain(base, sim)})
    best = max((r for r in rows if r["deltaNetPaise"] is not None and r["deltaNetPaise"] > 0),
               key=lambda r: r["deltaNetPaise"], default=None)
    return {"kind": "simulation", "caseId": str(case.id), "caseNo": case.caseNo, "solver": inp["solver"],
            "disclaimer": DISCLAIMER, "baselinePricePerKg": inp["baseline"], "current": base, "scenarios": rows,
            "bestScenarioId": best["id"] if best else None,
            "offersConsidered": len(inp["candidates"])}


def _verdict(delta: int | None, sim: dict) -> Literal["better", "worse", "same", "not_shown"]:
    if delta is None:
        return "not_shown"
    return "better" if delta > 0 else "worse" if delta < 0 else "same"
