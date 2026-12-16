"""Buyer on WhatsApp: registration, finding lots near them (DARE's surplus search), offers and counter-offers,
loads (confirm, cancel, record delivery), payments made directly to the farmer, receipts.

Only buyer-scoped endpoints are used (/surplus, /offers, /loads, /payments), so a buyer never sees another
buyer's offer, a farmer's minimum price, or a farmer's identity before a load is confirmed.
"""
from __future__ import annotations

from ..services.extract import CROPS
from .core import Ctx
from .flow import confirm, grade_map, kg, op, qty_kg, rupees, short

NAME = "buyer"
TYPES = ["retail", "hotel", "processor", "storage", "mandi", "exporter"]


async def _buyer(ctx: Ctx) -> dict | None:
    r = await ctx.api("GET", "/api/v1/me")
    return r.data.get("buyer") if r.ok else None


async def menu(ctx: Ctx) -> None:
    if await _buyer(ctx) is None:
        await start_register(ctx)
        return
    rows = [(f"b:m:{k}", ctx.t(f"b_{k}"), None) for k in ("find", "lots", "offers", "orders", "pay", "track", "profile",
                                                          "support")]
    await ctx.choose(ctx.t("buyer_menu"), rows, button=ctx.t("menu_button"))


async def on_free(ctx: Ctx) -> bool:
    return False


async def on_reply(ctx: Ctx, rid: str) -> bool:
    if not rid.startswith("b:"):
        return False
    parts = rid.split(":")
    k, a = parts[1], parts[2:]
    if k == "reg":
        return await _reg_reply(ctx, a)
    if await _buyer(ctx) is None:
        await start_register(ctx)
        return True
    if k == "m":
        ctx.clear()
        w = a[0]
        if w == "find":
            await ctx.choose(ctx.t("b_which_crop"), [*[(f"b:crop:{c}", c, None) for c in CROPS],
                                                     ("b:crop:*", ctx.t("b_any_crop"), None)])
        elif w == "lots":
            await _lots(ctx, None)
        elif w == "offers":
            await _offers(ctx)
        elif w in ("orders", "track"):
            await _loads(ctx, tracking=w == "track")
        elif w == "pay":
            await _payments(ctx)
        elif w == "profile":
            await _profile(ctx)
        else:
            await ctx.say(ctx.t("help"))
        return True
    if k == "crop":
        await _lots(ctx, None if a[0] == "*" else a[0])
        return True
    if k == "lot":
        await _lot(ctx, a[0])
        return True
    if k == "offer":
        ctx.go("buyer.offer", "price", offer={"caseId": a[0]})
        await ctx.say(ctx.t("b_ask_price"))
        return True
    if k == "whole" and ctx.contact.flow == "buyer.offer":
        await _offer_review(ctx, None)
        return True
    if k == "my":
        await _my_offer(ctx, a[0])
        return True
    if k == "ctr":
        await confirm(ctx, ctx.t("accept") if a[1] == "1" else ctx.t("reject"), "b.counter",
                      {"offerId": a[0], "accept": a[1] == "1"})
        return True
    if k == "close":
        await confirm(ctx, ctx.t("close_offer"), "b.close", {"offerId": a[0]})
        return True
    if k == "load":
        await _load(ctx, a[0])
        return True
    if k == "lconf":
        await confirm(ctx, ctx.t("b_confirm_load"), "b.confirm", {"id": a[0]})
        return True
    if k == "lcan":
        ctx.go("buyer.cancel", "reason", load=a[0])
        await ctx.say(ctx.t("b_cancel_reason"))
        return True
    if k == "deliv":
        ctx.go("buyer.deliver", "kg", deliver={"id": a[0]})
        await ctx.say(ctx.t("b_ask_received"))
        return True
    if k == "gok" and ctx.contact.flow == "buyer.deliver":
        dv = {**ctx.d.get("deliver", {}), "gradeOk": a[0] == "1"}
        await confirm(ctx, f"Received {dv.get('summary')}, grading ok: {ctx.t('yes') if dv['gradeOk'] else ctx.t('no')}",
                      "b.deliver", dv)
        return True
    if k == "pay":
        ctx.go("buyer.pay", "method", pay={"id": a[0]})
        await ctx.say(ctx.t("b_pay_note"))
        await ctx.choose(ctx.t("b_pay_method"), [("b:pm:upi", "UPI", None), ("b:pm:bank_transfer", "Bank transfer", None),
                                                 ("b:pm:cash", "Cash", None), ("b:pm:other", "Other", None)])
        return True
    if k == "pm" and ctx.contact.flow == "buyer.pay":
        ctx.d["pay"]["method"] = a[0]
        ctx.go("buyer.pay", "ref")
        await ctx.say(ctx.t("b_pay_ref"))
        return True
    if k == "rcpt":
        from .farmer import _receipt
        await _receipt(ctx, a[0])
        return True
    return False


