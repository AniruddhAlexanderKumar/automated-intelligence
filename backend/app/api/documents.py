import hashlib
from datetime import date, timedelta

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile
from sqlalchemy import Numeric, String, case, cast, func, or_, select

from .. import billing, files
from .. import models as m
from ..config import get_settings
from ..extraction.fields import FIELDS
from ..extraction.values import parse_amount
from ..security import Ctx, org_ctx
from ..storage import get_storage
from ..validation import validate
from ..worker import delete_document, note, reindex
from .schemas import Approve, Edit, Ids

router = APIRouter(prefix="/orgs/{org_id}", tags=["documents"])


def summary(d: m.Document) -> dict:
    f = d.fields
    return {"id": d.id, "filename": d.filename, "status": d.status, "doc_type": d.doc_type,
            "supplier": f.get("supplier_name") or f.get("merchant"),
            "number": f.get("invoice_number") or f.get("po_number") or f.get("quote_number") or f.get("delivery_note_number"),
            "date": f.get("invoice_date") or f.get("date") or f.get("po_date") or f.get("quote_date"),
            "total": f.get("total"), "currency": f.get("currency"), "due_date": f.get("due_date"),
            "issues": len(d.issues), "errors": sum(i["severity"] == "error" for i in d.issues), "tags": d.tags,
            "created_at": d.created_at}


@router.post("/documents", status_code=201)
def upload(uploads: list[UploadFile] = File(..., alias="files"), workspace_id: str = Form(...),
           ctx: Ctx = Depends(org_ctx)):
    ctx.require("editor")
    ctx.get(m.Workspace, workspace_id)
    plan, settings = ctx.plan, get_settings()
    if len(uploads) > min(plan["max_batch"], settings.max_batch_files):
        if not plan["bulk_upload"]:
            raise HTTPException(402, "Bulk upload is not included in the Free plan. Upload one file at a time.")
        raise HTTPException(422, f"At most {min(plan['max_batch'], settings.max_batch_files)} files per batch")

    accepted, rejected = [], []
    for item in uploads:  # one bad file never fails the rest
        name = files.clean_name(item.filename)
        data = item.file.read(settings.max_file_mb * 1024 * 1024 + 1)
        try:
            ext, pages = files.inspect(data, name)
            accepted.append((name, data, ext, pages))
        except HTTPException as exc:
            rejected.append({"filename": name, "error": exc.detail})
    if not accepted:
        return {"batch_id": None, "documents": [], "rejected": rejected}

    billing.reserve(ctx.db, ctx.org, len(accepted))
    batch = m.Batch(org_id=ctx.org.id, workspace_id=workspace_id, total=len(accepted))
    ctx.db.add(batch)
    ctx.db.flush()
    storage, created = get_storage(), []
    for name, data, ext, pages in accepted:
        sha = hashlib.sha256(data).hexdigest()
        duplicate = ctx.db.scalar(select(m.Document.id).where(
            m.Document.org_id == ctx.org.id, m.Document.sha256 == sha).limit(1))
        doc_id = m.uid()
        key = f"{ctx.org.id}/{doc_id}.{ext}"
        storage.put(key, data)
        doc = m.Document(id=doc_id, org_id=ctx.org.id, workspace_id=workspace_id, batch_id=batch.id,
                         uploaded_by=ctx.user.id, filename=name, content_type=files.TYPES[ext], size=len(data),
                         sha256=sha, storage_key=key, page_count=pages, duplicate_of=duplicate)
        ctx.db.add(doc)
        ctx.db.flush()
        ctx.db.add(m.Job(org_id=ctx.org.id, document_id=doc.id, batch_id=batch.id, log=[]))
        created.append({"id": doc.id, "filename": name, "duplicate_of": duplicate})
    ctx.audit("documents.upload", batch.id, count=len(created))
    ctx.db.commit()
    return {"batch_id": batch.id, "documents": created, "rejected": rejected}


