"""Transporter on WhatsApp: registration (the FPO verifies before trips), assigned trips, accept or reject,
pickup and drop details, status updates with loading/delivery photos and an optional location, earnings.

Uses only /transporter/* endpoints: a transporter cannot change weights, prices or payments from here (or
anywhere), and buyer details appear only after the trip is accepted, as in the app.
"""
from __future__ import annotations

from .core import Ctx
from .flow import confirm, kg, number, op, rupees, short

NAME = "transporter"
VTYPES = ["Tata Ace", "Pickup", "Mini truck", "Truck (6 tyre)", "Truck (10 tyre)"]
STEP_KEYS = {"at_pickup": "t_step_at_pickup", "departed": "t_step_departed", "at_drop": "t_step_at_drop",
             "handed_over": "t_step_handed_over"}


async def _me(ctx: Ctx) -> dict | None:
    r = await ctx.api("GET", "/api/v1/transporter/profile")
    return r.data if r.ok else None


async def menu(ctx: Ctx) -> None:
    if await _me(ctx) is None:
        await start_register(ctx)
        return
    keys = ["assign", "accept", "pickup", "pickup_photos", "status", "delivery", "proof", "earnings", "support"]
    await ctx.choose(ctx.t("transporter_menu"), [(f"t:m:{k}", ctx.t(f"t_{k}"), None) for k in keys],
                     button=ctx.t("menu_button"))


async def on_free(ctx: Ctx) -> bool:
    return False


async def _trips(ctx: Ctx) -> list[dict]:
    r = await ctx.api("GET", "/api/v1/transporter/trips")
    return r.data if r.ok else []


async def on_reply(ctx: Ctx, rid: str) -> bool:
    if not rid.startswith("t:"):
        return False
    parts = rid.split(":")
    k, a = parts[1], parts[2:]
    if k == "reg":
        return await _reg_reply(ctx, a)
    if await _me(ctx) is None:
        await start_register(ctx)
        return True
    if k == "m":
        ctx.clear()
        w = a[0]
        if w == "earnings":
            await _earnings(ctx)
        elif w == "support":
            await ctx.say(ctx.t("help"))
        else:
            await _list(ctx, w)
        return True
    if k == "trip":
        await _trip(ctx, a[0])
        return True
    if k == "acc":
        await confirm(ctx, ctx.t("t_accept"), "t.accept", {"id": a[0]})
        return True
    if k == "rej":
        ctx.go("transporter.reject", "reason", trip=a[0])
        await ctx.say(ctx.t("t_reject_reason"))
        return True
    if k == "upd":
        ctx.go("transporter.update", "photos", upd={"id": a[0], "kind": a[1], "photos": [], "loc": None})
        await ctx.buttons(ctx.t("t_send_photos", step=ctx.t(STEP_KEYS[a[1]])) + "\n" + ctx.t("t_share_loc"),
                          [("t:send", ctx.t("done"))])
        return True
    if k == "send" and ctx.contact.flow == "transporter.update":
        u = ctx.d["upd"]
        summary = f"{ctx.t(STEP_KEYS[u['kind']])} · photos: {len(u['photos'])}" + (" · location shared" if u.get("loc") else "")
        await confirm(ctx, summary, "t.event", u)
        return True
    return False


async def on_input(ctx: Ctx) -> bool:
    flow, ib = ctx.contact.flow, ctx.inbound
    if flow == "transporter.reg":
        return await _reg_input(ctx)
    if flow == "transporter.reject" and ib.kind == "text" and len(ib.text.strip()) >= 3:
        await confirm(ctx, f"{ctx.t('reject')}: {ib.text[:200]}", "t.reject", {"id": ctx.d.get("trip"), "reason": ib.text[:200]})
        return True
    if flow == "transporter.update":
        u = ctx.d["upd"]
        if ib.kind == "image":
            from .flow import fetch_media
            got = await fetch_media(ctx)
            if not got:
                return True
            data, mime = got
            r = await ctx.api("POST", "/api/v1/transporter/photos", files={"file": (f"trip.{mime.split('/')[-1]}", data, mime)})
            if not r.ok:
                await ctx.fail(r)
                return True
            u["photos"] = [*u["photos"], r.data["key"]][:6]
            await ctx.buttons(ctx.t("photo_saved", n=len(u["photos"])), [("t:send", ctx.t("done"))])
            return True
        if ib.kind == "location":
            u["loc"] = {"lat": ib.lat, "lng": ib.lng}
            await ctx.buttons("📍 ✅", [("t:send", ctx.t("done"))])
            return True
    return False


