"""FPO staff on WhatsApp: the daily operations queue, scoped to the staff member's own FPO by the same /fpo/*
endpoints the dashboard uses (so another FPO's data is never reachable).

High-risk actions (rejecting a listing, verifying or suspending a buyer or transporter, recording pickup
weights, confirming a payment for a farmer, deciding a dispute) need an explicit confirmation AND a fresh SMS
security code (step-up), and every one is in the audit log through the API, plus a whatsapp.step_up entry.
"""
from __future__ import annotations

from .core import Ctx
from .flow import confirm, grade_map, kg, number, op, rupees, short, split3

NAME = "fpo"
MENU = ["farmers", "listings", "quality", "plans", "buyers", "transport", "weigh", "payments", "disputes", "reports"]
FIX_FIELDS = ["crop", "qtyKg", "harvestDate", "readyFrom", "minPricePerKg", "notes", "location", "photos", "grade", "variety"]


async def menu(ctx: Ctx) -> None:
    if ctx.user.role != "super_admin" and not ctx.user.fpoId:
        await ctx.say(ctx.t("fpo_scope"))
        return
    await ctx.choose(ctx.t("fpo_menu"), [(f"o:m:{k}", ctx.t(f"o_{k}"), None) for k in MENU], button=ctx.t("menu_button"))


async def on_free(ctx: Ctx) -> bool:
    return False


async def on_reply(ctx: Ctx, rid: str) -> bool:
    if not rid.startswith("o:"):
        return False
    parts = rid.split(":")
    k, a = parts[1], parts[2:]
    if k == "m":
        ctx.clear()
        await {"farmers": _farmers, "listings": _listings, "quality": _quality, "plans": _plans, "buyers": _buyers,
               "transport": _transport, "weigh": _weigh_list, "payments": _payments, "disputes": _disputes,
               "reports": _reports}[a[0]](ctx)
        return True
    if k == "far":
        await _farmer(ctx, a[0])
    elif k == "mem":
        await confirm(ctx, f"{ctx.t('approve') if a[1] == 'approve' else ctx.t('reject')}: {ctx.d.get('farmerName', '')}",
                      "o.member", {"id": a[0], "action": a[1]})
    elif k == "case":
        await _case(ctx, a[0], quality=len(a) > 1 and a[1] == "q")
    elif k == "appr":
        if len(a) > 1 and a[1] == "q":
            ctx.go("fpo.triage", "grade", tri={"id": a[0]})
            await ctx.buttons(ctx.t("o_grade"), [("o:skip:grade", ctx.t("skip"))])
        else:
            await confirm(ctx, f"{ctx.t('approve')} {ctx.d.get('caseNo', '')}", "o.triage", {"id": a[0], "decision": "approve"})
    elif k == "skip" and ctx.contact.flow == "fpo.triage":
        await _triage_step(ctx, None)
    elif k == "fix":
        ctx.go("fpo.fix", "field", tri={"id": a[0], "fields": []})
        await ctx.choose(ctx.t("o_fix_fields"), [(f"o:ff:{f}", f, None) for f in FIX_FIELDS])
    elif k == "ff" and ctx.contact.flow == "fpo.fix":
        ctx.d["tri"]["fields"] = [a[0]]
        ctx.go("fpo.fix", "reason")
        await ctx.say(ctx.t("o_reason"))
    elif k == "rejc":
        ctx.go("fpo.reject", "reason", tri={"id": a[0]})
        await ctx.say(ctx.t("o_reason"))
    elif k == "plan":
        await _plan(ctx, a[0])
    elif k == "replan":
        r = await ctx.api("POST", f"/api/v1/cases/{a[0]}/plan", idempotency_key=f"wa-replan-{ctx.inbound.wamid}")
        if r.ok:
            await _plan(ctx, a[0])
        else:
            await ctx.fail(r)
    elif k == "buy":
        await _buyer(ctx, a[0])
    elif k == "bver":
        ctx.go("fpo.bver", "evidence", bver={"id": a[0]})
        await ctx.say(ctx.t("o_evidence"))
    elif k == "bsus":
        await confirm(ctx, f"{ctx.t('suspend')} {ctx.d.get('buyerName', '')}", "o.buyer", {"id": a[0], "action": "suspend"},
                      risk="high")
    elif k == "tr":
        await _transporter(ctx, a[0])
    elif k == "tver":
        await confirm(ctx, f"{ctx.t('verify' if a[1] == 'verify' else 'suspend')} {ctx.d.get('trName', '')}",
                      "o.transporter", {"id": a[0], "action": a[1]}, risk="high")
    elif k == "shp":
        await _shipment(ctx, a[0])
    elif k == "book":
        ctx.go("fpo.book", "vehicle", book={"id": a[0]})
        await ctx.say(ctx.t("o_book_vehicle"))
    elif k == "weigh":
        ctx.go("fpo.weigh", "kg", weigh={"id": a[0], "photos": []})
        await ctx.say(ctx.t("o_weigh_kg"))
    elif k == "pay":
        ctx.go("fpo.pay", "evidence", fpay={"id": a[0]})
        await ctx.say(ctx.t("o_pay_evidence"))
    elif k == "disp":
        await _dispute(ctx, a[0])
    elif k == "dec":
        ctx.go("fpo.decide", "text", dec={"id": a[0]})
        await ctx.say(ctx.t("o_decision"))
    else:
        return False
    return True


