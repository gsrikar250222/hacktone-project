"""Transport quotes for the planner. Phase 3 has none stored yet: every buyer gets a per-kg estimate from
the FPO's rate formula, labelled "estimate" on the plan. Phase 4 replaces this with stored quotes."""
from __future__ import annotations


async def quotes_for(case, candidates, distances, settings) -> list[dict]:
    return []
