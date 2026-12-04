"""CLI utility to create or update OEW Admin / Emergency Team accounts cleanly."""

from __future__ import annotations

import argparse
import os
import sys

from sqlalchemy import select

from app.api.v1.phase9 import _ensure_default_teams
from app.core.security import VALID_ROLES, hash_password
from app.db.session import SessionLocal
from app.models import EmergencyTeam, TeamMember, User


def upsert_user(
    *,
    email: str,
    full_name: str,
    password: str,
    role: str,
    team_code: str | None = None,
    is_leader: bool = False,
) -> User:
    if role not in VALID_ROLES:
        raise ValueError(f"Role must be one of {VALID_ROLES}")
    with SessionLocal() as db:
        _ensure_default_teams(db)
        norm = email.strip().lower()
        user = db.execute(select(User).where(User.email == norm)).scalar_one_or_none()
        if user is None:
            user = User(
                email=norm,
                full_name=full_name,
                password_hash=hash_password(password),
                role=role,
                is_active=True,
            )
            db.add(user)
            db.flush()
        else:
            user.full_name = full_name
            user.password_hash = hash_password(password)
            user.role = role
            user.is_active = True

        if team_code:
            team = db.execute(
                select(EmergencyTeam).where(EmergencyTeam.team_code == team_code)
            ).scalar_one_or_none()
            if team is None:
                raise ValueError(f"Unknown team_code: {team_code}")
            mem = db.execute(
                select(TeamMember).where(TeamMember.user_id == user.id)
            ).scalar_one_or_none()
            if mem is None:
                db.add(TeamMember(user_id=user.id, team_id=team.id, is_leader=is_leader))
            else:
                mem.team_id = team.id
                mem.is_leader = is_leader

        db.commit()
        db.refresh(user)
        return user


def main() -> int:
    parser = argparse.ArgumentParser(description="Create or update an OEW user account.")
    parser.add_argument("--email", required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--role", required=True, choices=list(VALID_ROLES))
    parser.add_argument("--password", default=os.environ.get("OEW_USER_PASSWORD", ""))
    parser.add_argument("--team-code", default=None)
    parser.add_argument("--leader", action="store_true")
    args = parser.parse_args()

    if not args.password or len(args.password) < 8:
        print("Provide --password (>= 8 chars) or OEW_USER_PASSWORD env var.", file=sys.stderr)
        return 1

    u = upsert_user(
        email=args.email,
        full_name=args.name,
        password=args.password,
        role=args.role,
        team_code=args.team_code,
        is_leader=args.leader,
    )
    print(f"Ready: {u.email} ({u.role})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
