"""Local authentication + Google Sign-In (ID token verification) with strict non-escalating registration."""
import json
import os
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth import (
    create_token,
    get_authenticated_user,
    get_current_user,
    hash_password,
    is_gemini_configured,
    revoke_token,
    verify_password,
)
from app.database import get_db
from app.models.tables import User

router = APIRouter(prefix="/auth", tags=["Auth"])

SUPPORT_EMAIL = "support@spareflow.example"
MAX_LOGIN_FAILURES = 5
FAILURE_WINDOW_SECONDS = 300
LOCKOUT_SECONDS = 60
_LOGIN_FAILURES: dict[str, list[float]] = {}
_LOCKOUT_UNTIL: dict[str, float] = {}


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3)
    password: str = Field(..., min_length=1)


import re

class RegisterRequest(BaseModel):
    email: str = Field(..., min_length=3)
    full_name: str = Field(..., min_length=2, max_length=100)
    password: str = Field(..., min_length=1, max_length=128)
    confirm_password: Optional[str] = None


COMMON_PASSWORDS = {
    "password@123", "password123", "password123!", "password@1", "p@ssword123",
    "welcome@123", "admin@123", "qwerty@123", "spareflow@123", "letmein@123",
    "changeme@123", "pass@1234", "abc@12345", "india@123", "test@1234",
    "12345678", "123456789", "qwertyuiop",
}


def validate_registration_password(password: str, full_name: str, email: str) -> Optional[str]:
    if len(password) < 8 or len(password) > 64:
        return "Password must be between 8 and 64 characters."
    if password[0].isspace() or password[-1].isspace():
        return "Password cannot start or end with a space."
    if not any(c.isupper() for c in password):
        return "Password must include at least one uppercase letter."
    if not any(c.islower() for c in password):
        return "Password must include at least one lowercase letter."
    if not any(c.isdigit() for c in password):
        return "Password must include at least one number."
    if not any(not c.isalnum() and not c.isspace() for c in password):
        return "Password must include at least one special character."

    pw_low = password.lower()
    email_local = email.split("@")[0].strip().lower()
    if len(email_local) >= 3 and email_local in pw_low:
        return "Password cannot contain your name or email name."

    name_no_spaces = re.sub(r"\s+", "", full_name.strip().lower())
    if len(name_no_spaces) >= 3 and name_no_spaces in pw_low:
        return "Password cannot contain your name or email name."
    for token in re.split(r"[^a-zA-Z0-9]+", full_name.lower()):
        if len(token) >= 3 and token in pw_low:
            return "Password cannot contain your name or email name."

    if pw_low in COMMON_PASSWORDS:
        return "That password is too common. Please choose a stronger one."
    return None


class GoogleSignInRequest(BaseModel):
    credential: Optional[str] = None


def _user_dict(u: User) -> dict:
    return {
        "id": u.id,
        "email": u.email,
        "full_name": u.full_name,
        "role": u.role,
        "account_status": getattr(u, "account_status", "Approved") or "Approved",
        "is_demo": bool(u.is_demo),
        "can_approve": u.role in {"Store Officer", "Purchase Manager", "Plant Head", "Maintenance Engineer"}
        and (getattr(u, "account_status", "Approved") or "Approved") == "Approved",
    }


def _verify_google_id_token(id_token: str, expected_client_id: str) -> dict:
    """Verify a Google ID token via Google's tokeninfo endpoint."""
    url = "https://oauth2.googleapis.com/tokeninfo?" + urllib.parse.urlencode({"id_token": id_token})
    req = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            info = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError:
        raise HTTPException(status_code=401, detail="Invalid Google sign-in token.")
    except Exception:
        raise HTTPException(status_code=503, detail="Could not reach Google token verification service.")

    if info.get("aud") != expected_client_id:
        raise HTTPException(status_code=401, detail="Google token audience does not match GOOGLE_CLIENT_ID.")
    if info.get("iss") not in ("accounts.google.com", "https://accounts.google.com"):
        raise HTTPException(status_code=401, detail="Invalid Google token issuer.")
    if str(info.get("email_verified", "")).lower() != "true":
        raise HTTPException(status_code=401, detail="Google account email is not verified.")
    try:
        if int(info.get("exp", 0)) < int(time.time()):
            raise HTTPException(status_code=401, detail="Google sign-in token has expired.")
    except (TypeError, ValueError):
        raise HTTPException(status_code=401, detail="Invalid Google token expiration.")
    if not info.get("email"):
        raise HTTPException(status_code=401, detail="Google token did not include an email address.")
    return info