async def _list(ctx: Ctx, what: str) -> None:
    trips = await _trips(ctx)
    want = {"accept": lambda t: t["nextStep"] == "accept",
            "pickup_photos": lambda t: t["nextStep"] in ("at_pickup", "departed"),
            "proof": lambda t: t["nextStep"] in ("at_drop", "handed_over"),
            "status": lambda t: t["nextStep"] not in (None, "accept"),
            "delivery": lambda t: t["accepted"]}.get(what, lambda t: True)
    rows = [t for t in trips if want(t)]
    if not rows:
        await ctx.say(ctx.t("t_no_trips"))
        return
    await ctx.choose(ctx.t(f"t_{what}") if what != "assign" else ctx.t("t_assign"), [
        (f"t:trip:{t['shipmentId']}", f"{t['caseNo']} {t['crop']}",
         short(f"{kg(t['kg'])} · {t.get('pickupVillage') or ''} → {t.get('dropCity') or ''} · {t['status'].replace('_', ' ')}", 72))
        for t in rows[:10]])


async def _trip(ctx: Ctx, sid: str) -> None:
    t = next((x for x in await _trips(ctx) if x["shipmentId"] == sid), None)
    if not t:
        await ctx.say(ctx.t("t_no_trips"))
        return
    nxt = t["nextStep"]
    text = ctx.t("t_trip", caseNo=t["caseNo"], crop=t["crop"], kg=f"{t['kg']:g}", status=t["status"].replace("_", " "),
                 village=t.get("pickupVillage") or "-",
                 drop=f"{t.get('buyerName') or ''} {t.get('dropCity') or ''}".strip() or "-", vno=t.get("vehicleNo") or "-",
                 pay=rupees(t["tripCostPaise"], True), next=ctx.t(STEP_KEYS[nxt]) if nxt in STEP_KEYS else (nxt or "✅"))
    if t.get("events"):
        text += "\n" + "\n".join(f"• {ctx.t(STEP_KEYS.get(e['kind'], 'done'))} {e['at'][:16].replace('T', ' ')} UTC"
                                 for e in t["events"])
    btns = []
    if nxt == "accept":
        btns = [(f"t:acc:{sid}", ctx.t("accept")), (f"t:rej:{sid}", ctx.t("reject"))]
    elif nxt in STEP_KEYS:
        btns = [(f"t:upd:{sid}:{nxt}", ctx.t(STEP_KEYS[nxt]))]
        if t["status"] == "assigned":
            btns.append((f"t:rej:{sid}", ctx.t("reject")))
    await (ctx.buttons(text, btns) if btns else ctx.say(text))


@op("t.accept")
async def _do_accept(ctx: Ctx, a: dict) -> None:
    r = await ctx.api("POST", f"/api/v1/transporter/trips/{a['id']}/accept", idempotency_key=f"wa-tacc-{a['id']}")
    if r.ok:
        await _trip(ctx, a["id"])
    else:
        await ctx.fail(r)


@op("t.reject")
async def _do_reject(ctx: Ctx, a: dict) -> None:
    r = await ctx.api("POST", f"/api/v1/transporter/trips/{a['id']}/reject", json={"reason": a["reason"]})
    ctx.clear()
    await (ctx.say(ctx.t("done_ok")) if r.ok else ctx.fail(r))


@op("t.event")
async def _do_event(ctx: Ctx, u: dict) -> None:
    note = f"Location shared by driver: {u['loc']['lat']:.5f},{u['loc']['lng']:.5f}" if u.get("loc") else None
    r = await ctx.api("POST", f"/api/v1/transporter/trips/{u['id']}/events",
                      json={"kind": u["kind"], "photos": u["photos"], "note": note})
    ctx.clear()
    if r.ok:
        await ctx.say(ctx.t("done_ok"))
        await _trip(ctx, u["id"])
    else:
        await ctx.fail(r)