async def on_input(ctx: Ctx) -> bool:
    flow, ib = ctx.contact.flow, ctx.inbound
    text = (ib.text or "").strip() if ib.kind == "text" else ""
    if flow == "fpo.triage" and text:
        await _triage_step(ctx, text)
        return True
    if flow == "fpo.fix" and ctx.contact.step == "reason" and len(text) >= 5:
        t = ctx.d["tri"]
        await confirm(ctx, f"{ctx.t('request_fix')}: {', '.join(t['fields'])}\n{text[:200]}", "o.triage",
                      {"id": t["id"], "decision": "request_correction", "reason": text[:300], "fields": t["fields"]})
        return True
    if flow == "fpo.reject" and len(text) >= 5:
        await confirm(ctx, f"{ctx.t('reject')}: {text[:200]}", "o.triage",
                      {"id": ctx.d["tri"]["id"], "decision": "reject", "reason": text[:300]}, risk="high")
        return True
    if flow == "fpo.bver" and len(text) >= 5:
        await confirm(ctx, f"{ctx.t('verify')} {ctx.d.get('buyerName', '')}\n{text[:200]}", "o.buyer",
                      {"id": ctx.d["bver"]["id"], "action": "verify", "evidence": text[:500]}, risk="high")
        return True
    if flow == "fpo.book" and text:
        parts = text.split()
        phone = next((p for p in parts if p.startswith("+")), None)
        vno = next((p.upper() for p in parts if not p.startswith("+")), None)
        if not (phone and vno):
            await ctx.say(ctx.t("o_book_vehicle"))
            return True
        await confirm(ctx, f"{ctx.t('o_book')}: {vno}, {phone}", "o.book",
                      {"id": ctx.d["book"]["id"], "vehicleNo": vno, "driverPhone": phone})
        return True
    if flow == "fpo.weigh":
        w = ctx.d["weigh"]
        if ib.kind == "image":
            from .flow import fetch_media
            got = await fetch_media(ctx)
            if got:
                data, mime = got
                r = await ctx.api("POST", f"/api/v1/shipments/{w['id']}/pickup-photos",
                                  files={"file": (f"scale.{mime.split('/')[-1]}", data, mime)})
                if r.ok:
                    w["photos"] = [*w["photos"], r.data["key"]][:6]
                    await ctx.say(ctx.t("photo_saved", n=len(w["photos"])))
                else:
                    await ctx.fail(r)
            return True
        weights = {g: int(v) for g, v in grade_map(text).items()} if text and any(c in text.upper() for c in "ABC") else {}
        if not weights:
            await ctx.say(ctx.t("o_weigh_kg"))
            return True
        await confirm(ctx, f"{ctx.t('o_weigh_btn')}: " + ", ".join(f"{g} {v} kg" for g, v in weights.items())
                      + f"\nPhotos: {len(w['photos'])}", "o.weigh", {**w, "weighedKg": weights}, risk="high")
        return True
    if flow == "fpo.pay" and len(text) >= 5:
        await confirm(ctx, f"{ctx.t('money_received')}\n{text[:200]}", "o.pay",
                      {"id": ctx.d["fpay"]["id"], "evidence": text[:500]}, risk="high")
        return True
    if flow == "fpo.decide" and text:
        kg_part, _, note = text.partition("|")
        accepted = {g: int(v) for g, v in grade_map(kg_part).items()} if any(c in kg_part.upper() for c in "ABC") else {}
        if not accepted or len(note.strip()) < 5:
            await ctx.say(ctx.t("o_decision"))
            return True
        await confirm(ctx, "Accept " + ", ".join(f"{g} {v} kg" for g, v in accepted.items()) + f"\n{note.strip()[:200]}",
                      "o.decide", {"id": ctx.d["dec"]["id"], "acceptedKg": accepted, "note": note.strip()[:500]}, risk="high")
        return True
    return False


