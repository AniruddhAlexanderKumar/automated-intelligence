import secrets
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import models as m
from ..config import get_settings
from ..db import get_db
from ..security import Ctx, current_user, digest, org_ctx, send_email
from ..worker import delete_document
from .schemas import Invite, Name, OrgSettings, Role, TokenIn

router = APIRouter(tags=["organisations"])


@router.get("/me")
def me(user: m.User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.execute(select(m.Organisation, m.Membership.role).join(
        m.Membership, m.Membership.org_id == m.Organisation.id).where(m.Membership.user_id == user.id)
        .order_by(m.Organisation.created_at)).all()
    orgs = []
    for org, role in rows:
        spaces = db.scalars(select(m.Workspace).where(m.Workspace.org_id == org.id).order_by(m.Workspace.created_at))
        orgs.append({"id": org.id, "name": org.name, "plan": org.plan, "role": role, "settings": org.settings,
                     "workspaces": [{"id": w.id, "name": w.name} for w in spaces]})
    return {"id": user.id, "email": user.email, "name": user.name, "organisations": orgs}


@router.post("/orgs", status_code=201)
def create_org(body: Name, user: m.User = Depends(current_user), db: Session = Depends(get_db)):
    owned = db.scalar(select(func.count()).select_from(m.Membership)
                      .where(m.Membership.user_id == user.id, m.Membership.role == "owner"))
    if owned >= 3:  # limits free-quota farming
        raise HTTPException(409, "You can own at most 3 organisations")
    org = m.Organisation(name=body.name, plan="free", settings={})
    db.add(org)
    db.flush()
    space = m.Workspace(org_id=org.id, name="Main")
    db.add_all([space, m.Membership(org_id=org.id, user_id=user.id, role="owner")])
    db.add(m.Audit(org_id=org.id, user_id=user.id, action="org.create", target=org.id, detail={}))
    db.commit()
    return {"id": org.id, "workspace_id": space.id}


@router.post("/orgs/{org_id}/workspaces", status_code=201)
def create_workspace(body: Name, ctx: Ctx = Depends(org_ctx)):
    ctx.require("admin")
    space = m.Workspace(org_id=ctx.org.id, name=body.name)
    ctx.db.add(space)
    ctx.db.flush()
    ctx.audit("workspace.create", space.id)
    ctx.db.commit()
    return {"id": space.id, "name": space.name}


@router.put("/orgs/{org_id}/settings")
def update_settings(body: OrgSettings, ctx: Ctx = Depends(org_ctx)):
    ctx.require("admin")
    ctx.org.settings = {"retention_days": body.retention_days, "validation": {
        "amount_tolerance": body.amount_tolerance, "disabled_checks": body.disabled_checks}}
    ctx.audit("org.settings", ctx.org.id, **ctx.org.settings)
    ctx.db.commit()
    return ctx.org.settings


@router.get("/orgs/{org_id}/team")
def team(ctx: Ctx = Depends(org_ctx)):
    rows = ctx.db.execute(select(m.Membership, m.User).join(m.User, m.User.id == m.Membership.user_id)
                          .where(m.Membership.org_id == ctx.org.id)).all()
    pending = ctx.db.scalars(select(m.Invitation).where(
        m.Invitation.org_id == ctx.org.id, m.Invitation.accepted_at.is_(None), m.Invitation.expires_at > m.now()))
    return {"members": [{"id": mem.id, "name": u.name, "email": u.email, "role": mem.role} for mem, u in rows],
            "invitations": [{"id": i.id, "email": i.email, "role": i.role} for i in pending],
            "seats": ctx.plan["users"]}


def _seats(db: Session, org_id: str, pending: bool) -> int:
    used = db.scalar(select(func.count()).select_from(m.Membership).where(m.Membership.org_id == org_id))
    if pending:
        used += db.scalar(select(func.count()).select_from(m.Invitation).where(
            m.Invitation.org_id == org_id, m.Invitation.accepted_at.is_(None), m.Invitation.expires_at > m.now()))
    return used


@router.post("/orgs/{org_id}/invitations", status_code=201)
def invite(body: Invite, ctx: Ctx = Depends(org_ctx)):
    ctx.require("admin")
    ctx.db.get(m.Organisation, ctx.org.id, with_for_update=True)
    if _seats(ctx.db, ctx.org.id, True) >= ctx.plan["users"]:
        raise HTTPException(402, f"Your plan includes {ctx.plan['users']} user(s). Upgrade to invite more.")
    raw = secrets.token_urlsafe(32)
    email = body.email.strip().lower()
    ctx.db.add(m.Invitation(org_id=ctx.org.id, email=email, role=body.role, digest=digest(raw),
                            expires_at=m.now() + timedelta(days=7)))
    ctx.audit("team.invite", email, role=body.role)
    ctx.db.commit()
    link = f"{get_settings().public_url}/?invite={raw}"
    send_email(email, f"Join {ctx.org.name} on Automated", link)
    return {"link": link}  # shown to the admin so it can be shared if email is not configured


@router.post("/invitations/accept")
def accept(body: TokenIn, user: m.User = Depends(current_user), db: Session = Depends(get_db)):
    inv = db.scalar(select(m.Invitation).where(m.Invitation.digest == digest(body.token)).with_for_update())
    if not inv or inv.accepted_at or inv.expires_at < m.now() or inv.email != user.email:
        raise HTTPException(400, "Invitation is invalid, expired or for a different email")
    org = db.get(m.Organisation, inv.org_id, with_for_update=True)
    from ..config import get_plans
    if _seats(db, org.id, False) >= get_plans()[org.plan]["users"]:
        raise HTTPException(402, "This organisation has no free seats")
    if not db.scalar(select(m.Membership).where(m.Membership.org_id == org.id, m.Membership.user_id == user.id)):
        db.add(m.Membership(org_id=org.id, user_id=user.id, role=inv.role))
    inv.accepted_at = m.now()
    db.add(m.Audit(org_id=org.id, user_id=user.id, action="team.join", target=user.id, detail={}))
    db.commit()
    return {"org_id": org.id}


@router.patch("/orgs/{org_id}/members/{member_id}")
def change_role(member_id: str, body: Role, ctx: Ctx = Depends(org_ctx)):
    ctx.require("owner")
    member = ctx.get(m.Membership, member_id)
    if member.user_id == ctx.user.id:
        raise HTTPException(409, "You cannot change your own role")
    member.role = body.role
    ctx.audit("team.role", member.user_id, role=body.role)
    ctx.db.commit()
    return {"ok": True}


@router.delete("/orgs/{org_id}/members/{member_id}")
def remove_member(member_id: str, ctx: Ctx = Depends(org_ctx)):
    ctx.require("admin")
    member = ctx.get(m.Membership, member_id)
    if member.role == "owner":
        raise HTTPException(409, "An owner cannot be removed")
    ctx.audit("team.remove", member.user_id)
    for key in ctx.db.scalars(select(m.ApiKey).where(m.ApiKey.org_id == ctx.org.id, m.ApiKey.user_id == member.user_id)):
        ctx.db.delete(key)
    ctx.db.delete(member)
    ctx.db.commit()
    return {"ok": True}


@router.get("/orgs/{org_id}/audit")
def audit_log(ctx: Ctx = Depends(org_ctx)):
    ctx.require("admin")
    rows = ctx.db.scalars(select(m.Audit).where(m.Audit.org_id == ctx.org.id)
                          .order_by(m.Audit.created_at.desc()).limit(200))
    return [{"at": a.created_at, "user_id": a.user_id, "action": a.action, "target": a.target, "detail": a.detail}
            for a in rows]


@router.get("/orgs/{org_id}/api-keys")
def list_keys(ctx: Ctx = Depends(org_ctx)):
    ctx.require("admin")
    keys = ctx.db.scalars(select(m.ApiKey).where(m.ApiKey.org_id == ctx.org.id))
    return [{"id": k.id, "name": k.name, "created_at": k.created_at} for k in keys]


@router.post("/orgs/{org_id}/api-keys", status_code=201)
def create_key(body: Name, ctx: Ctx = Depends(org_ctx)):
    ctx.require("admin")
    if ctx.plan["api_access"] == "none" or ctx.via_api:
        raise HTTPException(403, "API keys require the Professional or Business plan")
    raw = "ak_" + secrets.token_urlsafe(32)
    key = m.ApiKey(org_id=ctx.org.id, user_id=ctx.user.id, name=body.name[:100], digest=digest(raw))
    ctx.db.add(key)
    ctx.audit("apikey.create", body.name[:60])
    ctx.db.commit()
    return {"key": raw}


@router.delete("/orgs/{org_id}/api-keys/{key_id}")
def delete_key(key_id: str, ctx: Ctx = Depends(org_ctx)):
    ctx.require("admin")
    ctx.db.delete(ctx.get(m.ApiKey, key_id))
    ctx.audit("apikey.delete", key_id)
    ctx.db.commit()
    return {"ok": True}


@router.delete("/orgs/{org_id}")
def delete_org(ctx: Ctx = Depends(org_ctx)):
    """Right-to-erasure: removes stored files and all database rows."""
    ctx.require("owner")
    if ctx.via_api:
        raise HTTPException(403, "This action requires an interactive sign-in")
    if ctx.db.scalar(select(m.Subscription).where(m.Subscription.org_id == ctx.org.id,
                                                  m.Subscription.status.in_(["active", "pending", "authenticated"]))):
        raise HTTPException(409, "Cancel the subscription first")
    from ..storage import get_storage
    for doc in ctx.db.scalars(select(m.Document).where(m.Document.org_id == ctx.org.id)).all():
        delete_document(ctx.db, doc)
    for record in ctx.db.scalars(select(m.ExportRecord).where(m.ExportRecord.org_id == ctx.org.id)).all():
        get_storage().delete(record.storage_key)
    ctx.db.delete(ctx.org)
    ctx.db.commit()
    return {"ok": True}
