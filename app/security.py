"""JWT auth + RBAC. The token proves identity; roles and scopes are always re-read from the user store."""
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, Header, HTTPException

from app.config import get_settings
from app.models import User
from app.storage.sqlite_repo import get_repo

ALG = "HS256"


def create_token(user: User, hours: int = 8) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode({"sub": user.user_id, "role": user.role, "iat": now, "exp": now + timedelta(hours=hours)},
                      get_settings().jwt_secret, algorithm=ALG)


def decode(token: str) -> User:
    try:
        claims = jwt.decode(token, get_settings().jwt_secret, algorithms=[ALG])
    except jwt.PyJWTError as e:
        raise HTTPException(401, f"invalid token: {e}")
    user = get_repo().get_user(claims["sub"])
    if not user:
        raise HTTPException(401, "unknown user")
    return user


def current_user(authorization: str = Header(default="")) -> User:
    if not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "missing bearer token")
    return decode(authorization.split(" ", 1)[1])


def require(*roles: str):
    def dep(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            get_repo().audit(user.user_id, "forbidden", {"required": list(roles), "role": user.role})
            raise HTTPException(403, f"role '{user.role}' is not allowed; needs one of {list(roles)}")
        return user
    return dep
