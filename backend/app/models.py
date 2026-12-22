import uuid
from datetime import UTC, datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base


def uid() -> str:
    return uuid.uuid4().hex


def now() -> datetime:
    return datetime.now(UTC)


def pk() -> Mapped[str]:
    return mapped_column(String(32), primary_key=True, default=uid)


def fk(target: str, **kw):
    return mapped_column(ForeignKey(target, ondelete="CASCADE"), index=True, **kw)


def ts(**kw):
    return mapped_column(DateTime(timezone=True), **kw)


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = pk()
    email: Mapped[str] = mapped_column(String(320), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    password_hash: Mapped[str] = mapped_column(String(300))
    email_verified_at: Mapped[datetime | None] = ts()
    created_at: Mapped[datetime] = ts(default=now)


class Token(Base):
    """Session, verification and reset tokens. Only SHA-256 digests are stored."""
    __tablename__ = "tokens"
    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = fk("users.id")
    kind: Mapped[str] = mapped_column(String(20))
    expires_at: Mapped[datetime] = ts()


class Organisation(Base):
    __tablename__ = "organisations"
    id: Mapped[str] = pk()
    name: Mapped[str] = mapped_column(String(200))
    plan: Mapped[str] = mapped_column(String(30), default="free")
    settings: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = ts(default=now)


class Workspace(Base):
    __tablename__ = "workspaces"
    id: Mapped[str] = pk()
    org_id: Mapped[str] = fk("organisations.id")
    name: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = ts(default=now)


class Membership(Base):
    __tablename__ = "memberships"
    __table_args__ = (UniqueConstraint("org_id", "user_id"),)
    id: Mapped[str] = pk()
    org_id: Mapped[str] = fk("organisations.id")
    user_id: Mapped[str] = fk("users.id")
    role: Mapped[str] = mapped_column(String(20))


class Invitation(Base):
    __tablename__ = "invitations"
    id: Mapped[str] = pk()
    org_id: Mapped[str] = fk("organisations.id")
    email: Mapped[str] = mapped_column(String(320))
    role: Mapped[str] = mapped_column(String(20))
    digest: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = ts()
    accepted_at: Mapped[datetime | None] = ts()


class ApiKey(Base):
    __tablename__ = "api_keys"
    id: Mapped[str] = pk()
    org_id: Mapped[str] = fk("organisations.id")
    user_id: Mapped[str] = fk("users.id")
    name: Mapped[str] = mapped_column(String(100))
    digest: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = ts(default=now)


class Batch(Base):
    __tablename__ = "batches"
    id: Mapped[str] = pk()
    org_id: Mapped[str] = fk("organisations.id")
    workspace_id: Mapped[str] = fk("workspaces.id")
    total: Mapped[int] = mapped_column(Integer, default=0)
    cancelled_at: Mapped[datetime | None] = ts()
    created_at: Mapped[datetime] = ts(default=now)


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        Index("ix_documents_search", "search_vector", postgresql_using="gin"),
        Index("ix_documents_org_created", "org_id", "created_at"),
    )
    id: Mapped[str] = pk()
    org_id: Mapped[str] = fk("organisations.id")
    workspace_id: Mapped[str] = fk("workspaces.id")
    batch_id: Mapped[str | None] = fk("batches.id", nullable=True)
    uploaded_by: Mapped[str] = mapped_column(String(32))
    filename: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(100))
    size: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    storage_key: Mapped[str] = mapped_column(String(200))
    page_count: Mapped[int] = mapped_column(Integer, default=1)
    # queued | processing | needs_review | approved | failed | cancelled
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)
    doc_type: Mapped[str] = mapped_column(String(30), default="unknown")
    duplicate_of: Mapped[str | None] = mapped_column(String(32))
    fields: Mapped[dict] = mapped_column(JSONB, default=dict)
    line_items: Mapped[list] = mapped_column(JSONB, default=list)
    meta: Mapped[dict] = mapped_column(JSONB, default=dict)  # per-field provenance, OCR info
    issues: Mapped[list] = mapped_column(JSONB, default=list)
    tags: Mapped[list] = mapped_column(JSONB, default=list)
    content_text: Mapped[str] = mapped_column(Text, default="")
    search_vector = mapped_column(TSVECTOR)
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = ts(default=now)
    processed_at: Mapped[datetime | None] = ts()
    approved_at: Mapped[datetime | None] = ts()
    approved_by: Mapped[str | None] = mapped_column(String(32))


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (Index("ix_jobs_claim", "status", "run_after"),)
    id: Mapped[str] = pk()
    org_id: Mapped[str] = fk("organisations.id")
    document_id: Mapped[str] = fk("documents.id")
    batch_id: Mapped[str | None] = fk("batches.id", nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="queued")  # queued|running|done|failed|cancelled
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    run_after: Mapped[datetime] = ts(default=now)
    locked_at: Mapped[datetime | None] = ts()
    finished_at: Mapped[datetime | None] = ts()
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    log: Mapped[list] = mapped_column(JSONB, default=list)
    created_at: Mapped[datetime] = ts(default=now)