# ── farmers ───────────────────────────────────────────────────────────────
async def _farmers(ctx: Ctx) -> None:
    r = await ctx.api("GET", "/api/v1/fpo/farmers")
    if not r.ok:
        await ctx.fail(r)
        return
    rows = [f for f in r.data if f.get("membershipStatus") == "pending"]
    if not rows:
        await ctx.say(ctx.t("empty"))
        return
    await ctx.choose(ctx.t("o_farmers"), [(f"o:far:{f['id']}", short(f.get("name") or f["village"]),
                                           f"{f['village']}, {f['district']}") for f in rows[:10]])


async def _farmer(ctx: Ctx, fid: str) -> None:
    r = await ctx.api("GET", "/api/v1/fpo/farmers")
    f = next((x for x in (r.data or []) if x["id"] == fid), None) if r.ok else None
    if not f:
        await ctx.say(ctx.t("empty"))
        return
    ctx.d["farmerName"] = f.get("name") or ""
    await ctx.buttons(f"{f.get('name')}\n{f.get('phone')}\n{f['village']}, {f.get('mandal') or ''} {f['district']}\n"
                      f"Crops: {', '.join(f.get('crops') or []) or '-'}\nExperience: {f.get('experienceYears') or '-'} years\n"
                      f"Membership: {f['membershipStatus']}",
                      [(f"o:mem:{fid}:approve", ctx.t("approve")), (f"o:mem:{fid}:reject", ctx.t("reject"))])


@op("o.member")
async def _do_member(ctx: Ctx, a: dict) -> None:
    r = await ctx.api("POST", f"/api/v1/fpo/farmers/{a['id']}/membership", json={"action": a["action"], "note": "via WhatsApp"})
    await (ctx.say(ctx.t("done_ok")) if r.ok else ctx.fail(r))


# ── listings / quality ────────────────────────────────────────────────────
async def _pending_cases(ctx: Ctx) -> list[dict] | None:
    r = await ctx.api("GET", "/api/v1/fpo/cases", params={"limit": 100})
    if not r.ok:
        await ctx.fail(r)
        return None
    return [c for c in r.data["items"] if (c.get("verification") or {}).get("status") == "pending"
            and c["status"] not in ("cancelled", "expired", "rescued") and not c.get("triagedAt")]


async def _listings(ctx: Ctx, quality: bool = False) -> None:
    rows = await _pending_cases(ctx)
    if rows is None:
        return
    if not rows:
        await ctx.say(ctx.t("empty"))
        return
    suffix = ":q" if quality else ""
    await ctx.choose(ctx.t("o_quality" if quality else "o_listings"), [
        (f"o:case:{c['id']}{suffix}", f"{c['caseNo']} {c['crop']}",
         short(f"{kg(c['qtyKg'])} · {c.get('farmerName') or ''}, {c.get('village') or ''}", 72)) for c in rows[:10]])


async def _quality(ctx: Ctx) -> None:
    await _listings(ctx, quality=True)


