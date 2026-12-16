"""Farmer on WhatsApp: registration, voice/typed crop reporting with follow-up questions and a review before
anything is sent, crop photos, buyer offers (DARE plans), pickups, deliveries, payments and complaints.

Everything is done through the farmer endpoints the app uses (/me/onboarding/farmer, /uploads/voice, /extract,
/uploads/photo, /cases, /cases/{id}/plans/{v}/accept, /shipments/{id}/acknowledge|disputes, /payments/...).
"""
from __future__ import annotations

from ..models import Fpo
from ..services.audit import audit
from ..services.extract import CROPS
from .core import Ctx, new_id
from .flow import (
    confirm,
    fetch_media,
    kg,
    nice_date,
    number,
    op,
    parse_date,
    qty_kg,
    rel_day,
    rupees,
    short,
    to_supported_audio,
)

NAME = "farmer"
REASONS = ["unsold", "price_crash", "buyer_cancelled", "truck_breakdown", "other"]
MAX_PHOTOS = 6
PHOTO_KINDS = ["full_lot", "close_up"]  # then "other"


async def _farmer(ctx: Ctx) -> dict | None:
    r = await ctx.api("GET", "/api/v1/me")
    return r.data.get("farmer") if r.ok else None


# ── menu ──────────────────────────────────────────────────────────────────
async def menu(ctx: Ctx) -> None:
    f = await _farmer(ctx)
    if f is None:
        await start_register(ctx)
        return
    rows = [("f:m:sell", ctx.t("f_sell"), None), ("f:m:listings", ctx.t("f_listings"), None),
            ("f:m:offers", ctx.t("f_offers"), None), ("f:m:pickup", ctx.t("f_pickup"), None),
            ("f:m:payments", ctx.t("f_payments"), None), ("f:m:profile", ctx.t("f_profile"), None),
            ("f:m:help", ctx.t("f_help"), None)]
    await ctx.choose(ctx.t("farmer_menu"), rows, button=ctx.t("menu_button"))


async def on_free(ctx: Ctx) -> bool:
    """No flow running: a voice note or a crop description starts a new listing straight away."""
    ib = ctx.inbound
    if ib.kind in ("audio",) or (ib.kind == "text" and qty_kg(ib.text) and any(
            n in ib.text.lower() for names in CROPS.values() for n in names)):
        if await _farmer(ctx) is None:
            await start_register(ctx)
            return True
        _new_draft(ctx)
        await _sell_input(ctx)
        return True
    if ib.kind == "image":
        await ctx.say(ctx.t("ask_photos"))
        return False
    return False


async def on_reply(ctx: Ctx, rid: str) -> bool:
    if not rid.startswith("f:"):
        return False
    parts = rid.split(":")
    k, args = parts[1], parts[2:]
    if k == "m":
        return await _menu_pick(ctx, args[0])
    if k == "reg":
        return await _reg_reply(ctx, args)
    if k == "sell":
        return await _sell_reply(ctx, args)
    if k == "case":
        await _case_detail(ctx, args[0])
        return True
    if k == "offer":
        await _offer(ctx, args[0])
        return True
    if k == "terms":
        await _terms(ctx, args[0], int(args[1]))
        return True
    if k == "acc":
        await _accept(ctx, args[0], int(args[1]))
        return True
    if k == "rej":
        await _reject(ctx, args[0], int(args[1]))
        return True
    if k == "plan":
        r = await ctx.api("POST", f"/api/v1/cases/{args[0]}/plan", idempotency_key=f"wa-plan-{ctx.inbound.wamid}")
        if not r.ok:
            await ctx.fail(r)
        else:
            await _offer(ctx, args[0])
        return True
    if k == "ship":
        await _shipment(ctx, args[0], args[1])
        return True
    if k == "ack":
        await confirm(ctx, ctx.t("confirm_delivery"), "f.ack", {"shipmentId": args[0]})
        return True
    if k == "disp":
        ctx.go("farmer.dispute", "reason", dispute={"shipmentId": args[0]})
        await ctx.choose(ctx.t("dispute_reason"), [(f"f:dr:{r}", ctx.t(f"d_{r}"), None) for r in
                                                   ("short_weight", "grade", "damaged", "not_delivered", "other")])
        return True
    if k == "dr" and ctx.contact.flow == "farmer.dispute":
        ctx.d["dispute"]["reason"] = args[0]
        ctx.go("farmer.dispute", "note")
        await ctx.say(ctx.t("ask_note"))
        return True
    if k == "pay":
        await _payment(ctx, args[0])
        return True
    if k == "recv":
        await confirm(ctx, ctx.t("money_received"), "f.recv", {"paymentId": args[0]})
        return True
    if k == "nrecv":
        ctx.go("farmer.notrecv", "note", payment=args[0])
        await ctx.say(ctx.t("ask_note"))
        return True
    if k == "rcpt":
        await _receipt(ctx, args[0])
        return True
    if k == "photo":
        ctx.go("farmer.profile", "photo")
        await ctx.say(ctx.t("reg_photo"))
        return True
    return False


async def _menu_pick(ctx: Ctx, what: str) -> bool:
    ctx.clear()
    if what == "help":
        await ctx.say(ctx.t("help"))
        return True
    if await _farmer(ctx) is None:
        await start_register(ctx)
        return True
    if what == "sell":
        _new_draft(ctx)
        ctx.go("farmer.sell", "start")
        await ctx.buttons(ctx.t("sell_start"), [("f:sell:manual", ctx.t("step_by_step"))])
    elif what == "listings":
        await _listings(ctx)
    elif what == "offers":
        await _offers(ctx)
    elif what == "pickup":
        await _pickups(ctx)
    elif what == "payments":
        await _payments(ctx)
    elif what == "profile":
        await _profile(ctx)
    return True