class Change(Base):
    __tablename__ = "changes"
    id: Mapped[str] = pk()
    org_id: Mapped[str] = fk("organisations.id")
    document_id: Mapped[str] = fk("documents.id")
    user_id: Mapped[str] = mapped_column(String(32))
    field: Mapped[str] = mapped_column(String(100))
    old: Mapped[str | None] = mapped_column(Text)
    new: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = ts(default=now)


class Audit(Base):
    __tablename__ = "audit_log"
    id: Mapped[str] = pk()
    org_id: Mapped[str] = fk("organisations.id")
    user_id: Mapped[str | None] = mapped_column(String(32))
    action: Mapped[str] = mapped_column(String(60))
    target: Mapped[str | None] = mapped_column(String(64))
    detail: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = ts(default=now)


class Usage(Base):
    """Monthly document count. Deleting a document does not refund quota."""
    __tablename__ = "usage"
    org_id: Mapped[str] = mapped_column(ForeignKey("organisations.id", ondelete="CASCADE"), primary_key=True)
    period: Mapped[str] = mapped_column(String(7), primary_key=True)
    documents: Mapped[int] = mapped_column(Integer, default=0)


class ExportRecord(Base):
    __tablename__ = "exports"
    id: Mapped[str] = pk()
    org_id: Mapped[str] = fk("organisations.id")
    workspace_id: Mapped[str] = fk("workspaces.id")
    user_id: Mapped[str] = mapped_column(String(32))
    format: Mapped[str] = mapped_column(String(10))
    filename: Mapped[str] = mapped_column(String(200))
    storage_key: Mapped[str] = mapped_column(String(200))
    document_count: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = ts(default=now)


class Saved(Base):
    """Saved search filters and export templates."""
    __tablename__ = "saved"
    id: Mapped[str] = pk()
    org_id: Mapped[str] = fk("organisations.id")
    kind: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(100))
    data: Mapped[dict] = mapped_column(JSONB)


class Subscription(Base):
    __tablename__ = "subscriptions"
    id: Mapped[str] = pk()
    org_id: Mapped[str] = fk("organisations.id")
    plan: Mapped[str] = mapped_column(String(30))
    provider_id: Mapped[str] = mapped_column(String(100), unique=True)
    status: Mapped[str] = mapped_column(String(30), default="created")
    current_end: Mapped[datetime | None] = ts()
    cancel_at_period_end: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = ts(default=now)


class BillingEvent(Base):
    __tablename__ = "billing_events"
    event_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    org_id: Mapped[str | None] = mapped_column(ForeignKey("organisations.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(60))
    amount_paise: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str | None] = mapped_column(String(30))
    created_at: Mapped[datetime] = ts(default=now)


class RateBucket(Base):
    __tablename__ = "rate_buckets"
    key: Mapped[str] = mapped_column(String(200), primary_key=True)
    window: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    count: Mapped[int] = mapped_column(Integer, default=0)