async def on_input(ctx: Ctx) -> bool:
    flow, step, ib = ctx.contact.flow, ctx.contact.step, ctx.inbound
    if flow == "buyer.reg":
        return await _reg_input(ctx)
    if ib.kind != "text" or not ib.text:
        return False
    text = ib.text.strip()
    if flow == "buyer.offer" and step == "price":
        prices = grade_map(text)
        if not prices or any(v <= 0 or v > 1000 for v in prices.values()):
            await ctx.say(ctx.t("b_ask_price"))
            return True
        ctx.d["offer"]["prices"] = prices
        ctx.go("buyer.offer", "qty")
        await ctx.buttons(ctx.t("b_ask_qty"), [("b:whole", ctx.t("b_whole_lot"))])
        return True
    if flow == "buyer.offer" and step == "qty":
        q = qty_kg(text)
        if not q:
            await ctx.say(ctx.t("type_number"))
            return True
        await _offer_review(ctx, q)
        return True
    if flow == "buyer.cancel" and len(text) >= 3:
        await confirm(ctx, f"{ctx.t('b_cancel_load')}: {text[:200]}", "b.cancel", {"id": ctx.d.get("load"), "reason": text[:200]})
        return True
    if flow == "buyer.deliver" and step == "kg":
        by_grade = {g: int(v) for g, v in grade_map(text).items()} if any(ch in text.upper() for ch in "ABC") else None
        total = None if by_grade else qty_kg(text)
        if not by_grade and not total:
            await ctx.say(ctx.t("b_ask_received"))
            return True
        dv = ctx.d.setdefault("deliver", {})
        dv.update(receivedByGrade=by_grade, receivedKg=total,
                  summary=", ".join(f"{g} {v} kg" for g, v in by_grade.items()) if by_grade else kg(total))
        ctx.go("buyer.deliver", "grade")
        await ctx.buttons(ctx.t("b_grade_ok"), [("b:gok:1", ctx.t("yes")), ("b:gok:0", ctx.t("no"))])
        return True
    if flow == "buyer.pay" and step == "ref" and len(text) >= 3:
        p = {**ctx.d.get("pay", {}), "reference": text[:80]}
        await confirm(ctx, f"{p.get('method', '').upper()} ref {p['reference']}", "b.paid", p)
        return True
    return False


# ── registration ──────────────────────────────────────────────────────────
STEPS = ["name", "business", "type", "city", "crops", "grades", "gstin", "loc"]


async def start_register(ctx: Ctx) -> None:
    ctx.go("buyer.reg", "name", breg={})
    await ctx.say(ctx.t("b_reg_name"))


async def _next(ctx: Ctx) -> None:
    reg = ctx.d.setdefault("breg", {})
    for s in STEPS:
        if s not in reg:
            ctx.go("buyer.reg", s)
            if s == "type":
                await ctx.choose(ctx.t("b_reg_type"), [(f"b:reg:type:{x}", x.title(), None) for x in TYPES])
            elif s == "grades":
                await ctx.buttons(ctx.t("b_reg_grades"), [("b:reg:grades:A", "A"), ("b:reg:grades:AB", "A + B"),
                                                          ("b:reg:grades:ABC", "A + B + C")])
            elif s == "gstin":
                await ctx.buttons(ctx.t("b_reg_gstin"), [("b:reg:skip:gstin", ctx.t("skip"))])
            elif s == "loc":
                await ctx.ask_location(ctx.t("b_reg_loc"))
            else:
                await ctx.say(ctx.t({"name": "b_reg_name", "business": "b_reg_business", "city": "b_reg_city",
                                     "crops": "b_reg_crops"}[s]))
            return
    ctx.go("buyer.reg", "review")
    await ctx.buttons(ctx.t("b_reg_review", name=reg["name"], business=reg["business"], type=reg["type"], city=reg["city"],
                            crops=", ".join(reg["crops"]), grades=", ".join(reg["grades"]), gstin=reg.get("gstin") or "-"),
                      [("b:reg:ok", ctx.t("confirm")), ("b:reg:edit", ctx.t("edit"))])