def filtered(ctx: Ctx, q="", supplier="", doc_type="", status="", tag="", date_from: date | None = None,
             date_to: date | None = None, min_total: float | None = None, max_total: float | None = None,
             workspace_id=""):
    D = m.Document
    query = select(D).where(D.org_id == ctx.org.id)
    supplier_col = func.coalesce(D.fields["supplier_name"].astext, D.fields["merchant"].astext)
    date_col = func.coalesce(D.fields["invoice_date"].astext, D.fields["date"].astext,
                             D.fields["po_date"].astext, D.fields["quote_date"].astext)
    total_col = case((D.fields["total"].astext.op("~")(r"^-?\d+(\.\d+)?$"), cast(D.fields["total"].astext, Numeric)))
    if q:
        query = query.where(or_(D.search_vector.op("@@")(func.websearch_to_tsquery("simple", q)),
                                D.filename.icontains(q, autoescape=True)))
    if supplier:
        query = query.where(supplier_col.icontains(supplier, autoescape=True))
    if doc_type:
        query = query.where(D.doc_type == doc_type)
    if status:
        query = query.where(D.status == status)
    if tag:
        query = query.where(cast(D.tags, String).icontains(f'"{tag}"', autoescape=True))
    if date_from:
        query = query.where(date_col >= date_from.isoformat())
    if date_to:
        query = query.where(date_col <= date_to.isoformat())
    if min_total is not None:
        query = query.where(total_col >= min_total)
    if max_total is not None:
        query = query.where(total_col <= max_total)
    if workspace_id:
        query = query.where(D.workspace_id == workspace_id)
    return query


@router.get("/documents")
def list_documents(ctx: Ctx = Depends(org_ctx), q: str = Query("", max_length=200), supplier: str = "",
                   doc_type: str = "", status: str = "", tag: str = "", date_from: date | None = None,
                   date_to: date | None = None, min_total: float | None = None, max_total: float | None = None,
                   workspace_id: str = "", limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0)):
    query = filtered(ctx, q, supplier, doc_type, status, tag, date_from, date_to, min_total, max_total, workspace_id)
    count = ctx.db.scalar(select(func.count()).select_from(query.subquery()))
    rows = ctx.db.scalars(query.order_by(m.Document.created_at.desc()).limit(limit).offset(offset))
    return {"total": count, "items": [summary(d) for d in rows]}


def detail(ctx: Ctx, d: m.Document) -> dict:
    changes = ctx.db.execute(select(m.Change, m.User.name).join(m.User, m.User.id == m.Change.user_id)
                             .where(m.Change.document_id == d.id).order_by(m.Change.created_at.desc())).all()
    job = ctx.db.scalar(select(m.Job).where(m.Job.document_id == d.id).order_by(m.Job.created_at.desc()))
    return {**summary(d), "version": d.version, "fields": d.fields, "line_items": d.line_items, "meta": d.meta,
            "issues": d.issues, "field_order": FIELDS.get(d.doc_type, []), "page_count": d.page_count,
            "previews": d.meta.get("_previews", 0), "text": d.content_text[:20000], "approved_at": d.approved_at,
            "job_log": job.log if job else [],
            "changes": [{"field": c.field, "old": c.old, "new": c.new, "by": name, "at": c.created_at}
                        for c, name in changes]}


@router.get("/documents/{doc_id}")
def get_document(doc_id: str, ctx: Ctx = Depends(org_ctx)):
    return detail(ctx, ctx.get(m.Document, doc_id))


@router.get("/documents/{doc_id}/pages/{page}")
def page_image(doc_id: str, page: int, ctx: Ctx = Depends(org_ctx)):
    d = ctx.get(m.Document, doc_id)
    if not 0 <= page < d.meta.get("_previews", 0):
        raise HTTPException(404, "No preview")
    return Response(get_storage().get(f"{d.storage_key}.page{page}.png"), media_type="image/png",
                    headers={"Cache-Control": "private, max-age=300"})


@router.get("/documents/{doc_id}/original")
def original(doc_id: str, ctx: Ctx = Depends(org_ctx)):
    d = ctx.get(m.Document, doc_id)
    return Response(get_storage().get(d.storage_key), media_type=d.content_type,
                    headers={"Content-Disposition": f'attachment; filename="document.{d.storage_key.rsplit(".", 1)[-1]}"'})


def _editable(ctx: Ctx, doc_id: str, version: int) -> m.Document:
    d = ctx.get(m.Document, doc_id, lock=True)
    if d.status not in ("needs_review", "approved"):
        raise HTTPException(409, "Document is not ready for review")
    if d.version != version:
        raise HTTPException(409, "Someone else changed this document. Reload and try again.")
    return d


def _canonical(name: str, value: str | None) -> str | None:
    value = (value or "").strip()[:1000] or None
    if value and name in ("subtotal", "tax", "total"):
        number = parse_amount(value)
        if number is None:
            raise HTTPException(422, f"{name} must be a number")
        return f"{number:.2f}"
    return value


