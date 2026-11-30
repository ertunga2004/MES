"""Small helpers for local form protection."""

from __future__ import annotations

import secrets

from fastapi import HTTPException, Request, status


def csrf_token(request: Request) -> str:
    token = request.session.get("csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        request.session["csrf_token"] = token
    return str(token)


def validate_csrf(request: Request, submitted: str | None) -> None:
    expected = request.session.get("csrf_token")
    if not expected or not submitted or not secrets.compare_digest(str(expected), submitted):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Form doğrulaması başarısız.")


def require_authenticated(request: Request) -> None:
    if request.session.get("authenticated") is not True:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Oturum açmanız gerekiyor.")


def require_ui_authenticated(request: Request) -> None:
    if request.session.get("authenticated") is not True:
        raise HTTPException(
            status_code=status.HTTP_303_SEE_OTHER,
            headers={"Location": "/login"},
            detail="Oturum açmanız gerekiyor.",
        )



def current_actor(request: Request | None = None) -> str:
    """Return the signed-in user's name for audit records."""
    if request is None:
        return "local-user"
    return str(request.session.get("username") or "local-user")
