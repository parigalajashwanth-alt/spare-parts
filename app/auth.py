"""Local password hashing, HMAC-signed session tokens, and optional env-based Gemini client."""
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import ssl
import threading
import time
import urllib.request
import urllib.error
from typing import Optional

from fastapi import Depends, HTTPException, Header
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.tables import RevokedToken, User

# Secret key from env; random ephemeral secret if unset (no hardcoded prod secret).
_EPHEMERAL_SECRET = secrets.token_hex(32)
TOKEN_TTL_SECONDS = 60 * 60 * 24  # 24 hours
APPROVAL_ROLES = {"Store Officer", "Purchase Manager", "Plant Head", "Maintenance Engineer"}
_REVOKED_TOKENS: dict[str, float] = {}
_REVOKED_LOCK = threading.Lock()


def _get_secret() -> bytes:
    return os.environ.get("SPAREFLOW_SECRET_KEY", _EPHEMERAL_SECRET).encode("utf-8")


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000)
    return f"pbkdf2_sha256$120000${salt}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        alg, iters_s, salt, expected_hex = stored_hash.split("$", 3)
        if alg != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), int(iters_s))
        return hmac.compare_digest(dk.hex(), expected_hex)
    except Exception:
        return False


def create_token(user: User) -> str:
    payload = {
        "sub": user.email,
        "uid": user.id,
        "role": user.role,
        "name": user.full_name,
        "jti": secrets.token_hex(16),
        "exp": int(time.time()) + TOKEN_TTL_SECONDS,
    }
    raw = base64.urlsafe_b64encode(json.dumps(payload).encode("utf-8")).decode("ascii").rstrip("=")
    sig = hmac.new(_get_secret(), raw.encode("ascii"), hashlib.sha256).digest()
    sig_b64 = base64.urlsafe_b64encode(sig).decode("ascii").rstrip("=")
    return f"{raw}.{sig_b64}"


def _is_token_revoked(payload: dict, db: Optional[Session] = None) -> bool:
    jti = payload.get("jti")
    if not jti:
        return False
    now = time.time()
    with _REVOKED_LOCK:
        expired = [k for k, exp in _REVOKED_TOKENS.items() if exp < now]
        for k in expired:
            _REVOKED_TOKENS.pop(k, None)
        if jti in _REVOKED_TOKENS:
            return True
    if db is not None:
        row = db.query(RevokedToken).filter(RevokedToken.jti == jti).first()
        if row is not None:
            return True
    return False


def revoke_token(token: str, db: Optional[Session] = None) -> None:
    payload = decode_token(token, db=db)
    if not payload:
        return
    jti = payload.get("jti")
    exp = float(payload.get("exp", time.time() + TOKEN_TTL_SECONDS))
    if jti:
        with _REVOKED_LOCK:
            _REVOKED_TOKENS[jti] = exp
        if db is not None:
            db.query(RevokedToken).filter(RevokedToken.expires_at < time.time()).delete(synchronize_session=False)
            if not db.query(RevokedToken).filter(RevokedToken.jti == jti).first():
                db.add(RevokedToken(jti=jti, expires_at=exp))
            db.commit()


def decode_token(token: str, db: Optional[Session] = None) -> Optional[dict]:
    try:
        parts = token.split(".")
        if len(parts) != 2:
            return None
        raw, sig_b64 = parts
        expected = hmac.new(_get_secret(), raw.encode("ascii"), hashlib.sha256).digest()
        expected_b64 = base64.urlsafe_b64encode(expected).decode("ascii").rstrip("=")
        if not hmac.compare_digest(sig_b64, expected_b64):
            return None
        padded = raw + "=" * (-len(raw) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded).decode("utf-8"))
        if payload.get("exp", 0) < time.time():
            return None
        if _is_token_revoked(payload, db=db):
            return None
        return payload
    except Exception:
        return None


def get_optional_user(
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db),
) -> Optional[User]:
    if not authorization or not authorization.lower().startswith("bearer "):
        return None
    token = authorization.split(" ", 1)[1].strip()
    payload = decode_token(token, db=db)
    if not payload:
        return None
    return db.query(User).filter(User.id == payload.get("uid")).first()


def get_authenticated_user(
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db),
) -> User:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Authentication required. Please sign in.")
    token = authorization.split(" ", 1)[1].strip()
    payload = decode_token(token, db=db)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired session token.")
    user = db.query(User).filter(User.id == payload.get("uid")).first()
    if not user:
        raise HTTPException(status_code=401, detail="User account not found.")
    return user