@router.patch("/documents/{doc_id}")
def edit(doc_id: str, body: Edit, ctx: Ctx = Depends(org_ctx)):
    ctx.require("reviewer")
    d = _editable(ctx, doc_id, body.version)
    changes: list[tuple[str, str | None, str | None]] = []
    fields, meta = dict(d.fields), dict(d.meta)
    if body.doc_type and body.doc_type != d.doc_type:
        changes.append(("doc_type", d.doc_type, body.doc_type))
        d.doc_type = body.doc_type
        fields = {**{k: None for k in FIELDS[body.doc_type]}, **fields}
    allowed = set(FIELDS[d.doc_type]) | set(fields)
    for name, raw in body.fields.items():
        if name not in allowed:
            raise HTTPException(422, f"Unknown field: {name}")
        value = _canonical(name, raw)
        if value != fields.get(name):
            changes.append((name, fields.get(name), value))
            fields[name] = value
            meta[name] = {"source": "human"}
    if body.line_items is not None:
        items = [i.model_dump() for i in body.line_items]
        if items != d.line_items:
            changes.append(("line_items", str(d.line_items), str(items)))
            d.line_items = items
    if body.tags is not None:
        tags = sorted({t.strip()[:40] for t in body.tags if t.strip()})
        if tags != d.tags:
            changes.append(("tags", ", ".join(d.tags), ", ".join(tags)))
            d.tags = tags
    if changes:
        d.fields, d.meta = fields, meta
        d.version += 1
        if any(c[0] != "tags" for c in changes):
            d.status, d.approved_at, d.approved_by = "needs_review", None, None
        for name, old, new in changes:
            ctx.db.add(m.Change(org_id=ctx.org.id, document_id=d.id, user_id=ctx.user.id, field=name, old=old, new=new))
        d.issues = validate(ctx.db, d, ctx.org.settings.get("validation", {}))
        ctx.audit("document.edit", d.id, fields=[c[0] for c in changes])
        reindex(ctx.db, d)
    ctx.db.commit()
    return detail(ctx, d)


@router.post("/documents/{doc_id}/approve")
def approve(doc_id: str, body: Approve, ctx: Ctx = Depends(org_ctx)):
    ctx.require("reviewer")
    d = _editable(ctx, doc_id, body.version)
    d.issues = validate(ctx.db, d, ctx.org.settings.get("validation", {}))
    errors = [i for i in d.issues if i["severity"] == "error"]
    reason = (body.override_reason or "").strip()
    if errors and not reason:
        ctx.db.commit()
        raise HTTPException(409, "Resolve the errors or give a reason to approve anyway")
    d.status, d.approved_at, d.approved_by = "approved", m.now(), ctx.user.id
    d.version += 1
    ctx.audit("document.approve", d.id, override_reason=reason or None, open_errors=[i["code"] for i in errors])
    ctx.db.commit()
    return detail(ctx, d)


@router.post("/documents/{doc_id}/retry")
def retry(doc_id: str, ctx: Ctx = Depends(org_ctx)):
    ctx.require("editor")
    d = ctx.get(m.Document, doc_id, lock=True)
    if d.status not in ("failed", "cancelled"):
        raise HTTPException(409, "Only failed or cancelled documents can be retried")
    if ctx.db.scalar(select(func.count()).select_from(m.Job).where(m.Job.document_id == d.id)) >= 3:
        raise HTTPException(409, "Retry limit reached for this document")
    d.status = "queued"
    job = m.Job(org_id=ctx.org.id, document_id=d.id, batch_id=d.batch_id, log=[])
    ctx.db.add(job)
    ctx.audit("document.retry", d.id)
    ctx.db.commit()
    return {"ok": True}


@router.post("/documents/delete")
def delete_many(body: Ids, ctx: Ctx = Depends(org_ctx)):
    ctx.require("admin")
    docs = [ctx.get(m.Document, i, lock=True) for i in body.document_ids]
    for d in docs:
        delete_document(ctx.db, d)
        ctx.audit("document.delete", d.id, filename=d.filename)
    ctx.db.commit()
    return {"deleted": len(docs)}


@router.get("/batches")
def batches(ctx: Ctx = Depends(org_ctx)):
    rows = ctx.db.scalars(select(m.Batch).where(m.Batch.org_id == ctx.org.id)
                          .order_by(m.Batch.created_at.desc()).limit(50)).all()
    result = []
    for b in rows:
        docs = ctx.db.scalars(select(m.Document).where(m.Document.batch_id == b.id).order_by(m.Document.filename)).all()
        counts: dict = {}
        for d in docs:
            counts[d.status] = counts.get(d.status, 0) + 1
        logs = {}
        for job in ctx.db.scalars(select(m.Job).where(m.Job.batch_id == b.id).order_by(m.Job.created_at)):
            logs[job.document_id] = job.log
        result.append({"id": b.id, "created_at": b.created_at, "total": b.total, "counts": counts,
                       "cancelled": bool(b.cancelled_at),
                       "documents": [{"id": d.id, "filename": d.filename, "status": d.status,
                                      "log": logs.get(d.id, [])} for d in docs]})
    return result


