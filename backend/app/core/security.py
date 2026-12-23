"""Supabase JWT verification dependency supporting ES256 (JWKS) and HS256."""

from __future__ import annotations

from dataclasses import dataclass

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import Settings, get_settings

_bearer_scheme = HTTPBearer(auto_error=False)
_jwks_clients: dict[str, jwt.PyJWKClient] = {}
_SUPABASE_AUDIENCE = "authenticated"


@dataclass(frozen=True)
class AuthenticatedUser:
    """Verified Supabase user extracted from a Bearer access token."""

    user_id: str
    access_token: str
    email: str | None = None


def _get_jwks_client(supabase_url: str) -> jwt.PyJWKClient:
    """Return a module-level cached PyJWKClient for Supabase's JWKS endpoint."""
    base = supabase_url.rstrip("/")
    if not base:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="SUPABASE_URL is not configured on the server.",
        )
    jwks_url = f"{base}/auth/v1/.well-known/jwks.json"
    client = _jwks_clients.get(jwks_url)
    if client is None:
        client = jwt.PyJWKClient(jwks_url, cache_keys=True)
        _jwks_clients[jwks_url] = client
    return client


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def verify_supabase_jwt(
    token: str,
    *,
    supabase_url: str,
    jwt_secret: str,
) -> dict[str, object]:
    """Decode and verify a Supabase JWT using ES256 (JWKS) or HS256 fallback."""
    try:
        header = jwt.get_unverified_header(token)
    except jwt.InvalidTokenError as exc:
        raise _unauthorized("Invalid access token header.") from exc

    alg = header.get("alg")

    try:
        if alg == "ES256":
            jwks_client = _get_jwks_client(supabase_url)
            signing_key = jwks_client.get_signing_key_from_jwt(token).key
            payload = jwt.decode(
                token,
                signing_key,
                algorithms=["ES256"],
                audience=_SUPABASE_AUDIENCE,
                options={"require": ["sub", "exp"]},
            )
        elif alg == "HS256":
            if not jwt_secret:
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail="SUPABASE_JWT_SECRET is not configured on the server.",
                )
            payload = jwt.decode(
                token,
                jwt_secret,
                algorithms=["HS256"],
                audience=_SUPABASE_AUDIENCE,
                options={"require": ["sub", "exp"]},
            )
        else:
            raise _unauthorized(f"Unsupported JWT signing algorithm: {alg}")
    except jwt.ExpiredSignatureError as exc:
        raise _unauthorized("Access token has expired.") from exc
    except jwt.PyJWKClientConnectionError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to fetch Supabase JWKS signing keys.",
        ) from exc
    except (jwt.PyJWKClientError, jwt.InvalidTokenError) as exc:
        raise _unauthorized("Invalid access token.") from exc

    sub = payload.get("sub")
    if not isinstance(sub, str) or not sub.strip():
        raise _unauthorized("Access token is missing a valid subject claim.")
    return payload


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    settings: Settings = Depends(get_settings),
) -> AuthenticatedUser:
    """FastAPI dependency requiring a valid Supabase Bearer JWT."""
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise _unauthorized("Missing Authorization Bearer token.")

    token = credentials.credentials.strip()
    payload = verify_supabase_jwt(
        token,
        supabase_url=settings.supabase_url,
        jwt_secret=settings.supabase_jwt_secret,
    )
    email = payload.get("email")
    return AuthenticatedUser(
        user_id=str(payload["sub"]),
        access_token=token,
        email=email if isinstance(email, str) else None,
    )