async def on_input(ctx: Ctx) -> bool:
    flow, step, ib = ctx.contact.flow, ctx.contact.step, ctx.inbound
    if flow == "farmer.reg":
        return await _reg_input(ctx)
    if flow == "farmer.sell":
        return await _sell_input(ctx)
    if flow == "farmer.dispute" and step == "note" and ib.kind == "text" and len(ib.text) >= 3:
        dd = ctx.d.get("dispute") or {}
        await confirm(ctx, f"{ctx.t('d_' + dd.get('reason', 'other'))}: {ib.text[:200]}", "f.dispute",
                      {**dd, "note": ib.text[:500]})
        return True
    if flow == "farmer.notrecv" and ib.kind == "text" and len(ib.text) >= 3:
        await confirm(ctx, f"{ctx.t('not_received')}: {ib.text[:200]}", "f.nrecv",
                      {"paymentId": ctx.d.get("payment"), "note": ib.text[:300]})
        return True
    if flow == "farmer.profile" and ib.kind == "image":
        await _profile_photo(ctx)
        ctx.clear()
        return True
    return False


# ── registration ──────────────────────────────────────────────────────────
REG_STEPS = ["name", "village", "mandal", "district", "state", "exp", "crops", "fpo", "loc", "photo"]


async def start_register(ctx: Ctx) -> None:
    me = await ctx.api("GET", "/api/v1/me")
    name = (me.data or {}).get("user", {}).get("name") if me.ok else None
    ctx.go("farmer.reg", "name", reg={"name": name} if name else {})
    if name:
        await _reg_next(ctx)
    else:
        await ctx.say(ctx.t("reg_name"))


async def _reg_next(ctx: Ctx) -> None:
    reg = ctx.d.setdefault("reg", {})
    for s in REG_STEPS:
        if s not in reg:
            ctx.go("farmer.reg", s)
            await _reg_prompt(ctx, s)
            return
    await _reg_review(ctx)


async def _reg_prompt(ctx: Ctx, s: str) -> None:
    if s == "state":
        await ctx.buttons(ctx.t("reg_state"), [("f:reg:state:Andhra Pradesh", "Andhra Pradesh"),
                                               ("f:reg:state:Telangana", "Telangana")])
    elif s == "exp":
        await ctx.buttons(ctx.t("reg_exp"), [("f:reg:skip:exp", ctx.t("skip"))])
    elif s == "mandal":
        await ctx.buttons(ctx.t("reg_mandal"), [("f:reg:skip:mandal", ctx.t("skip"))])
    elif s == "fpo":
        r = await ctx.api("GET", "/api/v1/fpos")
        fpos = r.data if r.ok else []
        rows = [(f"f:reg:fpo:{f['id']}", short(f["name"]), f.get("district")) for f in fpos[:9]]
        rows.append(("f:reg:fpo:none", ctx.t("reg_no_fpo"), None))
        await ctx.choose(ctx.t("reg_fpo"), rows, section="FPO")
    elif s == "loc":
        await ctx.ask_location(ctx.t("reg_location"))
        await ctx.buttons(ctx.t("choose"), [("f:reg:skip:loc", ctx.t("skip"))])
    elif s == "photo":
        await ctx.buttons(ctx.t("reg_photo"), [("f:reg:skip:photo", ctx.t("skip"))])
    else:
        await ctx.say(ctx.t({"name": "reg_name", "village": "reg_village", "district": "reg_district",
                             "crops": "reg_crops"}[s]))


async def _reg_reply(ctx: Ctx, args: list[str]) -> bool:
    reg = ctx.d.setdefault("reg", {})
    what = args[0]
    if what == "skip" and args[1] in ("exp", "mandal", "photo"):
        reg[args[1]] = None
    elif what == "skip" and args[1] == "loc":
        if not reg.get("fpo"):
            await ctx.ask_location(ctx.t("reg_location_needed"))
            return True
        reg["loc"] = None
    elif what == "state":
        reg["state"] = args[1]
    elif what == "fpo":
        reg["fpo"] = None if args[1] == "none" else args[1]
    elif what == "ok":
        await _reg_submit(ctx)
        return True
    elif what == "edit":
        ctx.d["reg"] = {"name": reg.get("name")}
        await _reg_next(ctx)
        return True
    else:
        return False
    await _reg_next(ctx)
    return True


async def _reg_input(ctx: Ctx) -> bool:
    ib, step, reg = ctx.inbound, ctx.contact.step, ctx.d.setdefault("reg", {})
    if step == "loc" and ib.kind == "location":
        reg["loc"] = {"lat": ib.lat, "lng": ib.lng}
    elif step == "photo" and ib.kind == "image":
        ok = await _profile_photo(ctx)
        reg["photo"] = True if ok else None
    elif ib.kind == "text" and ib.text and step in ("name", "village", "mandal", "district", "state"):
        reg[step] = ib.text.strip()[:80]
    elif ib.kind == "text" and step == "exp":
        n = number(ib.text)
        reg["exp"] = int(n) if n is not None and n <= 80 else None
    elif ib.kind == "text" and step == "crops":
        reg["crops"] = _crops(ib.text)
    else:
        await _reg_prompt(ctx, step)
        return True
    await _reg_next(ctx)
    return True