@router.post("/batches/{batch_id}/cancel")
def cancel_batch(batch_id: str, ctx: Ctx = Depends(org_ctx)):
    ctx.require("editor")
    batch = ctx.get(m.Batch, batch_id, lock=True)
    batch.cancelled_at = m.now()
    jobs = ctx.db.scalars(select(m.Job).where(m.Job.batch_id == batch.id, m.Job.status.in_(["queued", "running"]))
                          .with_for_update()).all()
    for job in jobs:
        job.status = "cancelled"
        note(job, "Cancelled by user")
        ctx.db.get(m.Document, job.document_id).status = "cancelled"
    ctx.audit("batch.cancel", batch.id, jobs=len(jobs))
    ctx.db.commit()
    return {"cancelled": len(jobs)}


@router.get("/analytics")
def analytics(ctx: Ctx = Depends(org_ctx)):
    D = m.Document
    docs = ctx.db.execute(select(D.id, D.status, D.doc_type, D.fields, D.filename, D.created_at, D.processed_at,
                                 D.approved_at).where(D.org_id == ctx.org.id)).all()
    statuses, volume, value, spend, due = {}, {}, {}, {}, []
    review_seconds = []
    today, soon = date.today().isoformat(), (date.today() + timedelta(days=14)).isoformat()
    for d in docs:
        statuses[d.status] = statuses.get(d.status, 0) + 1
        month = d.created_at.strftime("%Y-%m")
        volume[month] = volume.get(month, 0) + 1
        if d.approved_at and d.processed_at:
            review_seconds.append((d.approved_at - d.processed_at).total_seconds())
        total = parse_amount(d.fields.get("total"))
        if d.doc_type != "invoice" or d.status != "approved" or total is None:
            continue  # money figures use approved invoices only
        currency = d.fields.get("currency") or "Unspecified"
        value[currency] = value.get(currency, 0) + total
        key = (d.fields.get("supplier_name") or "Unknown", currency)
        spend[key] = spend.get(key, 0) + total
        if (when := d.fields.get("due_date")) and today <= when <= soon:
            due.append({"id": d.id, "filename": d.filename, "supplier": key[0], "due_date": when,
                        "total": str(total), "currency": currency})
    errors = ctx.db.execute(select(m.Change.field, func.count()).where(m.Change.org_id == ctx.org.id,
                            m.Change.field != "tags").group_by(m.Change.field)
                            .order_by(func.count().desc()).limit(8)).all()
    jobs = dict(ctx.db.execute(select(m.Job.status, func.count()).where(m.Job.org_id == ctx.org.id)
                               .group_by(m.Job.status)).all())
    exports = ctx.db.scalars(select(m.ExportRecord).where(m.ExportRecord.org_id == ctx.org.id)
                             .order_by(m.ExportRecord.created_at.desc()).limit(5))
    recent = ctx.db.scalars(select(D).where(D.org_id == ctx.org.id).order_by(D.created_at.desc()).limit(6))
    return {
        "statuses": statuses, "jobs": jobs, "monthly_volume": dict(sorted(volume.items())[-12:]),
        "usage": {"used": billing.usage(ctx.db, ctx.org.id), "limit": ctx.plan["documents_per_month"]},
        "invoice_value": {k: f"{v:.2f}" for k, v in value.items()},
        "spend_by_supplier": [{"supplier": s, "currency": c, "total": f"{v:.2f}"}
                              for (s, c), v in sorted(spend.items(), key=lambda kv: -kv[1])[:10]],
        "due_soon": sorted(due, key=lambda x: x["due_date"]),
        "common_corrections": [{"field": f, "count": n} for f, n in errors],
        "failure_rate": round(statuses.get("failed", 0) / len(docs), 3) if docs else None,
        "corrected_documents": ctx.db.scalar(select(func.count(func.distinct(m.Change.document_id))).where(
            m.Change.org_id == ctx.org.id, m.Change.field != "tags")),
        "average_review_seconds": round(sum(review_seconds) / len(review_seconds)) if review_seconds else None,
        "recent_uploads": [summary(d) for d in recent],
        "recent_exports": [{"id": e.id, "filename": e.filename, "created_at": e.created_at} for e in exports],
    }
