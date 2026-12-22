from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .. import models as m
from ..config import get_settings
from ..db import get_db
from ..security import (client_ip, current_user, digest, hash_password, issue_token, rate_limit, read_token,
                        send_email, verify_password)
from .schemas import Account, Email, Login, Register, Reset, TokenIn

router = APIRouter(prefix="/auth", tags=["auth"])
DUMMY_HASH = hash_password("timing-equaliser-not-a-real-password")


def _send_link(db: Session, user: m.User, kind: str, hours: int, subject: str) -> None:
    raw = issue_token(db, user.id, kind, hours)
    db.commit()
    send_email(user.email, subject, f"{get_settings().public_url}/?{kind}={raw}")


@router.post("/register", status_code=201)
def register(body: Register, request: Request, db: Session = Depends(get_db)):
    rate_limit(db, f"register:{client_ip(request)}", 10, 60)
    email = body.email.strip().lower()
    required = get_settings().require_email_verification
    existing = db.scalar(select(m.User).where(m.User.email == email))
    if existing:
        if not required:
            raise HTTPException(409, "An account with this email already exists")
        send_email(email, "Account already exists", "Use password reset if you forgot your password.")
        return {"verification_required": True}  # do not reveal which emails are registered
    user = m.User(email=email, name=body.name, password_hash=hash_password(body.password),
                  email_verified_at=None if required else m.now())
    db.add(user)
    db.commit()
    if required:
        _send_link(db, user, "verify", 24, "Verify your Automated account")
    return {"verification_required": required}


@router.post("/verify")
def verify(body: TokenIn, db: Session = Depends(get_db)):
    token = read_token(db, body.token, "verify")
    if not token:
        raise HTTPException(400, "Link is invalid or expired")
    db.get(m.User, token.user_id).email_verified_at = m.now()
    db.delete(token)
    db.commit()
    return {"ok": True}


@router.post("/login")
def login(body: Login, request: Request, db: Session = Depends(get_db)):
    email = body.email.strip().lower()
    rate_limit(db, f"login:{client_ip(request)}", 30, 60)
    rate_limit(db, f"login:{email}", 10, 300)
    user = db.scalar(select(m.User).where(m.User.email == email))
    valid = verify_password(user.password_hash if user else DUMMY_HASH, body.password)
    if not user or not valid:
        raise HTTPException(401, "Incorrect email or password")
    if get_settings().require_email_verification and not user.email_verified_at:
        _send_link(db, user, "verify", 24, "Verify your Automated account")
        raise HTTPException(403, "Verify your email first. A new link has been sent.")
    token = issue_token(db, user.id, "session", get_settings().session_hours)
    for org_id in db.scalars(select(m.Membership.org_id).where(m.Membership.user_id == user.id)):
        db.add(m.Audit(org_id=org_id, user_id=user.id, action="auth.login", target=user.id, detail={}))
    db.commit()
    return {"token": token}


@router.post("/logout")
def logout(authorization: str = Header(default=""), user: m.User = Depends(current_user), db: Session = Depends(get_db)):
    db.execute(delete(m.Token).where(m.Token.digest == digest(authorization[7:])))
    db.commit()
    return {"ok": True}


@router.post("/forgot")
def forgot(body: Email, request: Request, db: Session = Depends(get_db)):
    rate_limit(db, f"forgot:{client_ip(request)}", 5, 300)
    user = db.scalar(select(m.User).where(m.User.email == body.email.strip().lower()))
    if user:
        _send_link(db, user, "reset", 1, "Reset your Automated password")
    return {"ok": True}


@router.post("/reset")
def reset(body: Reset, db: Session = Depends(get_db)):
    token = read_token(db, body.token, "reset")
    if not token:
        raise HTTPException(400, "Link is invalid or expired")
    user = db.get(m.User, token.user_id)
    user.password_hash = hash_password(body.password)
    user.email_verified_at = user.email_verified_at or m.now()
    db.execute(delete(m.Token).where(m.Token.user_id == user.id))  # sign out everywhere
    db.commit()
    return {"ok": True}


@router.patch("/account")
def update_account(body: Account, authorization: str = Header(default=""), user: m.User = Depends(current_user),
                   db: Session = Depends(get_db)):
    user = db.get(m.User, user.id)
    if body.name:
        user.name = body.name
    if body.new_password:
        rate_limit(db, f"password:{user.id}", 5, 300)
        if not verify_password(user.password_hash, body.current_password or ""):
            raise HTTPException(400, "Current password is incorrect")
        user.password_hash = hash_password(body.new_password)
        db.execute(delete(m.Token).where(m.Token.user_id == user.id, m.Token.digest != digest(authorization[7:])))
    db.commit()
    return {"ok": True}