def _crops(text: str) -> list[str]:
    out = []
    for part in [p.strip() for p in text.replace("،", ",").replace(" and ", ",").split(",") if p.strip()][:20]:
        low = part.lower()
        hit = next((c for c, names in CROPS.items() if any(n in low for n in names)), None)
        out.append(hit or part[:40].title())
    return list(dict.fromkeys(out))


async def _reg_review(ctx: Ctx) -> None:
    reg = ctx.d["reg"]
    fpo_name = ctx.t("reg_no_fpo")
    if reg.get("fpo"):
        f = await Fpo.get(reg["fpo"])
        fpo_name = f.name if f else "-"
    ctx.go("farmer.reg", "review")
    ns = ctx.t("not_set")
    await ctx.buttons(ctx.t("reg_review", name=reg.get("name"), village=reg.get("village"), mandal=reg.get("mandal") or ns,
                            district=reg.get("district"), state=reg.get("state"), crops=", ".join(reg.get("crops") or []) or ns,
                            exp=reg.get("exp") if reg.get("exp") is not None else ns, fpo=fpo_name,
                            loc=ctx.t("loc_shared") if reg.get("loc") else ctx.t("loc_fpo"),
                            photo="✅" if reg.get("photo") else ns),
                      [("f:reg:ok", ctx.t("confirm")), ("f:reg:edit", ctx.t("edit"))])


async def _reg_submit(ctx: Ctx) -> None:
    reg = ctx.d.get("reg") or {}
    loc = reg.get("loc")
    if not loc and reg.get("fpo"):
        f = await Fpo.get(reg["fpo"])
        if f:
            loc = {"lat": f.location.coordinates[1], "lng": f.location.coordinates[0]}
    if not loc:
        ctx.go("farmer.reg", "loc")
        await ctx.ask_location(ctx.t("reg_location_needed"))
        return
    body = {"name": reg.get("name"), "village": reg.get("village"), "mandal": reg.get("mandal"),
            "district": reg.get("district"), "state": reg.get("state") or "Andhra Pradesh", "location": loc,
            "crops": reg.get("crops") or [], "experienceYears": reg.get("exp"), "fpoId": reg.get("fpo")}
    r = await ctx.api("POST", "/api/v1/me/onboarding/farmer", json=body)
    if not r.ok:
        await ctx.fail(r)
        return
    ctx.user.role = "farmer"
    if ctx.contact.language and ctx.user.language != ctx.contact.language:
        await ctx.api("PATCH", "/api/v1/me", json={"language": ctx.contact.language})
    ctx.clear()
    ctx.contact.data.pop("pendingRole", None)
    await ctx.say(ctx.t("reg_done"))
    await menu(ctx)


async def _profile_photo(ctx: Ctx) -> bool:
    got = await fetch_media(ctx)
    if not got:
        return False
    data, mime = got
    r = await ctx.api("POST", "/api/v1/me/photo", files={"file": (f"profile.{mime.split('/')[-1]}", data, mime)})
    if not r.ok:
        await ctx.fail(r)
        return False
    await ctx.say(ctx.t("photo_saved", n=1))
    return True


# ── sell: draft listing ───────────────────────────────────────────────────
def _new_draft(ctx: Ctx) -> None:
    ctx.go("farmer.sell", "start", draft={"id": f"wa{new_id()}", "f": {}, "ev": {}, "edited": [], "asked": [],
                                          "photos": [], "transcript": None, "voiceToken": None, "provider": None})


def _draft(ctx: Ctx) -> dict:
    if "draft" not in ctx.d:
        _new_draft(ctx)
    return ctx.d["draft"]


async def _sell_reply(ctx: Ctx, args: list[str]) -> bool:
    d, what = _draft(ctx), args[0]
    f = d["f"]
    if what == "manual":
        await _sell_next(ctx)
    elif what == "crop":
        if args[1] == "other":
            ctx.go("farmer.sell", "crop_type")
            await ctx.say(ctx.t("ask_crop_type"))
            return True
        _set(d, "crop", args[1])
        await _sell_next(ctx)
    elif what == "reason":
        _set(d, "reason", args[1])
        await _sell_next(ctx)
    elif what in ("ready", "harvest"):
        field = "readyFrom" if what == "ready" else "harvestDate"
        if args[1] == "x":
            ctx.go("farmer.sell", f"{what}_date")
            await ctx.say(ctx.t("ask_date"))
            return True
        _set(d, field, rel_day(int(args[1])))
        await _sell_next(ctx)
    elif what == "skip":
        d["asked"].append(args[1])
        await _sell_next(ctx)
    elif what == "done":
        d["asked"].append("photos")
        await _sell_next(ctx)
    elif what == "rmlast":
        if d["photos"]:
            d["photos"].pop()
        await ctx.buttons(ctx.t("photo_removed", n=len(d["photos"])),
                          [("f:sell:done", ctx.t("done"))])
    elif what == "submit":
        await _submit(ctx)
    elif what == "edit":
        await _edit_menu(ctx)
    elif what == "discard":
        ctx.clear()
        await ctx.say(ctx.t("cancelled"))
    elif what == "ed":
        field = args[1]
        d["asked"] = [a for a in d["asked"] if a != field]
        if field == "photos":
            d["photos"] = []
        elif field == "location":
            ctx.go("farmer.sell", "location")
            await ctx.ask_location(ctx.t("share_location"))
            return True
        else:
            f.pop(field, None)
        ctx.d["draft"]["editing"] = field
        await _ask(ctx, field)
    else:
        return False
    return True


