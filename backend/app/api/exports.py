import json

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select

from .. import billing, exports
from .. import models as m
from ..config import get_plans, get_settings, razorpay_plan_id
from ..db import get_db
from ..security import Ctx, check_signature, org_ctx, sign
from ..storage import get_storage
from .schemas import Checkout, ExportIn, SavedIn, Verify

router = APIRouter(tags=["exports and billing"])
MIME = {"xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "csv": "text/csv",
        "line_items_csv": "text/csv", "json": "application/json", "zip": "application/zip"}


def _link(record: m.ExportRecord) -> str:
    return f"/api/downloads/{record.id}?sig={sign(record.id, get_settings().link_ttl_seconds)}"


@router.post("/orgs/{org_id}/exports", status_code=201)
def create_export(body: ExportIn, ctx: Ctx = Depends(org_ctx)):
    ctx.require("reviewer")
    docs = [ctx.get(m.Document, i) for i in dict.fromkeys(body.document_ids)]
    if not body.include_unapproved:
        docs = [d for d in docs if d.status == "approved"]
    docs = [d for d in docs if d.status in ("approved", "needs_review")]
    if not docs:
        raise HTTPException(422, "None of the selected documents are approved yet")
    limit = ctx.plan["xlsx_max_documents"]
    if body.format in ("xlsx", "zip") and limit and len(docs) > limit:
        raise HTTPException(402, f"Your plan allows Excel export of up to {limit} documents. Use CSV or upgrade.")
    storage = get_storage()
    content = exports.build(body.format, docs, body.columns, lambda d: storage.get(d.storage_key))
    ext = "csv" if "csv" in body.format else body.format
    record = m.ExportRecord(id=m.uid(), org_id=ctx.org.id, workspace_id=docs[0].workspace_id, user_id=ctx.user.id,
                            format=body.format, document_count=len(docs),
                            filename=f"automated-{body.format}-{m.now():%Y%m%d-%H%M%S}.{ext}", storage_key="")
    record.storage_key = f"{ctx.org.id}/exports/{record.id}.{ext}"
    storage.put(record.storage_key, content)
    ctx.db.add(record)
    ctx.audit("export.create", record.id, format=body.format, documents=len(docs))
    ctx.db.commit()
    return {"id": record.id, "document_count": len(docs), "skipped": len(body.document_ids) - len(docs),
            "url": _link(record), "filename": record.filename}


@router.get("/orgs/{org_id}/exports")
def list_exports(ctx: Ctx = Depends(org_ctx)):
    ctx.require("reviewer")
    rows = ctx.db.scalars(select(m.ExportRecord).where(m.ExportRecord.org_id == ctx.org.id)
                          .order_by(m.ExportRecord.created_at.desc()).limit(50))
    return [{"id": r.id, "filename": r.filename, "format": r.format, "document_count": r.document_count,
             "created_at": r.created_at, "url": _link(r)} for r in rows]


@router.get("/downloads/{export_id}")
def download(export_id: str, sig: str = "", db=Depends(get_db)):
    record = db.get(m.ExportRecord, export_id) if check_signature(export_id, sig) else None
    if not record:
        raise HTTPException(403, "Link is invalid or has expired")
    return Response(get_storage().get(record.storage_key), media_type=MIME[record.format],
                    headers={"Content-Disposition": f'attachment; filename="{record.filename}"',
                             "Cache-Control": "no-store"})


@router.get("/orgs/{org_id}/saved")
def list_saved(kind: str, ctx: Ctx = Depends(org_ctx)):
    rows = ctx.db.scalars(select(m.Saved).where(m.Saved.org_id == ctx.org.id, m.Saved.kind == kind))
    return [{"id": s.id, "name": s.name, "data": s.data} for s in rows]


@router.post("/orgs/{org_id}/saved", status_code=201)
def save(body: SavedIn, ctx: Ctx = Depends(org_ctx)):
    ctx.require("reviewer")
    if len(json.dumps(body.data)) > 5000:
        raise HTTPException(422, "Too large")
    row = m.Saved(org_id=ctx.org.id, kind=body.kind, name=body.name, data=body.data)
    ctx.db.add(row)
    ctx.db.commit()
    return {"id": row.id}


@router.get("/plans")
def plans():
    return {k: {**v, "purchasable": bool(razorpay_plan_id(k) and get_settings().razorpay_key_secret)}
            for k, v in get_plans().items()}


@router.get("/orgs/{org_id}/billing")
def billing_status(ctx: Ctx = Depends(org_ctx)):
    ctx.require("admin")
    subs = ctx.db.scalars(select(m.Subscription).where(m.Subscription.org_id == ctx.org.id)
                          .order_by(m.Subscription.created_at.desc())).all()
    events = ctx.db.scalars(select(m.BillingEvent).where(m.BillingEvent.org_id == ctx.org.id)
                            .order_by(m.BillingEvent.created_at.desc()).limit(50))
    return {"plan": ctx.org.plan, "used": billing.usage(ctx.db, ctx.org.id), "test_mode": True,
            "key_id": get_settings().razorpay_key_id,
            "subscriptions": [{"id": s.provider_id, "plan": s.plan, "status": s.status, "current_end": s.current_end,
                               "cancel_at_period_end": s.cancel_at_period_end} for s in subs],
            "history": [{"at": e.created_at, "event": e.kind, "status": e.status, "amount_paise": e.amount_paise}
                        for e in events]}


@router.post("/orgs/{org_id}/billing/checkout")
def checkout(body: Checkout, ctx: Ctx = Depends(org_ctx)):
    ctx.require("owner")
    ctx.db.get(m.Organisation, ctx.org.id, with_for_update=True)
    sub = billing.create_subscription(ctx.db, ctx.org, body.plan)
    ctx.audit("billing.checkout", sub.provider_id, plan=body.plan)
    ctx.db.commit()
    return {"subscription_id": sub.provider_id, "key_id": get_settings().razorpay_key_id}


@router.post("/orgs/{org_id}/billing/verify")
def verify(body: Verify, ctx: Ctx = Depends(org_ctx)):
    ctx.require("owner")
    sub = billing.verify_checkout(ctx.db, ctx.org, body.razorpay_payment_id, body.razorpay_subscription_id,
                                  body.razorpay_signature)
    ctx.audit("billing.verified", sub.provider_id)
    ctx.db.commit()
    return {"plan": ctx.org.plan, "status": sub.status}


@router.post("/orgs/{org_id}/billing/cancel")
def cancel(ctx: Ctx = Depends(org_ctx)):
    ctx.require("owner")
    sub = billing.cancel(ctx.db, ctx.org)
    ctx.audit("billing.cancel", sub.provider_id)
    ctx.db.commit()
    return {"status": sub.status, "cancel_at_period_end": sub.cancel_at_period_end}


@router.post("/webhooks/razorpay")
async def webhook(request: Request, db=Depends(get_db)):
    body = await request.body()
    if len(body) > 200_000:
        raise HTTPException(413, "Too large")
    try:
        payload = json.loads(body)
    except ValueError:
        raise HTTPException(400, "Invalid JSON") from None
    result = billing.handle_webhook(db, body, request.headers.get("x-razorpay-signature", ""),
                                    request.headers.get("x-razorpay-event-id", ""), payload)
    db.commit()
    return {"result": result}