@router.get("/status")
def auth_and_env_status():
    gemini_on = is_gemini_configured()
    google_client_id = os.environ.get("GOOGLE_CLIENT_ID", "").strip()
    google_on = bool(google_client_id)
    return {
        "google_oauth_configured": google_on,
        "google_client_id": google_client_id if google_on else None,
        "google_oauth_message": "Available" if google_on else "Not available in demo",
        "forgot_password_configured": False,
        "forgot_password_message": "Not available in demo",
        "gemini_configured": gemini_on,
        "ai_mode": "gemini" if gemini_on else "local_fallback",
        "support_email": SUPPORT_EMAIL,
    }


@router.post("/login")
def login(req: LoginRequest, db: Session = Depends(get_db)):
    email = req.email.strip().lower()
    now = time.time()
    locked_until = _LOCKOUT_UNTIL.get(email, 0.0)
    if locked_until > now:
        wait_sec = max(1, int(locked_until - now))
        raise HTTPException(
            status_code=429,
            detail=f"Too many failed login attempts. Please wait {wait_sec} seconds before trying again.",
        )

    user = db.query(User).filter(User.email == email).first()
    if not user or not verify_password(req.password, user.password_hash):
        fails = [t for t in _LOGIN_FAILURES.get(email, []) if now - t <= FAILURE_WINDOW_SECONDS]
        fails.append(now)
        _LOGIN_FAILURES[email] = fails
        if len(fails) >= MAX_LOGIN_FAILURES:
            _LOCKOUT_UNTIL[email] = now + LOCKOUT_SECONDS
            _LOGIN_FAILURES[email] = []
            raise HTTPException(
                status_code=429,
                detail=f"Too many failed login attempts. Account temporarily locked for {LOCKOUT_SECONDS} seconds.",
            )
        raise HTTPException(status_code=401, detail="Invalid email or password.")

    _LOGIN_FAILURES.pop(email, None)
    _LOCKOUT_UNTIL.pop(email, None)
    token = create_token(user)
    return {"access_token": token, "token_type": "bearer", "user": _user_dict(user)}


@router.post("/register")
def register(req: RegisterRequest, db: Session = Depends(get_db)):
    """Self-registration ALWAYS assigns non-approver role 'Requester'."""
    email = req.email.strip().lower()
    if "@" not in email:
        raise HTTPException(status_code=400, detail="Please enter a valid email address.")
    if req.confirm_password is not None and req.confirm_password != req.password:
        raise HTTPException(status_code=400, detail="Passwords do not match.")
    pw_err = validate_registration_password(req.password, req.full_name, email)
    if pw_err:
        raise HTTPException(status_code=400, detail=pw_err)
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=409, detail="An account with this email already exists.")
    user = User(
        email=email,
        full_name=req.full_name.strip(),
        password_hash=hash_password(req.password),
        role="Requester",
        account_status="Waiting for Approval",
        is_demo=0,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    token = create_token(user)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": _user_dict(user),
        "note": "Your account is waiting for Admin approval.",
    }


@router.post("/logout")
def logout(authorization: Optional[str] = Header(None), db: Session = Depends(get_db)):
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization.split(" ", 1)[1].strip()
        revoke_token(token, db=db)
    return {"message": "Signed out."}


@router.get("/me")
def me(user: User = Depends(get_authenticated_user)):
    return _user_dict(user)


@router.post("/google")
def google_signin(req: Optional[GoogleSignInRequest] = None, db: Session = Depends(get_db)):
    google_client_id = os.environ.get("GOOGLE_CLIENT_ID", "").strip()
    if not google_client_id:
        raise HTTPException(
            status_code=501,
            detail="Google sign-in is not configured in demo. Set GOOGLE_CLIENT_ID in .env to enable it.",
        )
    credential = (req.credential if req else None) or ""
    if not credential.strip():
        raise HTTPException(status_code=400, detail="Missing Google credential token.")

    info = _verify_google_id_token(credential.strip(), google_client_id)
    email = info["email"].strip().lower()
    full_name = (info.get("name") or email.split("@")[0]).strip()

    user = db.query(User).filter(User.email == email).first()
    if not user:
        # New Google users NEVER receive an approval role
        user = User(
            email=email,
            full_name=full_name,
            password_hash=hash_password(secrets.token_urlsafe(32)),
            role="Requester",
            account_status="Waiting for Approval",
            is_demo=0,
        )
        db.add(user)
        db.commit()
        db.refresh(user)

    token = create_token(user)
    return {"access_token": token, "token_type": "bearer", "user": _user_dict(user)}


@router.post("/forgot-password")
def forgot_password():
    raise HTTPException(
        status_code=501,
        detail="Forgot Password email reset is not configured in demo.",
    )