def _set(d: dict, field: str, value, evidence: str | None = None) -> None:
    d["f"][field] = value
    if evidence:
        d["ev"][field] = evidence
    elif field in d["ev"] and field not in d["edited"]:
        d["edited"].append(field)


async def _sell_input(ctx: Ctx) -> bool:
    d, ib, step = _draft(ctx), ctx.inbound, ctx.contact.step or "start"
    if ib.kind == "audio":
        await _voice(ctx)
        return True
    if ib.kind == "image":
        await _photo(ctx)
        return True
    if ib.kind == "location" and step == "location":
        d["f"]["lat"], d["f"]["lng"] = ib.lat, ib.lng
        await _sell_next(ctx)
        return True
    if ib.kind != "text" or not ib.text:
        return False
    text = ib.text.strip()
    if step == "start":
        await _extract(ctx, transcript=text)
    elif step == "crop_type" or step == "crop":
        _set(d, "crop", _crops(text)[0] if _crops(text) else text[:40].title())
    elif step == "qtyKg":
        q = qty_kg(text)
        if not q:
            await ctx.say(ctx.t("ask_qty"))
            return True
        _set(d, "qtyKg", q)
    elif step in ("readyFrom", "ready_date", "harvestDate", "harvest_date"):
        iso = parse_date(text)
        if not iso:
            from ..services.extract import _date_near
            hit = _date_near(text, r".") if text else None
            iso = hit[0] if hit else None
        if not iso:
            await ctx.say(ctx.t("ask_date"))
            return True
        _set(d, "readyFrom" if step.startswith("ready") else "harvestDate", iso)
    elif step == "minPricePerKg":
        n = number(text)
        if n is None or n <= 0 or n > 1000:
            await ctx.say(ctx.t("type_number"))
            return True
        _set(d, "minPricePerKg", n)
    elif step == "notes":
        _set(d, "notes", text[:500])
    else:
        await _extract(ctx, transcript=text)
    await _sell_next(ctx)
    return True


async def _voice(ctx: Ctx) -> None:
    got = await fetch_media(ctx)
    if not got:
        return
    data, mime = await to_supported_audio(*got)
    r = await ctx.api("POST", "/api/v1/uploads/voice",
                      files={"file": (f"voice.{mime.split('/')[-1]}", data, mime)}, data={"language": ctx.lang})
    if not r.ok:
        await ctx.fail(r)
        return
    d = _draft(ctx)
    d["voiceToken"] = r.data["token"]
    if not r.data.get("transcript"):
        await ctx.buttons(ctx.t("voice_off" if r.data.get("provider") == "none" else "voice_none"),
                          [("f:sell:manual", ctx.t("step_by_step"))])
        return
    d["transcript"] = r.data["transcript"][:4000]
    await ctx.say(ctx.t("voice_heard", text=short(r.data["transcript"], 600)))
    await _extract(ctx, voice_token=r.data["token"])
    await _sell_next(ctx)


async def _extract(ctx: Ctx, transcript: str | None = None, voice_token: str | None = None) -> None:
    d = _draft(ctx)
    body = {"form": "listing", "language": ctx.lang}
    if voice_token:
        body["voiceToken"] = voice_token
    else:
        body["transcript"] = transcript
        d["transcript"] = (transcript or "")[:4000]
    r = await ctx.api("POST", "/api/v1/extract", json=body)
    if not r.ok:
        return
    d["provider"] = r.data.get("provider")
    for name, fv in (r.data.get("fields") or {}).items():
        if name not in d["f"] and name in ("crop", "qtyKg", "reason", "readyFrom", "harvestDate", "minPricePerKg",
                                           "expectedPricePerKg", "packaging", "variety"):
            _set(d, name, fv["value"], fv.get("evidence"))


QUESTIONS = ["crop", "qtyKg", "reason", "readyFrom", "minPricePerKg", "photos"]


async def _sell_next(ctx: Ctx) -> None:
    d = _draft(ctx)
    editing = d.pop("editing", None)
    for q in QUESTIONS:
        if q == "photos":
            if "photos" not in d["asked"]:
                ctx.go("farmer.sell", "photos")
                await ctx.buttons(ctx.t("ask_photos"), [("f:sell:done", ctx.t("done"))])
                return
            continue
        if q not in d["f"] and q not in d["asked"]:
            await _ask(ctx, q)
            return
    if editing and editing not in d["f"] and editing not in d["asked"] and editing != "photos":
        await _ask(ctx, editing)
        return
    await _review(ctx)