async def _case(ctx: Ctx, cid: str, quality: bool) -> None:
    r = await ctx.api("GET", f"/api/v1/cases/{cid}")
    if not r.ok:
        await ctx.fail(r)
        return
    c = r.data["case"]
    g = c.get("aiGrade")
    ctx.d["caseNo"] = c["caseNo"]
    grade = f"A {g['A']:.0f} B {g['B']:.0f} C {g['C']:.0f} ({g['model']}, not verified)" if g else "-"
    minp = f"₹{c['minPricePerKg']:g}/kg" if c.get("minPricePerKg") else "-"
    text = (f"{c['caseNo']}: {c['crop']} {kg(c['qtyKg'])}\nFarmer: {c.get('farmerName') or '-'}, {c.get('village') or '-'}\n"
            f"Reason: {c['reason'].replace('_', ' ')}\nReady: {c.get('readyFrom') or '-'} · Harvest: {c.get('harvestDate') or '-'}\n"
            f"Minimum price (private): {minp}\nPhotos: {len(c.get('photos') or [])}\nGrade suggestion: {grade}"
            + (f"\nFarmer said: \"{short(c['transcript'], 300)}\"" if c.get("transcript") else ""))
    await ctx.say(text)
    for u in (c.get("photos") or [])[:3]:
        await ctx.image(u, c["caseNo"])
    q = ":q" if quality else ""
    await ctx.buttons(ctx.t("choose"), [(f"o:appr:{cid}{q}", ctx.t("approve")), (f"o:fix:{cid}", ctx.t("request_fix")),
                                        (f"o:rejc:{cid}", ctx.t("reject"))])


async def _triage_step(ctx: Ctx, text: str | None) -> None:
    t = ctx.d["tri"]
    if ctx.contact.step == "grade":
        if text:
            sp = split3(text)
            if not sp:
                await ctx.buttons(ctx.t("o_grade"), [("o:skip:grade", ctx.t("skip"))])
                return
            t["grade"] = sp
        ctx.go("fpo.triage", "weighed")
        await ctx.buttons(ctx.t("o_weighed"), [("o:skip:grade", ctx.t("skip"))])
        return
    if text:
        n = number(text)
        if n and n > 0:
            t["weighedKg"] = int(n)
    summary = f"{ctx.t('approve')} {ctx.d.get('caseNo', '')}" + (
        f"\nGrade: A {t['grade']['A']:g} B {t['grade']['B']:g} C {t['grade']['C']:g}" if t.get("grade") else "") + (
        f"\nWeighed: {t['weighedKg']} kg" if t.get("weighedKg") else "")
    await confirm(ctx, summary, "o.triage", {**t, "decision": "approve"})


@op("o.triage")
async def _do_triage(ctx: Ctx, a: dict) -> None:
    body = {"decision": a["decision"]}
    for k in ("grade", "weighedKg", "reason", "fields"):
        if a.get(k):
            body[k] = a[k]
    r = await ctx.api("POST", f"/api/v1/fpo/cases/{a['id']}/triage", json=body)
    ctx.clear()
    await (ctx.say(ctx.t("done_ok")) if r.ok else ctx.fail(r))


# ── plans ─────────────────────────────────────────────────────────────────
async def _plans(ctx: Ctx) -> None:
    r = await ctx.api("GET", "/api/v1/fpo/cases", params={"status": "plan_ready", "limit": 10})
    if not r.ok:
        await ctx.fail(r)
        return
    items = r.data["items"]
    nf = await ctx.api("GET", "/api/v1/fpo/cases", params={"status": "no_feasible_plan", "limit": 5})
    items += nf.data["items"] if nf.ok else []
    if not items:
        await ctx.say(ctx.t("empty"))
        return
    await ctx.choose(ctx.t("o_plans"), [(f"o:plan:{c['id']}", f"{c['caseNo']} {c['crop']}",
                                         short(f"{kg(c['qtyKg'])} · {c['status'].replace('_', ' ')}", 72)) for c in items[:10]])