async def _reg_reply(ctx: Ctx, a: list[str]) -> bool:
    reg = ctx.d.setdefault("breg", {})
    if a[0] == "type":
        reg["type"] = a[1]
    elif a[0] == "grades":
        reg["grades"] = list(a[1])
    elif a[0] == "skip":
        reg[a[1]] = None
    elif a[0] == "edit":
        ctx.d["breg"] = {}
    elif a[0] == "ok":
        body = {"name": reg["name"], "businessName": reg["business"], "type": reg["type"], "city": reg["city"],
                "acceptedCrops": reg["crops"], "acceptedGrades": reg["grades"], "location": reg["loc"],
                "gstin": reg.get("gstin")}
        r = await ctx.api("POST", "/api/v1/me/onboarding/buyer", json=body)
        if not r.ok:
            await ctx.fail(r)
            if "gstin" in r.detail.lower():
                reg.pop("gstin", None)
                await _next(ctx)
            return True
        ctx.user.role = "buyer"
        ctx.clear()
        ctx.contact.data.pop("pendingRole", None)
        await ctx.say(ctx.t("b_reg_done"))
        await menu(ctx)
        return True
    else:
        return False
    await _next(ctx)
    return True


async def _reg_input(ctx: Ctx) -> bool:
    from .farmer import _crops
    ib, step, reg = ctx.inbound, ctx.contact.step, ctx.d.setdefault("breg", {})
    if step == "loc" and ib.kind == "location":
        reg["loc"] = {"lat": ib.lat, "lng": ib.lng}
    elif ib.kind == "text" and ib.text and step in ("name", "business", "city"):
        reg[step] = ib.text.strip()[:120]
    elif ib.kind == "text" and step == "crops":
        reg["crops"] = _crops(ib.text) or ["Tomato"]
    elif ib.kind == "text" and step == "gstin":
        g = ib.text.strip().upper().replace(" ", "")
        if len(g) != 15 or not g.isalnum():
            await ctx.buttons(ctx.t("b_reg_gstin"), [("b:reg:skip:gstin", ctx.t("skip"))])
            return True
        reg["gstin"] = g
    else:
        reg.pop(step, None)
    await _next(ctx)
    return True


# ── lots and offers ───────────────────────────────────────────────────────
async def _lots(ctx: Ctx, crop: str | None) -> None:
    r = await ctx.api("GET", "/api/v1/surplus", params={"crop": crop} if crop else {"sort": "urgency"})
    if not r.ok:
        await ctx.fail(r)
        return
    lots = r.data
    if not lots:
        await ctx.say(ctx.t("b_no_lots"))
        return
    rows = [(f"b:lot:{x['caseId']}", f"{x['crop']} {kg(x['qtyKg'])}",
             short(f"{x.get('village') or ''}, {x.get('district') or ''} · {x['distanceKm']:g} km"
                   + (f" · {x['hoursLeft']:g}h left" if x.get("hoursLeft") is not None else ""), 72)) for x in lots[:10]]
    await ctx.choose(ctx.t("b_lots"), rows)
    if len(lots) > 10:
        await ctx.say(ctx.t("more_in_app", n=10))


async def _lot(ctx: Ctx, case_id: str) -> None:
    r = await ctx.api("GET", "/api/v1/surplus", params={"radiusKm": 1000})
    lot = next((x for x in (r.data or []) if x["caseId"] == case_id), None) if r.ok else None
    if not lot:
        await ctx.say(ctx.t("b_no_lots"))
        return
    g = lot.get("grade")
    src = (lot.get("gradeModel") or "").lower()
    label = ("checked by FPO" if src == "fpo_grader" else "farmer's estimate, not verified" if src == "farmer_manual"
             else "AI estimate from photos, not verified")
    grade = f"A {g['A']:.0f}% · B {g['B']:.0f}% · C {g['C']:.0f}% ({label})" if g else "not graded yet"
    hours = f"{lot['hoursLeft']:g} h" if lot.get("hoursLeft") is not None else "-"
    await ctx.buttons(ctx.t("b_lot", caseNo=lot["caseNo"], crop=lot["crop"], qty=kg(lot["qtyKg"]),
                            place=f"{lot.get('village') or ''}, {lot.get('district') or ''}", km=lot["distanceKm"],
                            hours=hours, grade=grade, photos=len(lot.get("photos") or [])),
                      [(f"b:offer:{case_id}", ctx.t("b_make_offer")), ("b:m:lots", ctx.t("back"))])
    for url in (lot.get("photos") or [])[:3]:
        await ctx.image(url, f"{lot['caseNo']} {lot['crop']}")
    ctx.d["lotQty"] = {case_id: lot["qtyKg"], "crop": lot["crop"], "caseNo": lot["caseNo"]}