async def _ask(ctx: Ctx, q: str) -> None:
    ctx.go("farmer.sell", q)
    if q == "crop":
        rows = [(f"f:sell:crop:{c}", c, None) for c in CROPS]
        rows.append(("f:sell:crop:other", ctx.t("crop_other"), None))
        await ctx.choose(ctx.t("ask_crop"), rows)
    elif q == "qtyKg":
        await ctx.say(ctx.t("ask_qty"))
    elif q == "reason":
        await ctx.choose(ctx.t("ask_reason"), [(f"f:sell:reason:{r}", ctx.t(f"reason_{r}"), None) for r in REASONS])
    elif q == "readyFrom":
        await ctx.buttons(ctx.t("ask_ready"), [("f:sell:ready:0", ctx.t("today")), ("f:sell:ready:1", ctx.t("tomorrow")),
                                               ("f:sell:ready:x", ctx.t("other_date"))])
    elif q == "harvestDate":
        await ctx.buttons(ctx.t("ask_harvest"), [("f:sell:harvest:0", ctx.t("today")),
                                                 ("f:sell:harvest:1", ctx.t("tomorrow")),
                                                 ("f:sell:harvest:x", ctx.t("other_date"))])
    elif q == "minPricePerKg":
        await ctx.buttons(ctx.t("ask_min_price"), [("f:sell:skip:minPricePerKg", ctx.t("skip"))])
    elif q == "notes":
        await ctx.buttons(ctx.t("ask_notes"), [("f:sell:skip:notes", ctx.t("skip"))])
    elif q == "photos":
        ctx.go("farmer.sell", "photos")
        await ctx.buttons(ctx.t("ask_photos"), [("f:sell:done", ctx.t("done"))])


async def _photo(ctx: Ctx) -> None:
    d = _draft(ctx)
    if len(d["photos"]) >= MAX_PHOTOS:
        await ctx.buttons(ctx.t("photo_limit"), [("f:sell:done", ctx.t("done")), ("f:sell:rmlast", ctx.t("remove_last"))])
        return
    got = await fetch_media(ctx)
    if not got:
        return
    data, mime = got
    kind = PHOTO_KINDS[len(d["photos"])] if len(d["photos"]) < len(PHOTO_KINDS) else "other"
    r = await ctx.api("POST", "/api/v1/uploads/photo", files={"file": (f"lot.{mime.split('/')[-1]}", data, mime)},
                      data={"crop": d["f"].get("crop") or "Tomato", "kind": kind})
    if not r.ok:
        await ctx.fail(r)
        return
    d["photos"].append({"token": r.data["token"], "kind": kind})
    await ctx.buttons(ctx.t("photo_saved", n=len(d["photos"])),
                      [("f:sell:done", ctx.t("done")), ("f:sell:rmlast", ctx.t("remove_last"))])


async def _review(ctx: Ctx) -> None:
    d, f = _draft(ctx), _draft(ctx)["f"]
    me = await _farmer(ctx) or {}
    ns = ctx.t("not_set")
    ctx.go("farmer.sell", "review")
    await ctx.buttons(ctx.t("listing_review", crop=f.get("crop", ns), qty=kg(f.get("qtyKg")),
                            reason=ctx.t(f"reason_{f['reason']}") if f.get("reason") in REASONS else ns,
                            village=me.get("village") or ns, ready=nice_date(f.get("readyFrom"), ctx),
                            harvest=nice_date(f.get("harvestDate"), ctx),
                            minp=f"₹{f['minPricePerKg']:g}/kg" if f.get("minPricePerKg") else ns,
                            notes=f.get("notes") or ns, photos=len(d["photos"]),
                            voice="✅" if d.get("voiceToken") else ns),
                      [("f:sell:submit", ctx.t("confirm")), ("f:sell:edit", ctx.t("edit")),
                       ("f:sell:discard", ctx.t("cancel"))])


async def _edit_menu(ctx: Ctx) -> None:
    labels = {"crop": "ask_crop", "qtyKg": "ask_qty", "reason": "ask_reason", "readyFrom": "ask_ready",
              "harvestDate": "ask_harvest", "minPricePerKg": "ask_min_price", "notes": "ask_notes",
              "photos": "ask_photos", "location": "share_location"}
    names = {"en": {"crop": "Crop", "qtyKg": "Quantity", "reason": "Reason", "readyFrom": "Pickup date",
                    "harvestDate": "Harvest date", "minPricePerKg": "Minimum price", "notes": "Notes",
                    "photos": "Photos (replace)", "location": "Location"},
             "te": {"crop": "పంట", "qtyKg": "పరిమాణం", "reason": "కారణం", "readyFrom": "పికప్ తేదీ",
                    "harvestDate": "కోత తేదీ", "minPricePerKg": "కనీస ధర", "notes": "గమనికలు",
                    "photos": "ఫోటోలు (మార్చు)", "location": "లొకేషన్"}}[ctx.lang]
    await ctx.choose(ctx.t("edit_what"), [(f"f:sell:ed:{k}", names[k], None) for k in labels])


async def _submit(ctx: Ctx) -> None:
    d = ctx.d.get("draft")
    if not d:
        await ctx.say(ctx.t("not_understood"))
        return
    f = d["f"]
    missing = [q for q in ("crop", "qtyKg", "reason") if q not in f]
    if missing:
        await _ask(ctx, missing[0])
        return
    body = {k: v for k, v in f.items() if k in ("crop", "qtyKg", "reason", "readyFrom", "harvestDate", "minPricePerKg",
                                                "expectedPricePerKg", "packaging", "variety", "notes", "lat", "lng")}
    body.update(confirmed=True, clientDraftId=d["id"], photoTokens=[p["token"] for p in d["photos"]][:MAX_PHOTOS],
                transcript=d.get("transcript"), voiceToken=d.get("voiceToken"))
    if d["ev"]:
        body["extraction"] = {"provider": d.get("provider") or "rules-v1",
                              "fields": {k: {"evidence": v, "editedByFarmer": k in d["edited"]} for k, v in d["ev"].items()}}
    r = await ctx.api("POST", "/api/v1/cases", json=body, idempotency_key=f"wa-case-{d['id']}")
    if not r.ok:
        await ctx.fail(r)
        return
    ctx.clear()
    await ctx.say(ctx.t("listing_sent", caseNo=r.data["caseNo"]))


