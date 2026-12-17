"""Buyers pay through the platform (Cashfree Payment Gateway).

1. Buyer → POST /payments/{id}/checkout: we create a Cashfree order for what is still owed and return the
   payment_session_id; the web app opens Cashfree's hosted checkout with it.
2. Cashfree → POST /payments/cashfree/webhook (signature checked) when the payment succeeds or fails.
3. Buyer returns to the site → POST /payments/gateway/{orderId}/refresh re-reads the order from Cashfree, so the
   payment is recorded even if the webhook is late.
A successful gateway payment marks the Payment paid (confirmedByRole "gateway") and posts the payment_received
journal, so the farmer's money received and the FPO's finance pages update at once.
"""
from __future__ import annotations

import json
import logging
import re
import secrets

from beanie import PydanticObjectId
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from ..config import get_settings
from ..deps import client_ip, current_buyer
from ..integrations import cashfree
from ..models import Farmer, GatewayOrder, Payment, User, utcnow
from ..services.audit import audit

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1", tags=["payments"])


class CheckoutOut(BaseModel):
    orderId: str
    paymentSessionId: str
    mode: str  # "sandbox" | "production" (Cashfree JS SDK)
    amount: float


class GatewayStatusOut(BaseModel):
    orderId: str
    status: str  # created | paid | failed | expired
    paymentId: str
    paymentStatus: str


def _customer_phone(user: User) -> str | None:
    """Cashfree wants a 10-digit Indian number, or +<country><number> for others."""
    if not user.phone:
        return None
    if user.phone.startswith("+91") and len(user.phone) == 13:
        return user.phone[3:]
    return user.phone


@router.post("/payments/{payment_id}/checkout", response_model=CheckoutOut)
async def checkout(payment_id: PydanticObjectId, request: Request, bu=Depends(current_buyer)):
    user, buyer = bu
    s = get_settings()
    p = await Payment.find_one(Payment.id == payment_id, Payment.buyerId == buyer.id)
    if p is None:
        raise HTTPException(404, "Payment not found")
    if p.status == "paid":
        raise HTTPException(409, "This payment is already paid")
    if p.status == "disputed":
        raise HTTPException(409, "This payment is disputed; the FPO must resolve it first")
    if p.settlementJournalId is None:
        raise HTTPException(409, "Nothing is due yet: the delivery is not settled")
    due = p.amountPaise - p.receivedPaise
    if due < 100:
        raise HTTPException(409, "Nothing outstanding on this payment")
    phone = _customer_phone(user)
    if not phone:
        raise HTTPException(422, "Add your mobile number in your profile before paying online")
    order_id = f"pm_{p.id}_{secrets.token_hex(4)}"
    web = s.public_web_url.rstrip("/")
    api = s.public_api_url.rstrip("/")
    try:
        res = await cashfree.create_order(
            order_id=order_id, amount_rupees=due / 100, customer_id=f"buyer{buyer.id}", customer_phone=phone,
            customer_email=user.email, customer_name=buyer.businessName or user.name,
            return_url=f"{web}/?cf_order={order_id}#/buyer",
            notify_url=f"{api}/api/v1/payments/cashfree/webhook" if api.startswith("https://") else None,
            note=f"Panta Mitra produce payment {p.id}")
    except cashfree.CashfreeError as e:
        raise HTTPException(e.status, str(e)) from None
    session_id = res.get("payment_session_id")
    if not session_id:
        raise HTTPException(502, "Payment gateway did not return a checkout session")
    await GatewayOrder(orderId=order_id, paymentId=p.id, buyerId=buyer.id, fpoId=p.fpoId,
                       env="production" if s.cashfree_env == "production" else "test", amountPaise=due,
                       cfOrderId=str(res.get("cf_order_id") or "") or None, paymentSessionId=session_id).insert()
    await audit(user.id, "payment.checkout_started", "payments", p.id, after={"orderId": order_id, "amountPaise": due},
                ip=client_ip(request))
    return CheckoutOut(orderId=order_id, paymentSessionId=session_id, mode=cashfree.sdk_mode(), amount=due / 100)