async def _earnings(ctx: Ctx) -> None:
    r = await ctx.api("GET", "/api/v1/transporter/earnings")
    s = await ctx.api("GET", "/api/v1/transporter/score")
    if not r.ok:
        await ctx.fail(r)
        return
    sc = s.data if s.ok else {}
    score = f"{sc.get('score')} ({sc.get('band')})" if sc.get("score") is not None else (sc.get("band") or "-")
    await ctx.say(ctx.t("t_earn", owed=rupees(r.data["owedPaise"], True), paid=rupees(r.data["paidPaise"], True),
                        out=rupees(r.data["outstandingPaise"], True), score=score))


# ── registration ──────────────────────────────────────────────────────────
STEPS = ["name", "fpo", "vno", "vtype", "cap", "loc"]


async def start_register(ctx: Ctx) -> None:
    ctx.go("transporter.reg", "name", treg={})
    await ctx.say(ctx.t("t_reg_name"))


async def _next(ctx: Ctx) -> None:
    reg = ctx.d.setdefault("treg", {})
    for s in STEPS:
        if s not in reg:
            ctx.go("transporter.reg", s)
            if s == "fpo":
                r = await ctx.api("GET", "/api/v1/fpos")
                await ctx.choose(ctx.t("t_reg_fpo"), [(f"t:reg:fpo:{f['id']}", short(f["name"]), f.get("district"))
                                                      for f in (r.data or [])[:10]], section="FPO")
            elif s == "vtype":
                await ctx.choose(ctx.t("t_reg_vtype"), [(f"t:reg:vtype:{i}", v, None) for i, v in enumerate(VTYPES)])
            elif s == "loc":
                await ctx.ask_location(ctx.t("t_reg_loc"))
            else:
                await ctx.say(ctx.t({"name": "t_reg_name", "vno": "t_reg_vehicle", "cap": "t_reg_cap"}[s]))
            return
    ctx.go("transporter.reg", "review")
    await ctx.buttons(ctx.t("t_reg_review", name=reg["name"], fpo=reg.get("fpoName") or "-", vno=reg["vno"], vtype=reg["vtype"],
                            cap=reg["cap"]), [("t:reg:ok", ctx.t("confirm")), ("t:reg:edit", ctx.t("edit"))])


async def _reg_reply(ctx: Ctx, a: list[str]) -> bool:
    reg = ctx.d.setdefault("treg", {})
    if a[0] == "fpo":
        reg["fpo"] = a[1]
        from ..models import Fpo
        f = await Fpo.get(a[1])
        reg["fpoName"] = f.name if f else a[1]
    elif a[0] == "vtype":
        reg["vtype"] = VTYPES[int(a[1])] if a[1].isdigit() and int(a[1]) < len(VTYPES) else "Truck"
    elif a[0] == "edit":
        ctx.d["treg"] = {}
    elif a[0] == "ok":
        body = {"name": reg["name"], "fpoId": reg["fpo"], "baseLocation": reg["loc"],
                "vehicles": [{"vehicleNo": reg["vno"], "vehicleType": reg["vtype"], "capacityKg": reg["cap"]}]}
        r = await ctx.api("POST", "/api/v1/me/onboarding/transporter", json=body)
        if not r.ok:
            await ctx.fail(r)
            if "vehicle" in r.detail.lower():
                reg.pop("vno", None)
                await _next(ctx)
            return True
        ctx.user.role = "transporter"
        ctx.clear()
        ctx.contact.data.pop("pendingRole", None)
        await ctx.say(ctx.t("t_reg_done"))
        return True
    else:
        return False
    await _next(ctx)
    return True


async def _reg_input(ctx: Ctx) -> bool:
    ib, step, reg = ctx.inbound, ctx.contact.step, ctx.d.setdefault("treg", {})
    if step == "loc" and ib.kind == "location":
        reg["loc"] = {"lat": ib.lat, "lng": ib.lng}
    elif ib.kind == "text" and step == "name" and len(ib.text.strip()) >= 2:
        reg["name"] = ib.text.strip()[:120]
    elif ib.kind == "text" and step == "vno":
        reg["vno"] = "".join(ch for ch in ib.text.upper() if ch.isalnum())[:12]
    elif ib.kind == "text" and step == "cap":
        n = number(ib.text)
        if not n or n <= 0 or n > 40000:
            await ctx.say(ctx.t("type_number"))
            return True
        reg["cap"] = int(n)
    await _next(ctx)
    return True