# ── listings, offers ──────────────────────────────────────────────────────
async def _cases(ctx: Ctx) -> list[dict]:
    r = await ctx.api("GET", "/api/v1/cases", params={"limit": 20})
    return r.data if r.ok else []


def _status(c: dict) -> str:
    v = (c.get("verification") or {}).get("status")
    s = c["status"].replace("_", " ")
    return f"{s} · FPO: {v.replace('_', ' ')}" if v and v != "approved" else s


async def _listings(ctx: Ctx) -> None:
    cases = await _cases(ctx)
    if not cases:
        await ctx.say(ctx.t("empty"))
        return
    rows = [(f"f:case:{c['id']}", f"{c['caseNo']} {c['crop']}", short(f"{kg(c['qtyKg'])} · {_status(c)}", 72))
            for c in cases[:10]]
    await ctx.choose(ctx.t("f_listings"), rows)


async def _case_detail(ctx: Ctx, case_id: str) -> None:
    r = await ctx.api("GET", f"/api/v1/cases/{case_id}")
    if not r.ok:
        await ctx.fail(r)
        return
    c, ships, pays = r.data["case"], r.data["shipments"], r.data["payments"]
    ver = c.get("verification") or {}
    lines = [f"{c['caseNo']}: {c['crop']} {kg(c['qtyKg'])}", f"Status: {_status(c)}"]
    if ver.get("reason"):
        lines.append(f"FPO note: {ver['reason']}" + (f" (check: {', '.join(ver.get('fields') or [])})" if ver.get("fields") else ""))
    if c.get("minPricePerKg"):
        lines.append(f"Your minimum price (private 🔒): ₹{c['minPricePerKg']:g}/kg")
    lines.append(f"Photos: {len(c.get('photos') or [])}")
    if c.get("activePlan"):
        p = c["activePlan"]
        lines.append(f"DARE plan v{p['version']}: ₹{rupees(p['net'])} for you")
    for s in ships[:5]:
        lines.append(f"• Load {kg(s['kg'])} to {s.get('buyerName') or 'buyer'}: {s['status'].replace('_', ' ')}")
    await ctx.say("\n".join(lines))
    btns = []
    if c["status"] == "plan_ready" and c.get("activePlan"):
        btns.append((f"f:offer:{c['id']}", ctx.t("f_offers")))
    elif c["status"] in ("searching", "no_feasible_plan") and (ver.get("status") in (None, "approved")):
        btns.append((f"f:plan:{c['id']}", ctx.t("find_buyers")))
    if ships:
        btns.append((f"f:ship:{c['id']}:{ships[0]['id']}", ctx.t("f_pickup")))
    if pays:
        btns.append((f"f:pay:{pays[0]['id']}", ctx.t("f_payments")))
    if btns:
        await ctx.buttons(ctx.t("choose"), btns[:3])


def _plan_lines(p: dict, ctx: Ctx) -> str:
    out = []
    for ln in p.get("lines") or []:
        price = ln["gross"] / ln["kg"] if ln["kg"] else 0
        out.append(f"• {ln['buyerName']} ({ln['buyerType']}): {kg(ln['kg'])} at ₹{price:.1f}/kg = ₹{rupees(ln['gross'])}")
    if p.get("mandiKg"):
        out.append(f"• Local mandi: {kg(p['mandiKg'])}")
    return "\n".join(out) or "-"


async def _offers(ctx: Ctx) -> None:
    cases = [c for c in await _cases(ctx) if c["status"] == "plan_ready" and c.get("activePlan")]
    if not cases:
        await ctx.say(ctx.t("no_offers"))
        return
    if len(cases) == 1:
        await _offer(ctx, cases[0]["id"])
        return
    await ctx.choose(ctx.t("f_offers"), [(f"f:offer:{c['id']}", f"{c['caseNo']} {c['crop']}",
                                          f"₹{rupees(c['activePlan']['net'])} · {len(c['activePlan']['lines'])} buyer(s)")
                                         for c in cases[:10]])


async def _plan_for(ctx: Ctx, case_id: str) -> tuple[dict, dict] | None:
    r = await ctx.api("GET", f"/api/v1/cases/{case_id}")
    if not r.ok:
        await ctx.fail(r)
        return None
    c = r.data["case"]
    p = c.get("activePlan")
    if not p or not p.get("feasible"):
        await ctx.say(ctx.t("no_offers"))
        return None
    return c, p


async def _offer(ctx: Ctx, case_id: str) -> None:
    got = await _plan_for(ctx, case_id)
    if not got:
        return
    c, p = got
    await ctx.buttons(ctx.t("offer_new", crop=c["crop"], qty=kg(c["qtyKg"]), lines=_plan_lines(p, ctx), net=rupees(p["net"])),
                      [(f"f:acc:{case_id}:{p['version']}", ctx.t("accept")), (f"f:rej:{case_id}:{p['version']}", ctx.t("reject")),
                       (f"f:terms:{case_id}:{p['version']}", ctx.t("details"))])