async def _plan(ctx: Ctx, cid: str) -> None:
    r = await ctx.api("GET", f"/api/v1/fpo/cases/{cid}/plans")
    if not r.ok:
        await ctx.fail(r)
        return
    if not r.data:
        await ctx.buttons(ctx.t("empty"), [(f"o:replan:{cid}", ctx.t("o_replan"))])
        return
    from .farmer import _plan_lines
    p = r.data[0]
    text = (f"Plan v{p['version']} ({p['trigger'].replace('_', ' ')}, {p['solver']}), {p['status']}\n{_plan_lines(p, ctx)}\n"
            f"Farmer net: ₹{rupees(p['net'])} vs mandi ₹{rupees(p['baseline'])} ({p['upliftPct']:+.0f}%)\n"
            f"Unallocated: {kg(p['unallocatedKg'])}" + ("" if p["feasible"] else "\n⚠️ No feasible plan"))
    if p.get("rejected"):
        text += "\nNot used: " + "; ".join(f"{x['buyerName']}: {x['reason']}" for x in p["rejected"][:5])
    await ctx.buttons(text, [(f"o:replan:{cid}", ctx.t("o_replan"))])


# ── buyers ────────────────────────────────────────────────────────────────
async def _buyers(ctx: Ctx) -> None:
    if ctx.user.role == "super_admin":
        await ctx.say("Super admins manage buyers per FPO in the dashboard.")
        return
    un = await ctx.api("GET", "/api/v1/fpo/buyers", params={"scope": "unlinked"})
    li = await ctx.api("GET", "/api/v1/fpo/buyers", params={"scope": "linked"})
    rows = [(b, "new") for b in (un.data or [])] if un.ok else []
    rows += [(b, b.get("linkStatus") or "") for b in (li.data or []) if b.get("linkStatus") != "verified"] if li.ok else []
    rows += [(b, "verified") for b in (li.data or []) if b.get("linkStatus") == "verified"] if li.ok else []
    if not rows:
        await ctx.say(ctx.t("empty"))
        return
    await ctx.choose(ctx.t("o_buyers"), [(f"o:buy:{b['id']}", short(b["businessName"]), f"{b['type']} · {b['city']} · {st}")
                                         for b, st in rows[:10]])


async def _buyer(ctx: Ctx, bid: str) -> None:
    rows = []
    for scope in ("unlinked", "linked"):
        r = await ctx.api("GET", "/api/v1/fpo/buyers", params={"scope": scope})
        rows += r.data if r.ok else []
    b = next((x for x in rows if x["id"] == bid), None)
    if not b:
        await ctx.say(ctx.t("empty"))
        return
    ctx.d["buyerName"] = b["businessName"]
    rel = await ctx.api("GET", f"/api/v1/fpo/buyers/{bid}/reliability")
    score = (rel.data or {}).get("score") if rel.ok else None
    await ctx.buttons(f"{b['businessName']} ({b['type']})\n{b['city']}\nGSTIN: {b.get('gstin') or '-'} · FSSAI: "
                      f"{b.get('fssaiLicence') or '-'}\nCrops: {', '.join(b.get('acceptedCrops') or [])}\n"
                      f"Your FPO's status: {b.get('linkStatus') or 'not reviewed'}\nReliability: {score if score is not None else 'new'}",
                      [(f"o:bver:{bid}", ctx.t("verify")), (f"o:bsus:{bid}", ctx.t("suspend"))])


@op("o.buyer")
async def _do_buyer(ctx: Ctx, a: dict) -> None:
    body = {"action": a["action"], "note": "via WhatsApp"}
    if a.get("evidence"):
        body["evidence"] = a["evidence"]
    r = await ctx.api("POST", f"/api/v1/fpo/buyers/{a['id']}", json=body)
    ctx.clear()
    await (ctx.say(ctx.t("done_ok")) if r.ok else ctx.fail(r))


# ── transport ─────────────────────────────────────────────────────────────
async def _ops_shipments(ctx: Ctx) -> list[dict]:
    r = await ctx.api("GET", "/api/v1/fpo/shipments")
    return r.data if r.ok else []


async def _transport(ctx: Ctx) -> None:
    tr = await ctx.api("GET", "/api/v1/fpo/transporters/registered")
    rows = [(f"o:tr:{t['id']}", short(t["name"]), f"{t['status']} · {len(t.get('vehicles') or [])} vehicle(s)")
            for t in (tr.data or []) if t["status"] == "pending"] if tr.ok else []
    for s in await _ops_shipments(ctx):
        if s["status"] == "assigned" and not s.get("vehicleNo"):
            rows.append((f"o:shp:{s['id']}", f"{s['caseNo']} {kg(s['kg'])}",
                         short(f"needs truck · {s.get('buyerName') or ''}" + ("" if s["buyerConfirmed"] else " · buyer not confirmed"), 72)))
    if not rows:
        await ctx.say(ctx.t("empty"))
        return
    await ctx.choose(ctx.t("o_transport"), rows[:10])


