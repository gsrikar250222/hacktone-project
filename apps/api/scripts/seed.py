"""Seed the demo data from apps/api/tests/fixtures/js_engine/data.js (exported to app/seed_data/demo.json).

Every record is flagged `isDemo: true`. Running it again replaces the previous demo records
and leaves real data untouched.

    uv run python -m scripts.seed            # uses MONGODB_URI / MONGODB_DB
    uv run python -m scripts.seed --wipe     # only delete demo records
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from datetime import timedelta
from pathlib import Path

from app import db as dbmod
from app.models import (
    ALL_DOCUMENTS,
    AiGrade,
    Buyer,
    BuyerOffer,
    CostSettings,
    Counter,
    Farmer,
    Fpo,
    GeoPoint,
    GradePrices,
    MandiMeta,
    MandiPrice,
    OrgBuyerLink,
    RescueCase,
    User,
    utcnow,
)
from app.services import plans as plan_svc
from app.services.prices import baseline_for

DEMO = json.loads((Path(__file__).resolve().parents[1] / "app" / "seed_data" / "demo.json").read_text())

DISTRICTS = {
    "Madanapalle": ("Annamayya", "Andhra Pradesh"), "Punganur": ("Chittoor", "Andhra Pradesh"),
    "Kalikiri": ("Annamayya", "Andhra Pradesh"), "Gurramkonda": ("Annamayya", "Andhra Pradesh"),
    "Anantapur": ("Anantapur", "Andhra Pradesh"), "Chittoor": ("Chittoor", "Andhra Pradesh"),
    "Kurnool": ("Kurnool", "Andhra Pradesh"), "Tirupati": ("Tirupati", "Andhra Pradesh"),
    "Palamaner": ("Chittoor", "Andhra Pradesh"), "Kolar": ("Kolar", "Karnataka"),
    "Bengaluru": ("Bengaluru Urban", "Karnataka"), "Bengaluru (wholesale)": ("Bengaluru Urban", "Karnataka"),
}
REASONS = {"Buyer cancelled": "buyer_cancelled", "Price crash": "price_crash", "Truck breakdown": "truck_breakdown",
           "Unsold at mandi": "unsold"}
STATUS = {"Live": "plan_ready", "Rescued": "rescued", "In transit": "in_transit",
          "No feasible plan": "no_feasible_plan"}


async def wipe_demo() -> None:
    for model in ALL_DOCUMENTS:
        if "isDemo" in model.model_fields:
            await model.find({"isDemo": True}).delete()


async def seed() -> dict:
    await wipe_demo()
    now = utcnow()
    places = DEMO["places"]

    # Demo FPO runs in self-serve mode (no triage gate) so the public demo flow works end to end.
    # Real FPOs default to staff-assisted mode (CostSettings.requireTriage = True).
    fpo = await Fpo(name="Madanapalle Tomato Growers FPO (demo)", district="Annamayya",
                    location=GeoPoint.of(**places["Madanapalle"]), memberCount=0, isDemo=True,
                    settings=CostSettings(requireTriage=False)).insert()

    # Mandi prices: 7 days per market; demo values are ₹/kg → stored as Rs/Quintal like AGMARKNET.
    today = now.replace(hour=6, minute=0, second=0, microsecond=0)
    records = []
    for m in DEMO["mandiPrices"]:
        district, state = DISTRICTS.get(m["market"], ("Unknown", "Unknown"))
        for i, rs_per_kg in enumerate(m["trend"]):
            records.append(MandiPrice(
                date=today - timedelta(days=len(m["trend"]) - 1 - i),
                meta=MandiMeta(market=m["market"], district=district, state=state, commodity=m["crop"]),
                minPrice=rs_per_kg * 100, maxPrice=rs_per_kg * 100, modalPrice=rs_per_kg * 100,
                source="demo", isDemo=True))
    await MandiPrice.insert_many(records)

    # Buyers + one open daily offer each (demo buyers have no login user).
    buyer_ids = {}
    for b in DEMO["buyers"]:
        prices = {g: p for g, p in b["prices"].items()}
        buyer = await Buyer(businessName=b["name"], type=b["type"], city=b["city"],
                            location=GeoPoint.of(**b["location"]), acceptedCrops=["Tomato"],
                            acceptedGrades=sorted(prices), receiveHours=b["receiveHours"], rating=b["rating"],
                            verified=True, isDemo=True).insert()
        buyer_ids[b["id"]] = buyer.id
        await OrgBuyerLink(fpoId=fpo.id, buyerId=buyer.id, status="verified", decidedAt=now,
                           evidence="DEMO DATA: seeded buyer, not a real business", isDemo=True).insert()
        await BuyerOffer(buyerId=buyer.id, crop="Tomato", pricesPerKg=GradePrices(**prices),
                         capacityKg=b["capacityKg"], remainingKg=b["capacityKg"], validFrom=now - timedelta(hours=1),
                         validUntil=now + timedelta(days=30), isDemo=True).insert()

    # Farmers + cases. Phone numbers are placeholders in the +91 00000 range (not real).
    lot = DEMO["defaultLot"]
    settings = fpo.settings
    max_no = 0
    cases = []
    for i, c in enumerate(DEMO["cases"]):
        loc = places.get(c["village"], places["Madanapalle"])
        district, state = DISTRICTS.get(c["village"], ("Annamayya", "Andhra Pradesh"))
        user = await User(phone=f"+9100000{i:05d}", name=c["farmer"], role="farmer", language="te",
                          fpoId=fpo.id, isDemo=True).insert()
        farmer = await Farmer(userId=user.id, fpoId=fpo.id, village=c["village"], district=district, state=state,
                              location=GeoPoint.of(**loc), crops=[c["crop"]], membershipStatus="approved",
                              isDemo=True).insert()
        baseline, source = await baseline_for(c["crop"], settings)
        live = c["status"] == "Live"
        case = await RescueCase(
            caseNo=c["id"], farmerId=farmer.id, fpoId=fpo.id, crop=c["crop"], qtyKg=c["kg"],
            reason=REASONS.get(c["reason"], "other"), location=GeoPoint.of(**loc),
            aiGrade=AiGrade(**lot["gradeSplit"], model="demo", confidence=0.9) if live else None,
            ripeness="ripe", spoilageDeadline=now + timedelta(hours=c["hoursLeft"]) if c["hoursLeft"] else None,
            baselinePricePerKg=baseline if baseline is not None else c["baseline"] / c["kg"],
            baselineSource=source or {"source": "demo case baseline"},
            status="searching" if live else STATUS.get(c["status"], "draft"),
            createdAt=now - timedelta(minutes=c["createdMin"]), isDemo=True,
        ).insert()
        max_no = max(max_no, int(c["id"].split("-")[1]))
        if live:
            await plan_svc.build_plan(case, trigger="initial")
        cases.append(case)
    fpo.memberCount = len(cases)
    await fpo.save()
    # Optional: make a real phone number the demo FPO's admin so the dashboard can be used live.
    admin_phone = os.environ.get("SEED_FPO_ADMIN_PHONE")
    if admin_phone:
        await User.find(User.phone == admin_phone).delete()
        await User(phone=admin_phone, name="FPO Admin", role="fpo_admin", fpoId=fpo.id, isDemo=True).insert()
    # Keep new case numbers after the demo ones.
    await Counter.get_pymongo_collection().update_one(
        {"_id": "caseNo"}, {"$max": {"seq": max_no - 1000}}, upsert=True)
    return {"fpo": fpo.id, "buyers": buyer_ids, "cases": [c.caseNo for c in cases]}


async def main() -> None:
    await dbmod.connect()
    if "--wipe" in sys.argv:
        await wipe_demo()
        print("Demo records removed.")
        return
    out = await seed()
    print(f"Seeded demo FPO, {len(out['buyers'])} buyers, {len(out['cases'])} cases, mandi prices.")


if __name__ == "__main__":
    asyncio.run(main())
