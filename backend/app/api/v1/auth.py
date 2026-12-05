from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.realtime import auth_rate_limiter
from app.core.security import (
    create_access_token,
    get_current_user,
    get_user_membership,
    hash_password,
    record_audit_log,
    verify_password,
)
from app.db.session import get_db
from app.models import EmergencyTeam, User
from app.schemas.phase10 import (
    ChangePasswordRequest,
    LoginRequest,
    RegisterCitizenRequest,
    TokenResponse,
    UpdateProfileRequest,
    UserOut,
)

router = APIRouter(prefix="/auth", tags=["phase10-auth"])


def user_to_out(db: Session, user: User) -> UserOut:
    mem = get_user_membership(db, user.id)
    team = db.get(EmergencyTeam, mem.team_id) if mem else None
    return UserOut(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        is_active=bool(user.is_active),
        assigned_region=user.assigned_region,
        preferred_region=user.preferred_region,
        preferred_language=user.preferred_language or "en",
        phone=user.phone,
        team_id=team.id if team else None,
        team_code=team.team_code if team else None,
        team_name=team.name if team else None,
        is_leader=bool(mem.is_leader) if mem else False,
        created_at=user.created_at,
        last_login_at=user.last_login_at,
    )


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register_citizen(
    req: RegisterCitizenRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> TokenResponse:
    client_host = request.client.host if request.client else "local"
    if not auth_rate_limiter.allow(f"reg:{client_host}"):
        raise HTTPException(status_code=429, detail="Too many registration requests; wait 1 min.")
    email_norm = req.email.strip().lower()
    if "@" not in email_norm:
        raise HTTPException(status_code=422, detail="Valid email address required")
    existing = db.execute(select(User).where(User.email == email_norm)).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(status_code=409, detail="An account with this email already exists")

    # Public registration is strictly CITIZEN only
    user = User(
        email=email_norm,
        full_name=req.full_name.strip(),
        password_hash=hash_password(req.password),
        role="CITIZEN",
        is_active=True,
        preferred_region=req.preferred_region,
        phone=req.phone,
        last_login_at=datetime.now(UTC),
    )
    db.add(user)
    db.flush()
    record_audit_log(
        db,
        user=user,
        action="CITIZEN_REGISTER",
        resource_type="user",
        resource_id=str(user.id),
        new_state={"role": "CITIZEN"},
    )
    db.commit()
    db.refresh(user)
    token = create_access_token(user_id=user.id, role=user.role, email=user.email)
    return TokenResponse(access_token=token, user=user_to_out(db, user))


@router.post("/login", response_model=TokenResponse)
def login(
    req: LoginRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> TokenResponse:
    client_host = request.client.host if request.client else "local"
    if not auth_rate_limiter.allow(f"login:{client_host}"):
        raise HTTPException(status_code=429, detail="Too many login attempts; wait 1 min.")
    email_norm = req.email.strip().lower()
    user = db.execute(select(User).where(User.email == email_norm)).scalar_one_or_none()
    if user is None or not verify_password(req.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account has been deactivated by an administrator",
        )
    user.last_login_at = datetime.now(UTC)
    record_audit_log(
        db,
        user=user,
        action="LOGIN",
        resource_type="session",
        resource_id=str(user.id),
        details={"role": user.role},
    )
    db.commit()
    db.refresh(user)
    token = create_access_token(user_id=user.id, role=user.role, email=user.email)
    return TokenResponse(access_token=token, user=user_to_out(db, user))


@router.post("/logout")
def logout(
    user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict[str, str]:
    record_audit_log(
        db, user=user, action="LOGOUT", resource_type="session", resource_id=str(user.id)
    )
    db.commit()
    return {"status": "logged_out"}


@router.get("/me", response_model=UserOut)
def get_me(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> UserOut:
    return user_to_out(db, user)


@router.patch("/me", response_model=UserOut)
def update_me(
    req: UpdateProfileRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserOut:
    if req.full_name is not None:
        user.full_name = req.full_name.strip()
    if req.preferred_region is not None:
        user.preferred_region = req.preferred_region
    if req.preferred_language is not None:
        user.preferred_language = req.preferred_language
    if req.phone is not None:
        user.phone = req.phone
    record_audit_log(
        db,
        user=user,
        action="PROFILE_UPDATE",
        resource_type="user",
        resource_id=str(user.id),
    )
    db.commit()
    db.refresh(user)
    return user_to_out(db, user)


@router.post("/change-password")
def change_password(
    req: ChangePasswordRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    if not verify_password(req.current_password, user.password_hash):
        raise HTTPException(status_code=400, detail="Current password is incorrect")
    user.password_hash = hash_password(req.new_password)
    record_audit_log(
        db,
        user=user,
        action="PASSWORD_CHANGE",
        resource_type="user",
        resource_id=str(user.id),
    )
    db.commit()
    return {"status": "password_updated"}