async def _transporter(ctx: Ctx, tid: str) -> None:
    r = await ctx.api("GET", "/api/v1/fpo/transporters/registered")
    t = next((x for x in (r.data or []) if x["id"] == tid), None) if r.ok else None
    if not t:
        await ctx.say(ctx.t("empty"))
        return
    ctx.d["trName"] = t["name"]
    v = "; ".join(f"{x['vehicleNo']} {x['vehicleType']} {x['capacityKg']} kg" for x in t.get("vehicles") or [])
    await ctx.buttons(f"{t['name']}\n{t.get('phone') or ''}\nVehicles: {v}\nStatus: {t['status']}",
                      [(f"o:tver:{tid}:verify", ctx.t("verify")), (f"o:tver:{tid}:suspend", ctx.t("suspend"))])


@op("o.transporter")
async def _do_transporter(ctx: Ctx, a: dict) -> None:
    r = await ctx.api("POST", f"/api/v1/fpo/transporters/{a['id']}/verify", json={"action": a["action"]})
    await (ctx.say(ctx.t("done_ok")) if r.ok else ctx.fail(r))


async def _shipment(ctx: Ctx, sid: str) -> None:
    s = next((x for x in await _ops_shipments(ctx) if x["id"] == sid), None)
    if not s:
        await ctx.say(ctx.t("empty"))
        return
    text = (f"{s['caseNo']}: {s['crop']} {kg(s['kg'])}\nFarmer: {s.get('farmerName') or '-'}, {s.get('village') or '-'}\n"
            f"Buyer: {s.get('buyerName') or '-'} {s.get('buyerPhone') or ''} ({'confirmed' if s['buyerConfirmed'] else 'not confirmed'})\n"
            f"Planned: " + ", ".join(f"{g} {v} kg" for g, v in (s.get("plannedKg") or {}).items()) +
            f"\nTruck: {s.get('vehicleNo') or '-'} {s.get('driverPhone') or ''}\nStage: {s['stage'].replace('_', ' ')}")
    btns = []
    if s["status"] == "assigned" and not s.get("vehicleNo"):
        btns.append((f"o:book:{sid}", ctx.t("o_book")))
    if s["status"] == "assigned" and s.get("vehicleNo") and not s.get("pickupWeighed"):
        btns.append((f"o:weigh:{sid}", ctx.t("o_weigh_btn")))
    await (ctx.buttons(text, btns) if btns else ctx.say(text))


@op("o.book")
async def _do_book(ctx: Ctx, a: dict) -> None:
    r = await ctx.api("POST", f"/api/v1/fpo/shipments/{a['id']}/book",
                      json={"vehicleNo": a["vehicleNo"], "driverPhone": a["driverPhone"]})
    ctx.clear()
    await (ctx.say(ctx.t("done_ok")) if r.ok else ctx.fail(r))


async def _weigh_list(ctx: Ctx) -> None:
    rows = [s for s in await _ops_shipments(ctx) if s["status"] == "assigned" and s.get("vehicleNo") and not s.get("pickupWeighed")]
    if not rows:
        await ctx.say(ctx.t("empty"))
        return
    await ctx.choose(ctx.t("o_weigh"), [(f"o:shp:{s['id']}", f"{s['caseNo']} {kg(s['kg'])}",
                                         short(f"{s.get('vehicleNo')} · {s.get('village') or ''} → {s.get('buyerName') or ''}", 72))
                                        for s in rows[:10]])


@op("o.weigh")
async def _do_weigh(ctx: Ctx, a: dict) -> None:
    r = await ctx.api("POST", f"/api/v1/shipments/{a['id']}/status",
                      json={"status": "picked_up", "weighedKg": a["weighedKg"], "photos": a.get("photos") or []},
                      idempotency_key=f"wa-weigh-{a['id']}")
    ctx.clear()
    await (ctx.say(ctx.t("done_ok")) if r.ok else ctx.fail(r))


