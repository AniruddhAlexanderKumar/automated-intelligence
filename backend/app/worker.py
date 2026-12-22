"""Background worker: Postgres-backed queue (FOR UPDATE SKIP LOCKED)."""
import logging
import tempfile
import time
from datetime import timedelta
from pathlib import Path

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from . import models as m
from .config import get_settings
from .db import new_session
from .extraction.fields import extract
from .extraction.sandbox import ExtractionError, Sandbox
from .storage import get_storage
from .validation import validate

log = logging.getLogger("automated.worker")


def note(job: m.Job, message: str) -> None:
    job.log = [*job.log, {"at": m.now().isoformat(), "message": message}][-30:]


def reindex(db: Session, doc: m.Document) -> None:
    values = " ".join(str(v) for v in doc.fields.values() if v)
    items = " ".join(i.get("description") or "" for i in doc.line_items)
    text = f"{doc.filename} {values} {items} {' '.join(doc.tags)} {doc.content_text}"
    db.flush()
    db.execute(update(m.Document).where(m.Document.id == doc.id)
               .values(search_vector=func.to_tsvector("simple", text[:200_000])))


def recover_stale(db: Session) -> int:
    """Jobs left 'running' by a dead worker are retried or failed."""
    cutoff = m.now() - timedelta(seconds=get_settings().job_timeout_seconds * 2)
    stale = db.scalars(select(m.Job).where(m.Job.status == "running", m.Job.locked_at < cutoff)
                       .with_for_update(skip_locked=True)).all()
    for job in stale:
        doc = db.get(m.Document, job.document_id)
        final = job.attempts >= get_settings().job_max_attempts
        job.status = "failed" if final else "queued"
        doc.status = "failed" if final else "queued"
        note(job, "Recovered after the worker stopped unexpectedly")
    db.commit()
    return len(stale)


def claim(db: Session) -> str | None:
    job = db.scalar(select(m.Job).where(m.Job.status == "queued", m.Job.run_after <= m.now())
                    .order_by(m.Job.created_at).limit(1).with_for_update(skip_locked=True))
    if not job:
        db.rollback()
        return None
    job.status, job.locked_at, job.attempts = "running", m.now(), job.attempts + 1
    db.get(m.Document, job.document_id).status = "processing"
    note(job, f"Attempt {job.attempts} started")
    db.commit()
    return job.id


def process(db: Session, job_id: str, sandbox: Sandbox) -> None:
    s = get_settings()
    storage = get_storage()
    job = db.get(m.Job, job_id)
    if not job:  # document deleted after the job was claimed
        return
    doc = db.get(m.Document, job.document_id)
    started = time.monotonic()
    try:
        ext = doc.storage_key.rsplit(".", 1)[-1]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / f"input.{ext}"
            path.write_bytes(storage.get(doc.storage_key))
            ir = sandbox.extract(str(path), s.job_timeout_seconds, s.worker_max_rss_mb, s.ocr_render_scale)
        result = extract(ir)
        for n, png in enumerate(ir["previews"]):
            storage.put(f"{doc.storage_key}.page{n}.png", png)
        job = db.scalar(select(m.Job).where(m.Job.id == job_id).with_for_update()
                        .execution_options(populate_existing=True))
        if not job or job.status != "running":  # cancelled while processing
            db.commit()
            return
        doc.doc_type, doc.fields = result["doc_type"], result["fields"]
        doc.line_items = result["line_items"]
        doc.meta = {**result["meta"], "_engine": ir["engine"], "_previews": len(ir["previews"])}
        doc.content_text = result["text"].replace("\x00", "")
        doc.status, doc.processed_at = "needs_review", m.now()
        org = db.get(m.Organisation, doc.org_id)
        doc.issues = validate(db, doc, org.settings.get("validation", {}))
        job.status = "done"
        note(job, f"Extracted {sum(1 for v in doc.fields.values() if v)} fields, {len(doc.line_items)} line items")
        reindex(db, doc)
    except Exception as exc:
        db.rollback()
        job = db.scalar(select(m.Job).where(m.Job.id == job_id).with_for_update()
                        .execution_options(populate_existing=True))
        if not job or job.status != "running":  # cancelled or deleted: do not resurrect it
            db.commit()
            return
        doc = db.get(m.Document, job.document_id)
        retryable = not isinstance(exc, ExtractionError) or exc.retryable
        final = not retryable or job.attempts >= s.job_max_attempts
        job.status = "failed" if final else "queued"
        job.run_after = m.now() + timedelta(seconds=10 * 2 ** job.attempts)
        doc.status = "failed" if final else "queued"
        message = str(exc) if isinstance(exc, ExtractionError) else f"Internal error ({type(exc).__name__})"
        note(job, message)
        log.warning("job %s failed: %s", job_id, message, exc_info=not isinstance(exc, ExtractionError))
    job.finished_at = m.now()
    job.duration_ms = int((time.monotonic() - started) * 1000)
    db.commit()


def delete_document(db: Session, doc: m.Document) -> None:
    storage = get_storage()
    for n in range(doc.meta.get("_previews", 0)):
        storage.delete(f"{doc.storage_key}.page{n}.png")
    storage.delete(doc.storage_key)
    db.execute(delete(m.Document).where(m.Document.id == doc.id))


def housekeeping(db: Session) -> None:
    """Retention purge and expiry of short-lived rows."""
    for org in db.scalars(select(m.Organisation)).all():
        days = org.settings.get("retention_days")
        if days:
            old = db.scalars(select(m.Document).where(
                m.Document.org_id == org.id, m.Document.created_at < m.now() - timedelta(days=days),
                m.Document.status != "processing")).all()
            for doc in old:
                delete_document(db, doc)
            exports = db.scalars(select(m.ExportRecord).where(
                m.ExportRecord.org_id == org.id, m.ExportRecord.created_at < m.now() - timedelta(days=days))).all()
            for record in exports:
                get_storage().delete(record.storage_key)
                db.delete(record)
    db.execute(delete(m.Token).where(m.Token.expires_at < m.now()))
    db.execute(delete(m.RateBucket).where(m.RateBucket.window < int(time.time() // 60) - 1440))
    db.commit()


def run_once(sandbox: Sandbox) -> bool:
    with new_session() as db:
        job_id = claim(db)
        if not job_id:
            return False
        process(db, job_id, sandbox)
        return True


def main() -> None:
    """One job at a time. Scale by running more worker containers."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    sandbox, last = Sandbox(), 0.0
    log.info("worker started")
    while True:
        try:
            if time.monotonic() - last > 300:
                with new_session() as db:
                    recover_stale(db)
                    housekeeping(db)
                last = time.monotonic()
            if not run_once(sandbox):
                time.sleep(1)
        except Exception:
            log.exception("worker loop error")
            time.sleep(5)


if __name__ == "__main__":
    main()
