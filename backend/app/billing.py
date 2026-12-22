"""Entitlements, quotas and Razorpay (TEST MODE ONLY). Card data never touches this server."""
import hashlib
import hmac
from datetime import UTC, datetime, timedelta

import httpx
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from . import models as m
from .config import get_plans, get_settings, razorpay_plan_id

API = "https://api.razorpay.com/v1"


def period() -> str:
    return m.now().strftime("%Y-%m")


def usage(db: Session, org_id: str) -> int:
    row = db.get(m.Usage, (org_id, period()))
    return row.documents if row else 0


def reserve(db: Session, org: m.Organisation, count: int) -> None:
    """Atomically consume monthly quota. The row lock stops concurrent uploads overshooting."""
    limit = get_plans()[org.plan]["documents_per_month"]
    db.execute(insert(m.Usage).values(org_id=org.id, period=period(), documents=0).on_conflict_do_nothing())
    row = db.scalar(select(m.Usage).where(m.Usage.org_id == org.id, m.Usage.period == period()).with_for_update()
                    .execution_options(populate_existing=True))
    if row.documents + count > limit:
        raise HTTPException(402, f"Monthly limit of {limit} documents reached "
                                 f"({row.documents} used, {count} requested). Upgrade to continue.")
    row.documents += count


def _call(method: str, path: str, **kw) -> dict:
    s = get_settings()
    if not (s.razorpay_key_id and s.razorpay_key_secret):
        raise HTTPException(503, "Payments are not configured. Add Razorpay test keys.")
    try:
        r = httpx.request(method, API + path, auth=(s.razorpay_key_id, s.razorpay_key_secret), timeout=20, **kw)
        r.raise_for_status()
    except httpx.HTTPError:
        raise HTTPException(502, "Payment provider request failed") from None
    return r.json()


def create_subscription(db: Session, org: m.Organisation, plan: str) -> m.Subscription:
    if plan not in get_plans() or not get_plans()[plan]["price_paise"]:
        raise HTTPException(422, "Choose a paid plan")
    plan_id = razorpay_plan_id(plan)
    if not plan_id:
        raise HTTPException(503, "Payments are not configured for this plan")
    live = db.scalar(select(m.Subscription).where(
        m.Subscription.org_id == org.id, m.Subscription.status.in_(["authenticated", "active", "pending"])))
    if live:
        raise HTTPException(409, "Cancel the current subscription before choosing another")
    data = _call("POST", "/subscriptions", json={"plan_id": plan_id, "total_count": 12, "customer_notify": 1,
                                                 "notes": {"org_id": org.id}})
    sub = m.Subscription(org_id=org.id, plan=plan, provider_id=data["id"], status=data.get("status", "created"))
    db.add(sub)
    return sub


def _hmac(secret: str, message: bytes) -> str:
    return hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()


def verify_checkout(db: Session, org: m.Organisation, payment_id: str, subscription_id: str, signature: str) -> m.Subscription:
    sub = db.scalar(select(m.Subscription).where(m.Subscription.provider_id == subscription_id,
                                                 m.Subscription.org_id == org.id).with_for_update())
    secret = get_settings().razorpay_key_secret
    if not sub or not secret or not hmac.compare_digest(
            _hmac(secret, f"{payment_id}|{sub.provider_id}".encode()), signature):
        raise HTTPException(400, "Payment verification failed")
    if sub.status in ("created", "authenticated", "pending"):
        sub.status = "active"
        sub.current_end = sub.current_end or m.now() + timedelta(days=31)
        org.plan = sub.plan
    return sub


def handle_webhook(db: Session, body: bytes, signature: str, event_id: str, payload: dict) -> str:
    secret = get_settings().razorpay_webhook_secret
    if not secret or not hmac.compare_digest(_hmac(secret, body), signature or ""):
        raise HTTPException(400, "Invalid webhook signature")
    event_id = event_id or hashlib.sha256(body).hexdigest()
    kind = payload.get("event", "")
    entity = (payload.get("payload", {}).get("subscription") or {}).get("entity") or {}
    payment = (payload.get("payload", {}).get("payment") or {}).get("entity") or {}
    sub_id = entity.get("id") or payment.get("subscription_id")
    sub = db.scalar(select(m.Subscription).where(m.Subscription.provider_id == sub_id).with_for_update()) if sub_id else None
    inserted = db.execute(insert(m.BillingEvent).values(
        event_id=event_id[:100], org_id=sub.org_id if sub else None, kind=kind[:60],
        amount_paise=payment.get("amount"), status=payment.get("status") or entity.get("status"))
        .on_conflict_do_nothing().returning(m.BillingEvent.event_id)).first()
    if not inserted:
        return "duplicate"
    if not sub:
        return "ignored"
    org = db.get(m.Organisation, sub.org_id)
    status = {"subscription.authenticated": "authenticated", "subscription.activated": "active",
              "subscription.charged": "active", "subscription.resumed": "active",
              "subscription.pending": "pending", "subscription.halted": "halted", "subscription.paused": "paused",
              "subscription.cancelled": "cancelled", "subscription.completed": "completed",
              "payment.failed": "pending"}.get(kind)
    if not status:
        return "ignored"
    # Out-of-order delivery must not revive a finished subscription.
    if sub.status in ("cancelled", "completed") and status not in ("cancelled", "completed"):
        return "stale"
    sub.status = status
    if entity.get("current_end"):
        sub.current_end = datetime.fromtimestamp(entity["current_end"], UTC)
    if status == "active":
        org.plan = sub.plan
    elif status in ("halted", "paused", "cancelled", "completed"):
        # A late event for an old subscription must not downgrade a customer who has a newer live one.
        other = db.scalar(select(m.Subscription).where(
            m.Subscription.org_id == org.id, m.Subscription.id != sub.id,
            m.Subscription.status.in_(["active", "pending"])))
        org.plan = other.plan if other else "free"  # 'pending' (retrying a failed charge) keeps access
    return "processed"


def cancel(db: Session, org: m.Organisation) -> m.Subscription:
    sub = db.scalar(select(m.Subscription).where(
        m.Subscription.org_id == org.id, m.Subscription.status.in_(["created", "authenticated", "active", "pending"]))
        .order_by(m.Subscription.created_at.desc()))
    if not sub:
        raise HTTPException(404, "No subscription to cancel")
    at_end = sub.status == "active"
    _call("POST", f"/subscriptions/{sub.provider_id}/cancel", json={"cancel_at_cycle_end": int(at_end)})
    if at_end:
        sub.cancel_at_period_end = True  # webhook 'subscription.cancelled' downgrades later
    else:
        sub.status = "cancelled"
        org.plan = "free"
    return sub