async def record_success(go: GatewayOrder, cf_payment_id: str | None, method: str | None, paid_rupees: float | None,
                         source: str) -> GatewayOrder:
    """Idempotent: mark the gateway order paid and the Payment paid (once)."""
    from .finance import confirm_received
    if paid_rupees is not None and round(paid_rupees * 100) < go.amountPaise:
        log.warning("cashfree amount mismatch", extra={"orderId": go.orderId})
        await audit(None, "payment.gateway_amount_mismatch", "gateway_orders", go.id,
                    after={"paidPaise": round(paid_rupees * 100), "expectedPaise": go.amountPaise, "source": source})
        return go
    now = utcnow()
    res = await GatewayOrder.get_pymongo_collection().update_one(
        {"_id": go.id, "status": {"$ne": "paid"}},
        {"$set": {"status": "paid", "cfPaymentId": cf_payment_id, "paymentMethod": (method or "")[:40] or None,
                  "paidAt": now, "lastEvent": f"success:{source}", "updatedAt": now}})
    go = await GatewayOrder.get(go.id)
    if res.modified_count == 0:
        return go  # already recorded
    p = await Payment.get(go.paymentId)
    if p is None:
        return go
    if p.status in ("paid", "disputed"):
        # Money came in twice (or while disputed): the FPO must refund or resolve it from the Cashfree dashboard.
        await audit(None, "payment.gateway_needs_review", "payments", p.id,
                    after={"orderId": go.orderId, "paymentStatus": p.status, "amountPaise": go.amountPaise})
        return go
    evidence = f"Cashfree order {go.orderId}" + (f", payment {cf_payment_id}" if cf_payment_id else "")
    try:
        p = await confirm_received(p, None, "gateway", evidence,
                                   extra={"method": "cashfree", "reference": go.orderId, "gatewayOrderId": go.orderId,
                                          "gatewayPaymentId": cf_payment_id})
    except HTTPException as e:
        await audit(None, "payment.gateway_needs_review", "payments", p.id,
                    after={"orderId": go.orderId, "reason": str(e.detail)})
        return go
    await audit(None, "payment.paid_via_gateway", "payments", p.id,
                after={"orderId": go.orderId, "cfPaymentId": cf_payment_id, "amountPaise": go.amountPaise})
    from ..services.notify import notify
    farmer = await Farmer.get(p.farmerId)
    await notify(farmer.userId if farmer else None, "payment.received", "Payment received",
                 f"The buyer paid ₹{go.amountPaise / 100:,.0f} through Panta Mitra.", {"paymentId": str(p.id)})
    return go


@router.post("/payments/gateway/{order_id}/refresh", response_model=GatewayStatusOut)
async def refresh(order_id: str, bu=Depends(current_buyer)):
    """After Cashfree sends the buyer back: read the order's status from Cashfree and record it."""
    _, buyer = bu
    go = await GatewayOrder.find_one(GatewayOrder.orderId == order_id, GatewayOrder.buyerId == buyer.id)
    if go is None:
        raise HTTPException(404, "Order not found")
    if go.status != "paid":
        try:
            order = await cashfree.get_order(order_id)
        except cashfree.CashfreeError as e:
            raise HTTPException(e.status, str(e)) from None
        st = order.get("order_status")
        if st == "PAID":
            cf_payment_id, method = None, None
            try:
                for pay in await cashfree.get_order_payments(order_id):
                    if pay.get("payment_status") == "SUCCESS":
                        cf_payment_id, method = str(pay.get("cf_payment_id") or "") or None, pay.get("payment_group")
                        break
            except cashfree.CashfreeError:
                pass
            go = await record_success(go, cf_payment_id, method, float(order.get("order_amount") or 0) or None,
                                      "status_check")
        elif st in ("EXPIRED", "TERMINATED"):
            await GatewayOrder.get_pymongo_collection().update_one(
                {"_id": go.id, "status": "created"}, {"$set": {"status": "expired", "updatedAt": utcnow()}})
            go = await GatewayOrder.get(go.id)
    p = await Payment.get(go.paymentId)
    return GatewayStatusOut(orderId=go.orderId, status=go.status, paymentId=str(go.paymentId),
                            paymentStatus=p.status if p else "unknown")


ORDER_ID = re.compile(r"^pm_[0-9a-f]{24}_[0-9a-f]{8}$")


@router.post("/payments/cashfree/webhook", include_in_schema=False)
async def webhook(request: Request):
    raw = await request.body()
    if not cashfree.verify_webhook(raw, request.headers.get("x-webhook-timestamp"),
                                   request.headers.get("x-webhook-signature")):
        raise HTTPException(401, "Bad signature")
    try:
        event = json.loads(raw)
    except ValueError:
        raise HTTPException(400, "Bad JSON") from None
    kind = str(event.get("type") or "")
    data = event.get("data") or {}
    order_id = str((data.get("order") or {}).get("order_id") or "")
    if not ORDER_ID.match(order_id):
        return {"ok": True, "ignored": "unknown order"}
    go = await GatewayOrder.find_one(GatewayOrder.orderId == order_id)
    if go is None:
        return {"ok": True, "ignored": "unknown order"}
    pay = data.get("payment") or {}
    if kind == "PAYMENT_SUCCESS_WEBHOOK" and pay.get("payment_status") == "SUCCESS":
        amount = pay.get("payment_amount")
        await record_success(go, str(pay.get("cf_payment_id") or "") or None, pay.get("payment_group"),
                             float(amount) if amount is not None else None, "webhook")
    elif kind in ("PAYMENT_FAILED_WEBHOOK", "PAYMENT_USER_DROPPED_WEBHOOK"):
        # The buyer can try again on the same order; only note the last event.
        await GatewayOrder.get_pymongo_collection().update_one(
            {"_id": go.id, "status": "created"}, {"$set": {"lastEvent": kind[:60], "updatedAt": utcnow()}})
    return {"ok": True}