# ── payments, disputes, reports ───────────────────────────────────────────
async def _payments(ctx: Ctx) -> None:
    r = await ctx.api("GET", "/api/v1/fpo/payments")
    if not r.ok:
        await ctx.fail(r)
        return
    rows = sorted(r.data, key=lambda p: (p["status"] != "disputed", not p["overdue"]))
    if not rows:
        await ctx.say(ctx.t("empty"))
        return
    await ctx.choose(ctx.t("o_payments"), [
        (f"o:pay:{p['id']}", f"{p.get('caseNo') or ''} ₹{rupees(p['amountPaise'], True)}",
         short(f"{p['status']}{' · OVERDUE' if p['overdue'] else ''} · {p.get('buyerName') or ''} → {p.get('farmerName') or ''}", 72))
        for p in rows[:10]])


@op("o.pay")
async def _do_pay(ctx: Ctx, a: dict) -> None:
    r = await ctx.api("POST", f"/api/v1/fpo/payments/{a['id']}/confirm-received", json={"evidence": a["evidence"]},
                      idempotency_key=f"wa-fpay-{a['id']}")
    ctx.clear()
    await (ctx.say(ctx.t("done_ok")) if r.ok else ctx.fail(r))


async def _disputes(ctx: Ctx) -> None:
    r = await ctx.api("GET", "/api/v1/fpo/disputes", params={"status_": "open"})
    if not r.ok:
        await ctx.fail(r)
        return
    if not r.data:
        await ctx.say(ctx.t("empty"))
        return
    await ctx.choose(ctx.t("o_disputes"), [(f"o:disp:{d['id']}", d["reason"].replace("_", " "),
                                            f"by {d['raisedByRole']} · decide by {d['deadline'][:16].replace('T', ' ')} UTC")
                                           for d in r.data[:10]])


async def _dispute(ctx: Ctx, did: str) -> None:
    r = await ctx.api("GET", "/api/v1/fpo/disputes", params={"status_": "open"})
    d = next((x for x in (r.data or []) if x["id"] == did), None) if r.ok else None
    if not d:
        await ctx.say(ctx.t("empty"))
        return
    fmt = lambda m: ", ".join(f"{g} {v} kg" for g, v in (m or {}).items()) or "-"  # noqa: E731
    await ctx.buttons(f"Dispute: {d['reason'].replace('_', ' ')} (raised by {d['raisedByRole']})\n"
                      f"Weighed at pickup: {fmt(d.get('pickupWeighedKg'))}\nBuyer received: {fmt(d.get('buyerReceivedKg'))}\n"
                      f"Deadline: {d['deadline'][:16].replace('T', ' ')} UTC", [(f"o:dec:{did}", "Decide")])


@op("o.decide")
async def _do_decide(ctx: Ctx, a: dict) -> None:
    r = await ctx.api("POST", f"/api/v1/fpo/disputes/{a['id']}/decision", json={"acceptedKg": a["acceptedKg"], "note": a["note"]})
    ctx.clear()
    await (ctx.say(ctx.t("done_ok")) if r.ok else ctx.fail(r))


async def _reports(ctx: Ctx) -> None:
    r = await ctx.api("GET", "/api/v1/fpo/overview")
    if not r.ok:
        await ctx.fail(r)
        return
    k = r.data["kpis"]
    kpis = (f"Paid to farmers: ₹{rupees(k['netPaidToFarmers'])}\nExtra vs mandi: ₹{rupees(k['extraVsMandi'])} ({k['upliftPct']:+.0f}%)\n"
            f"Rescued: {kg(k['kgRescued'])}\nOpen cases: {k['openCases']} · no feasible plan: {k['noFeasiblePlan']}\n"
            f"Active buyers: {k['activeBuyers']}")
    rec = await ctx.api("GET", "/api/v1/fpo/ledger/reconciliation")
    if rec.ok and isinstance(rec.data, dict):
        bal = rec.data.get("balanced", rec.data.get("ok"))
        if bal is not None:
            kpis += f"\nLedger balanced: {'yes' if bal else 'NO, check the dashboard'}"
    await ctx.say(ctx.t("o_report", fpo=r.data.get("fpoName") or "FPO", kpis=kpis))