def _terms_text(ctx: Ctx, c: dict, p: dict) -> str:
    unalloc = f"Unsold in this plan: {kg(p['unallocatedKg'])}\n" if p.get("unallocatedKg") else ""
    return ctx.t("offer_terms", caseNo=c["caseNo"], v=p["version"], lines=_plan_lines(p, ctx), costs=rupees(p["costs"]),
                 net=rupees(p["net"]), baseline=rupees(p["baseline"]), unalloc=unalloc)


async def _terms(ctx: Ctx, case_id: str, version: int) -> None:
    got = await _plan_for(ctx, case_id)
    if not got:
        return
    c, p = got
    await ctx.buttons(_terms_text(ctx, c, p), [(f"f:acc:{case_id}:{p['version']}", ctx.t("accept")),
                                               (f"f:rej:{case_id}:{p['version']}", ctx.t("reject"))])


async def _accept(ctx: Ctx, case_id: str, version: int) -> None:
    """Accept always shows every term first, then asks once more (spec: show all terms before accepting)."""
    got = await _plan_for(ctx, case_id)
    if not got:
        return
    c, p = got
    if p["version"] != version:
        await ctx.say("The offer changed; here is the latest one.")
        await _offer(ctx, case_id)
        return
    await confirm(ctx, _terms_text(ctx, c, p).rsplit("\n\n", 1)[0], "f.accept", {"caseId": case_id, "v": version},
                  yes=ctx.t("accept"))


@op("f.accept")
async def _do_accept(ctx: Ctx, a: dict) -> None:
    r = await ctx.api("POST", f"/api/v1/cases/{a['caseId']}/plans/{a['v']}/accept",
                      idempotency_key=f"wa-accept-{a['caseId']}-{a['v']}")
    await (ctx.say(ctx.t("offer_accepted")) if r.ok else ctx.fail(r))


async def _reject(ctx: Ctx, case_id: str, version: int) -> None:
    # There is no "reject plan" state in the workflow: an unaccepted plan simply is not accepted. We record the
    # farmer's answer and tell the FPO, who can re-plan or negotiate.
    from beanie import PydanticObjectId

    from ..models import RescueCase, User
    from ..services.notify import notify
    case = await RescueCase.get(PydanticObjectId(case_id))
    me = await _farmer(ctx)
    if case is None or not me or str(case.farmerId) != me["id"]:
        await ctx.say(ctx.t("not_understood"))
        return
    await audit(ctx.user.id, "plan.declined_by_farmer", "rescue_cases", case.id, after={"version": version, "via": "whatsapp"})
    if case.fpoId:
        for u in await User.find({"fpoId": case.fpoId, "role": {"$in": ["fpo_admin", "fpo_staff"]}}).to_list():
            await notify(u.id, "plan.declined", f"{case.caseNo}: farmer declined plan v{version}",
                         "The farmer rejected the buyer offer on WhatsApp. Re-plan or negotiate.", {"caseId": case_id})
    await ctx.say(ctx.t("offer_rejected"))


# ── pickups, deliveries ───────────────────────────────────────────────────
async def _pickups(ctx: Ctx) -> None:
    rows = []
    for c in await _cases(ctx):
        if c["status"] not in ("accepted", "in_transit", "rescued"):
            continue
        r = await ctx.api("GET", f"/api/v1/cases/{c['id']}")
        for s in (r.data or {}).get("shipments", []) if r.ok else []:
            rows.append((f"f:ship:{c['id']}:{s['id']}", f"{c['caseNo']} {kg(s['kg'])}",
                         short(f"{s.get('buyerName') or ''} · {s['status'].replace('_', ' ')}", 72)))
    if not rows:
        await ctx.say(ctx.t("empty"))
        return
    await ctx.choose(ctx.t("f_pickup"), rows[:10])


async def _shipment(ctx: Ctx, case_id: str, ship_id: str) -> None:
    r = await ctx.api("GET", f"/api/v1/cases/{case_id}")
    if not r.ok:
        await ctx.fail(r)
        return
    s = next((x for x in r.data["shipments"] if x["id"] == ship_id), None)
    if not s:
        await ctx.say(ctx.t("empty"))
        return
    lines = [f"{s.get('caseNo')}: {kg(s['kg'])} to {s.get('buyerName') or 'buyer'}", f"Status: {s['status'].replace('_', ' ')}"]
    if s.get("vehicleNo"):
        lines.append(f"Truck: {s['vehicleNo']}")
    if s.get("pickupAt"):
        lines.append(f"Pickup: {s['pickupAt'][:16].replace('T', ' ')} UTC")
    if s.get("pickupWeighed"):
        lines.append("Weighed at pickup: " + ", ".join(f"{g} {v} kg" for g, v in s["pickupWeighed"].items()))
    if s.get("pickupPhotos"):
        lines.append(f"Pickup photos: {len(s['pickupPhotos'])}")
    dp = s.get("deliveryProof") or {}
    if dp.get("receivedKg") is not None:
        lines.append(f"Buyer recorded received: {dp['receivedKg']:g} kg, grade ok: {dp.get('gradeOk')}")
    if s.get("handoverStatus"):
        lines.append(f"Handover: {s['handoverStatus'].replace('_', ' ')}")
    await ctx.say("\n".join(lines))
    for url in (s.get("pickupPhotos") or [])[:2]:
        await ctx.image(url, "Pickup")
    btns = []
    if s.get("handoverStatus") == "awaiting_ack":
        btns.append((f"f:ack:{ship_id}", ctx.t("confirm_delivery")))
    if s["status"] in ("picked_up", "delivered", "rejected_at_delivery"):
        btns.append((f"f:disp:{ship_id}", ctx.t("report_problem")))
    if btns:
        await ctx.buttons(ctx.t("choose"), btns)