def get_current_user(user: User = Depends(get_authenticated_user)) -> User:
    status = getattr(user, "account_status", "Approved") or "Approved"
    if status == "Waiting for Approval":
        raise HTTPException(status_code=403, detail="Your account is waiting for Admin approval.")
    if status == "Rejected":
        raise HTTPException(status_code=403, detail="Your account request was rejected by the Admin.")
    if status != "Approved":
        raise HTTPException(status_code=403, detail="Account is not approved.")
    return user


def require_non_requester(user: User = Depends(get_current_user)) -> User:
    if user.role == "Requester":
        raise HTTPException(
            status_code=403,
            detail="Requester accounts can only view part search, part availability, their own requests, and AI Helper.",
        )
    return user


def is_gemini_configured() -> bool:
    return bool(os.environ.get("GEMINI_API_KEY", "").strip())


def _sanitize_error(msg: str, api_key: str) -> str:
    cleaned = re.sub(r"key=[^&\s\"']+", "key=***", msg)
    if api_key:
        cleaned = cleaned.replace(api_key, "***")
    return cleaned


def _ssl_context():
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        if os.path.exists("/etc/ssl/cert.pem"):
            return ssl.create_default_context(cafile="/etc/ssl/cert.pem")
        return ssl.create_default_context()


def call_gemini_with_status(prompt: str, timeout: int = 8) -> tuple[Optional[str], Optional[str]]:
    """Optional Gemini REST call using GEMINI_API_KEY env var.

    Returns (text, fallback_reason) with any API key redacted from errors.
    """
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None, "GEMINI_API_KEY is not set."
    model = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    body = json.dumps({"contents": [{"parts": [{"text": prompt}]}]}).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
    last_err = None
    for attempt in range(2):
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=_ssl_context()) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                candidates = data.get("candidates") or []
                if candidates:
                    parts = candidates[0].get("content", {}).get("parts") or []
                    if parts and parts[0].get("text"):
                        return parts[0]["text"], None
                return None, "Gemini returned an empty response."
        except urllib.error.HTTPError as e:
            err_body = ""
            try:
                err_body = e.read().decode("utf-8", errors="ignore")[:220]
            except Exception:
                pass
            return None, _sanitize_error(f"Gemini HTTP {e.code}: {err_body or e.reason}", api_key)
        except Exception as e:
            last_err = e
            is_timeout = "timed out" in str(e).lower() or isinstance(e, TimeoutError)
            if attempt == 0 and is_timeout:
                continue
            prefix = "Gemini request timed out after retry" if is_timeout and attempt > 0 else "Gemini request failed"
            return None, _sanitize_error(f"{prefix}: {e}", api_key)
    return None, _sanitize_error(f"Gemini request failed: {last_err}", api_key)


def call_gemini(prompt: str, timeout: int = 8) -> Optional[str]:
    text, _ = call_gemini_with_status(prompt, timeout=timeout)
    return text


def get_gemini_embeddings(texts: list[str], timeout: int = 8) -> tuple[Optional[list[list[float]]], Optional[str]]:
    """Call Gemini batchEmbedContents API when GEMINI_API_KEY is configured.

    Returns (vectors, fallback_reason) with any API key redacted from errors.
    """
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None, "GEMINI_API_KEY is not set."
    if not texts:
        return [], None
    model = os.environ.get("GEMINI_EMBEDDING_MODEL", "gemini-embedding-001")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:batchEmbedContents?key={api_key}"
    requests_payload = [
        {"model": f"models/{model}", "content": {"parts": [{"text": t}]}}
        for t in texts
    ]
    body = json.dumps({"requests": requests_payload}).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=_ssl_context()) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            embs = data.get("embeddings") or []
            if len(embs) == len(texts):
                return [e.get("values", []) for e in embs], None
            return None, "Gemini embedding response count mismatch."
    except urllib.error.HTTPError as e:
        err_body = ""
        try:
            err_body = e.read().decode("utf-8", errors="ignore")[:200]
        except Exception:
            pass
        return None, _sanitize_error(f"Gemini Embeddings HTTP {e.code}: {err_body or e.reason}", api_key)
    except Exception as e:
        return None, _sanitize_error(f"Gemini Embeddings failed: {e}", api_key)
