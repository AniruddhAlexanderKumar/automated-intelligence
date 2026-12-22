import hashlib
import hmac
import logging
import secrets
import smtplib
import time
from datetime import timedelta
from email.message import EmailMessage

from argon2 import PasswordHasher
from argon2.exceptions import Argon2Error
from fastapi import Depends, Header, HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from . import models as m
from .config import get_plans, get_settings
from .db import get_db

log = logging.getLogger("automated")
hasher = PasswordHasher()
ROLES = {"viewer": 0, "reviewer": 1, "editor": 2, "admin": 3, "owner": 4}


def hash_password(password: str) -> str:
    return hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return hasher.verify(password_hash, password)
    except Argon2Error:
        return False


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def issue_token(db: Session, user_id: str, kind: str, hours: float) -> str:
    raw = secrets.token_urlsafe(32)
    db.add(m.Token(digest=digest(raw), user_id=user_id, kind=kind, expires_at=m.now() + timedelta(hours=hours)))
    return raw


def read_token(db: Session, raw: str, kind: str) -> m.Token | None:
    t = db.get(m.Token, digest(raw))
    return t if t and t.kind == kind and t.expires_at > m.now() else None


def send_email(to: str, subject: str, body: str) -> None:
    s = get_settings()
    if s.email_backend != "smtp":
        log.warning("EMAIL (console backend) to=%s subject=%s\n%s", to, subject, body)
        return
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = s.email_from, to, subject
    msg.set_content(body)
    with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=15) as smtp:
        smtp.starttls()
        if s.smtp_user:
            smtp.login(s.smtp_user, s.smtp_password)
        smtp.send_message(msg)


def rate_limit(db: Session, key: str, limit: int, seconds: int = 60) -> None:
    window = int(time.time() // seconds)
    stmt = insert(m.RateBucket).values(key=key, window=window, count=1)
    stmt = stmt.on_conflict_do_update(
        index_elements=["key", "window"], set_={"count": m.RateBucket.count + 1}
    ).returning(m.RateBucket.count)
    count = db.execute(stmt).scalar_one()
    db.commit()
    if count > limit:
        raise HTTPException(429, "Too many requests. Try again shortly.")


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


class Principal:
    def __init__(self, user: m.User, api_key: m.ApiKey | None = None):
        self.user = user
        self.api_key = api_key


def principal(
    authorization: str = Header(default=""),
    x_api_key: str = Header(default=""),
    db: Session = Depends(get_db),
) -> Principal:
    if x_api_key:
        key = db.scalar(select(m.ApiKey).where(m.ApiKey.digest == digest(x_api_key)))
        if key:
            return Principal(db.get(m.User, key.user_id), key)
    elif authorization.startswith("Bearer "):
        t = read_token(db, authorization[7:], "session")
        if t:
            return Principal(db.get(m.User, t.user_id))
    raise HTTPException(401, "Sign in required")


def current_user(p: Principal = Depends(principal)) -> m.User:
    if p.api_key:
        raise HTTPException(403, "This action requires an interactive sign-in")
    return p.user


class Ctx:
    """Authorised organisation context. Every tenant query must filter by ctx.org.id."""

    def __init__(self, db: Session, user: m.User, org: m.Organisation, role: str, via_api: bool):
        self.db, self.user, self.org, self.role, self.via_api = db, user, org, role, via_api

    @property
    def plan(self) -> dict:
        return get_plans()[self.org.plan]

    def require(self, role: str) -> None:
        if ROLES[self.role] < ROLES[role]:
            raise HTTPException(403, f"Requires {role} role or higher")
        if role != "viewer" and self.role != "owner":
            members = self.db.scalar(select(func.count()).select_from(m.Membership)
                                     .where(m.Membership.org_id == self.org.id))
            if members > self.plan["users"]:  # e.g. after a downgrade
                raise HTTPException(402, "This organisation has more members than its plan allows. "
                                         "Non-owners are read-only until the owner removes members or upgrades.")

    def get(self, model, object_id: str, lock: bool = False):
        q = select(model).where(model.id == object_id, model.org_id == self.org.id)
        if lock:
            q = q.with_for_update()
        obj = self.db.scalar(q)
        if not obj:
            raise HTTPException(404, "Not found")  # never reveal another tenant's ids
        return obj

    def audit(self, action: str, target: str | None = None, **detail) -> None:
        self.db.add(m.Audit(org_id=self.org.id, user_id=self.user.id, action=action, target=target, detail=detail))


def org_ctx(org_id: str, p: Principal = Depends(principal), db: Session = Depends(get_db)) -> Ctx:
    member = db.scalar(select(m.Membership).where(m.Membership.org_id == org_id, m.Membership.user_id == p.user.id))
    if not member or (p.api_key and p.api_key.org_id != org_id):
        raise HTTPException(404, "Not found")
    org = db.get(m.Organisation, org_id)
    ctx = Ctx(db, p.user, org, member.role, bool(p.api_key))
    if p.api_key:
        if ctx.plan["api_access"] == "none":
            raise HTTPException(403, "Your plan does not include API access")
        rate_limit(db, f"api:{org_id}", ctx.plan.get("api_requests_per_minute", 30))
    return ctx


def sign(value: str, ttl: int) -> str:
    exp = int(time.time()) + ttl
    mac = hmac.new(get_settings().secret_key.encode(), f"{value}.{exp}".encode(), hashlib.sha256).hexdigest()
    return f"{exp}.{mac}"


def check_signature(value: str, signature: str) -> bool:
    try:
        exp, mac = signature.split(".", 1)
        expected = hmac.new(get_settings().secret_key.encode(), f"{value}.{int(exp)}".encode(), hashlib.sha256)
        return int(exp) > time.time() and hmac.compare_digest(expected.hexdigest(), mac)
    except ValueError:
        return False