async def _offer_review(ctx: Ctx, q: int | None) -> None:
    o = ctx.d.get("offer") or {}
    meta = ctx.d.get("lotQty") or {}
    q = q or int(meta.get(o.get("caseId"), 0))
    if not q or not o.get("prices"):
        await ctx.say(ctx.t("type_number"))
        return
    o["qty"] = q
    prices = ", ".join(f"{g} ₹{v:g}" for g, v in o["prices"].items())
    await confirm(ctx, ctx.t("b_offer_review", caseNo=meta.get("caseNo", ""), crop=meta.get("crop", ""), prices=prices, qty=q),
                  "b.offer", o)


@op("b.offer")
async def _do_offer(ctx: Ctx, o: dict) -> None:
    r = await ctx.api("POST", f"/api/v1/surplus/{o['caseId']}/offer",
                      json={"pricesPerKg": o["prices"], "capacityKg": o["qty"], "validHours": 12},
                      idempotency_key=f"wa-offer-{ctx.inbound.wamid}")
    ctx.clear()
    await (ctx.say(ctx.t("b_offer_sent")) if r.ok else ctx.fail(r))


async def _offers(ctx: Ctx) -> None:
    r = await ctx.api("GET", "/api/v1/offers")
    rows = [o for o in (r.data or []) if o["status"] in ("open", "paused")] if r.ok else []
    if not rows:
        await ctx.say(ctx.t("empty"))
        return
    await ctx.choose(ctx.t("b_offers"), [
        (f"b:my:{o['id']}", f"{o['crop']} {kg(o['remainingKg'])}",
         short(", ".join(f"{g} ₹{v:g}" for g, v in o["pricesPerKg"].items() if v is not None)
               + (" · counter waiting" if (o.get("counter") or {}).get("status") == "open" else ""), 72)) for o in rows[:10]])


async def _my_offer(ctx: Ctx, oid: str) -> None:
    r = await ctx.api("GET", "/api/v1/offers")
    o = next((x for x in (r.data or []) if x["id"] == oid), None) if r.ok else None
    if not o:
        await ctx.say(ctx.t("empty"))
        return
    ctr = o.get("counter") or {}
    if ctr.get("status") == "open":
        prices = ", ".join(f"{g} ₹{v:g}/kg" for g, v in ctr["pricesPerKg"].items() if v is not None)
        await ctx.buttons(ctx.t("b_counter", prices=prices) + (f"\n{ctr.get('note')}" if ctr.get("note") else ""),
                          [(f"b:ctr:{oid}:1", ctx.t("accept")), (f"b:ctr:{oid}:0", ctx.t("reject"))])
        return
    text = (f"{o['crop']}: {kg(o['remainingKg'])} of {kg(o['capacityKg'])} left\nPrices: "
            + ", ".join(f"{g} ₹{v:g}/kg" for g, v in o["pricesPerKg"].items() if v is not None)
            + f"\nValid until: {o['validUntil'][:16].replace('T', ' ')} UTC")
    await ctx.buttons(text, [(f"b:close:{oid}", ctx.t("close_offer"))])


@op("b.counter")
async def _do_counter(ctx: Ctx, a: dict) -> None:
    r = await ctx.api("POST", f"/api/v1/offers/{a['offerId']}/counter/reply", json={"accept": a["accept"]})
    await (ctx.say(ctx.t("done_ok")) if r.ok else ctx.fail(r))


@op("b.close")
async def _do_close(ctx: Ctx, a: dict) -> None:
    r = await ctx.api("DELETE", f"/api/v1/offers/{a['offerId']}")
    await (ctx.say(ctx.t("done_ok")) if r.ok else ctx.fail(r))


# ── loads ─────────────────────────────────────────────────────────────────
async def _loads(ctx: Ctx, tracking: bool) -> None:
    r = await ctx.api("GET", "/api/v1/loads")
    rows = r.data if r.ok else []
    if tracking:
        rows = [x for x in rows if x["status"] in ("assigned", "picked_up")]
    if not rows:
        await ctx.say(ctx.t("empty"))
        return
    await ctx.choose(ctx.t("b_track" if tracking else "b_orders"), [
        (f"b:load:{x['id']}", f"{x.get('caseNo') or ''} {x.get('crop') or ''}",
         short(f"{kg(x['kg'])} · {x['status'].replace('_', ' ')}" + ("" if x["buyerConfirmed"] else " · confirm!"), 72))
        for x in rows[:10]])


