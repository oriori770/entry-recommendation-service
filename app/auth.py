import base64
import hashlib
import hmac
import json
import time
from typing import Any, Dict, Optional
from fastapi import Depends, Header, HTTPException, status
from app.config import settings


def _base64url_decode(s: str) -> bytes:
    rem = len(s) % 4
    if rem > 0:
        s += "=" * (4 - rem)
    return base64.urlsafe_b64decode(s)


def decode_and_verify_jwt(token: str, secret: Optional[str] = None) -> Dict[str, Any]:
    """
    Validates an HS256 JWT token signature and expiration against the shared JWT_SECRET.
    """
    parts = token.split(".")
    if len(parts) != 3:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Malformed JWT token structure",
        )

    header_b64, payload_b64, signature_b64 = parts
    active_secret = secret if secret is not None else settings.JWT_SECRET

    try:
        signing_input = f"{header_b64}.{payload_b64}".encode("utf-8")
        expected_sig = hmac.new(
            active_secret.encode("utf-8"),
            signing_input,
            hashlib.sha256,
        ).digest()
        provided_sig = _base64url_decode(signature_b64)

        if not hmac.compare_digest(expected_sig, provided_sig):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid JWT signature",
            )

        payload_bytes = _base64url_decode(payload_b64)
        payload: Dict[str, Any] = json.loads(payload_bytes.decode("utf-8"))

        exp = payload.get("exp")
        if exp is not None and time.time() > float(exp):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="JWT token has expired",
            )

        return payload

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Token verification error: {str(e)}",
        )


def verify_jwt_token(authorization: Optional[str] = Header(None)) -> Dict[str, Any]:
    """
    FastAPI dependency validating Bearer JWT token from the Authorization header.
    """
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid Authorization header",
        )

    token = authorization.split(" ", 1)[1].strip()
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid Authorization header",
        )

    return decode_and_verify_jwt(token)


def verify_service_or_admin(
    authorization: Optional[str] = Header(None),
    x_service_secret: Optional[str] = Header(None, alias="X-Service-Secret"),
) -> Dict[str, Any]:
    """
    Allows either an authenticated internal service via X-Service-Secret
    or a user JWT with role 'admin' or 'superadmin'.
    """
    configured_secret = settings.INTERNAL_SERVICE_SECRET
    if x_service_secret is not None:
        if configured_secret and hmac.compare_digest(x_service_secret, configured_secret):
            return {"service": "internal", "role": "service"}
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid service secret",
        )

    payload = verify_jwt_token(authorization=authorization)
    role = payload.get("role")
    if role not in ("admin", "superadmin"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin privileges required",
        )
    return payload