@op("f.ack")
async def _do_ack(ctx: Ctx, a: dict) -> None:
    r = await ctx.api("POST", f"/api/v1/shipments/{a['shipmentId']}/acknowledge", idempotency_key=f"wa-ack-{a['shipmentId']}")
    await (ctx.say(ctx.t("done_ok")) if r.ok else ctx.fail(r))


@op("f.dispute")
async def _do_dispute(ctx: Ctx, a: dict) -> None:
    r = await ctx.api("POST", f"/api/v1/shipments/{a['shipmentId']}/disputes",
                      json={"reason": a.get("reason", "other"), "note": a["note"]})
    ctx.clear()
    await (ctx.say(ctx.t("dispute_opened")) if r.ok else ctx.fail(r))


# ── payments ──────────────────────────────────────────────────────────────
async def _all_payments(ctx: Ctx) -> list[tuple[dict, dict]]:
    out = []
    for c in await _cases(ctx):
        if c["status"] not in ("accepted", "in_transit", "rescued"):
            continue
        r = await ctx.api("GET", f"/api/v1/cases/{c['id']}")
        for p in (r.data or {}).get("payments", []) if r.ok else []:
            out.append((c, p))
    return out


async def _payments(ctx: Ctx) -> None:
    pays = await _all_payments(ctx)
    received = sum(p["receivedPaise"] for _, p in pays)
    pending = sum(max(p["amountPaise"] - p["receivedPaise"], 0) for _, p in pays)
    await ctx.say(ctx.t("earnings", received=rupees(received, True), pending=rupees(pending, True), n=len(pays)))
    if pays:
        await ctx.choose(ctx.t("f_payments"), [(f"f:pay:{p['id']}", f"{c['caseNo']} ₹{rupees(p['amountPaise'], True)}",
                                                p["status"]) for c, p in pays[:10]])


async def _payment(ctx: Ctx, pid: str) -> None:
    pays = {p["id"]: (c, p) for c, p in await _all_payments(ctx)}
    if pid not in pays:
        await ctx.say(ctx.t("empty"))
        return
    c, p = pays[pid]
    text = (f"{c['caseNo']} payment\nAmount: ₹{rupees(p['amountPaise'], True)}\nReceived: ₹{rupees(p['receivedPaise'], True)}\n"
            f"Status: {p['status']}" + (f"\nMethod: {p['method']}" if p.get("method") else "") +
            (f"\nDue: {p['dueAt'][:10]}" if p.get("dueAt") else ""))
    btns = []
    if p["status"] in ("pending", "claimed"):
        btns = [(f"f:recv:{pid}", ctx.t("money_received")), (f"f:nrecv:{pid}", ctx.t("not_received"))]
    elif p["status"] == "paid":
        btns = [(f"f:rcpt:{pid}", ctx.t("receipt"))]
    await (ctx.buttons(text, btns) if btns else ctx.say(text))


@op("f.recv")
async def _do_recv(ctx: Ctx, a: dict) -> None:
    r = await ctx.api("POST", f"/api/v1/payments/{a['paymentId']}/confirm-received",
                      idempotency_key=f"wa-recv-{a['paymentId']}")
    if r.ok:
        await _receipt(ctx, a["paymentId"])
    else:
        await ctx.fail(r)


@op("f.nrecv")
async def _do_nrecv(ctx: Ctx, a: dict) -> None:
    r = await ctx.api("POST", f"/api/v1/payments/{a['paymentId']}/not-received", json={"note": a["note"]})
    ctx.clear()
    await (ctx.say(ctx.t("dispute_opened")) if r.ok else ctx.fail(r))


async def _receipt(ctx: Ctx, pid: str) -> None:
    r = await ctx.api("GET", f"/api/v1/payments/{pid}/receipt")
    if not r.ok:
        await ctx.fail(r)
        return
    x = r.data
    await ctx.say(f"🧾 {x['receiptNo']}\nLot: {x.get('caseNo')} {x.get('crop') or ''}\nFarmer: {x.get('farmerName') or '-'}\n"
                  f"Buyer: {x.get('buyerName') or '-'}\nFPO: {x.get('fpoName') or '-'}\nQuantity: {kg(x.get('kg'))}\n"
                  f"Amount received: ₹{rupees(x['receivedPaise'], True)}\nMethod: {x.get('method') or '-'} "
                  f"{x.get('reference') or ''}\nPaid: {(x.get('paidAt') or '')[:10]}\n\n{x['note']}")


# ── profile ───────────────────────────────────────────────────────────────
async def _profile(ctx: Ctx) -> None:
    r = await ctx.api("GET", "/api/v1/me")
    if not r.ok:
        await ctx.fail(r)
        return
    u, f = r.data["user"], r.data.get("farmer") or {}
    text = (f"{u.get('name')}\n{u['phone']}\n{f.get('village')}, {f.get('mandal') or ''} {f.get('district')}, {f.get('state')}\n"
            f"Crops: {', '.join(f.get('crops') or []) or '-'}\nFPO membership: {f.get('membershipStatus')}")
    await ctx.buttons(text, [("sys:lang", ctx.t("language")), ("f:photo", ctx.t("update_photo"))])