async def _load(ctx: Ctx, sid: str) -> None:
    r = await ctx.api("GET", "/api/v1/loads")
    x = next((y for y in (r.data or []) if y["id"] == sid), None) if r.ok else None
    if not x:
        await ctx.say(ctx.t("empty"))
        return
    items = ", ".join(f"{i['grade']} {i['kg']:g} kg @ ₹{i['price']:g}" for i in x.get("items") or [])
    lines = [f"{x.get('caseNo')}: {x.get('crop')} {kg(x['kg'])}", f"Items: {items or '-'}",
             f"Status: {x['status'].replace('_', ' ')}", f"From: {x.get('village') or '-'}"]
    if x.get("vehicleNo"):
        lines.append(f"Truck: {x['vehicleNo']}")
    if x.get("confirmBy") and not x["buyerConfirmed"]:
        lines.append(f"Confirm before: {x['confirmBy'][:16].replace('T', ' ')} UTC")
    if x.get("pickupWeighed"):
        lines.append("Weighed at pickup: " + ", ".join(f"{g} {v} kg" for g, v in x["pickupWeighed"].items()))
    if x.get("tracking"):
        p = x["tracking"][-1]
        lng, lat = p["location"]["coordinates"]
        lines.append(f"Last position: https://maps.google.com/?q={lat},{lng} ({p['at'][:16].replace('T', ' ')} UTC)")
    btns = []
    if x["status"] == "assigned" and not x["buyerConfirmed"]:
        btns.append((f"b:lconf:{sid}", ctx.t("b_confirm_load")))
    if x["status"] == "assigned":
        btns.append((f"b:lcan:{sid}", ctx.t("b_cancel_load")))
    if x["status"] == "picked_up":
        btns.append((f"b:deliv:{sid}", ctx.t("b_record_delivery")))
    await (ctx.buttons("\n".join(lines), btns) if btns else ctx.say("\n".join(lines)))


@op("b.confirm")
async def _do_confirm(ctx: Ctx, a: dict) -> None:
    r = await ctx.api("POST", f"/api/v1/loads/{a['id']}/confirm", idempotency_key=f"wa-lconf-{a['id']}")
    await (ctx.say(ctx.t("done_ok")) if r.ok else ctx.fail(r))


@op("b.cancel")
async def _do_cancel(ctx: Ctx, a: dict) -> None:
    r = await ctx.api("POST", f"/api/v1/loads/{a['id']}/cancel", json={"reason": a["reason"]},
                      idempotency_key=f"wa-lcan-{a['id']}")
    ctx.clear()
    await (ctx.say(ctx.t("done_ok")) if r.ok else ctx.fail(r))


@op("b.deliver")
async def _do_deliver(ctx: Ctx, a: dict) -> None:
    body = {"gradeOk": a.get("gradeOk", True)}
    if a.get("receivedByGrade"):
        body["receivedByGrade"] = a["receivedByGrade"]
    else:
        body["receivedKg"] = a["receivedKg"]
    r = await ctx.api("POST", f"/api/v1/shipments/{a['id']}/deliver", json=body, idempotency_key=f"wa-deliv-{a['id']}")
    ctx.clear()
    await (ctx.say(ctx.t("done_ok")) if r.ok else ctx.fail(r))


# ── payments ──────────────────────────────────────────────────────────────
async def _payments(ctx: Ctx) -> None:
    r = await ctx.api("GET", "/api/v1/payments")
    rows = r.data if r.ok else []
    if not rows:
        await ctx.say(ctx.t("empty"))
        return
    due = [p for p in rows if p["status"] == "pending"]
    other = [p for p in rows if p["status"] != "pending"]
    await ctx.choose(ctx.t("b_pay"), [
        (f"b:pay:{p['id']}" if p["status"] == "pending" else f"b:rcpt:{p['id']}",
         f"{p.get('caseNo') or ''} ₹{rupees(p['amount'])}", p["status"]) for p in (due + other)[:10]])


@op("b.paid")
async def _do_paid(ctx: Ctx, a: dict) -> None:
    r = await ctx.api("POST", f"/api/v1/payments/{a['id']}/paid", json={"method": a["method"], "reference": a["reference"]})
    ctx.clear()
    await (ctx.say(ctx.t("done_ok")) if r.ok else ctx.fail(r))


async def _profile(ctx: Ctx) -> None:
    b = await _buyer(ctx) or {}
    rel = await ctx.api("GET", "/api/v1/buyer/reliability")
    score = (rel.data or {}).get("score") if rel.ok else None
    await ctx.buttons(f"{b.get('businessName')} ({b.get('type')})\n{b.get('city')}\nCrops: {', '.join(b.get('acceptedCrops') or [])}\n"
                      f"Grades: {', '.join(b.get('acceptedGrades') or [])}\nGSTIN: {b.get('gstin') or '-'}\n"
                      f"Reliability score: {score if score is not None else 'new'}",
                      [("sys:lang", ctx.t("language"))])


