"""Autenticación administrativa ligera basada en tokens firmados HMAC-SHA256 (JWT HS256).

Protege exclusivamente los endpoints `/api/admin/*` usando variables de entorno:
- `ADMIN_USER`
- `ADMIN_PASSWORD`
- `ADMIN_TOKEN_SECRET`
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
from typing import Any

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

DEFAULT_TOKEN_TTL_SECONDS = 8 * 60 * 60  # 8 horas

_bearer_scheme = HTTPBearer(auto_error=False)


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def _obtener_config_admin() -> tuple[str, str, str, int]:
    """Lee credenciales y secreto administrativo desde variables de entorno."""
    admin_user = os.getenv("ADMIN_USER", "").strip()
    admin_password = os.getenv("ADMIN_PASSWORD", "")
    token_secret = os.getenv("ADMIN_TOKEN_SECRET", "")

    ttl_raw = os.getenv("ADMIN_TOKEN_TTL_SECONDS", str(DEFAULT_TOKEN_TTL_SECONDS)).strip()
    try:
        ttl = max(300, int(ttl_raw))
    except ValueError:
        ttl = DEFAULT_TOKEN_TTL_SECONDS

    if not admin_user or not admin_password or not token_secret:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Autenticación administrativa no configurada en el servidor "
                "(define ADMIN_USER, ADMIN_PASSWORD y ADMIN_TOKEN_SECRET en .env)."
            ),
        )

    return admin_user, admin_password, token_secret, ttl


def crear_token_admin(usuario: str, secret: str, ttl_seconds: int) -> str:
    """Emite un token JWT HS256 firmado con HMAC-SHA256 sin dependencias externas."""
    ahora = int(time.time())
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": usuario,
        "role": "admin",
        "iat": ahora,
        "exp": ahora + ttl_seconds,
    }

    header_b64 = _b64url_encode(
        json.dumps(header, separators=(",", ":"), sort_keys=True).encode("utf-8")
    )
    payload_b64 = _b64url_encode(
        json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    )
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    signature = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    signature_b64 = _b64url_encode(signature)

    return f"{header_b64}.{payload_b64}.{signature_b64}"


def autenticar_admin(usuario: str, password: str) -> tuple[str, str, int]:
    """Valida credenciales contra `.env` y devuelve `(access_token, usuario, expires_in)`."""
    expected_user, expected_password, token_secret, ttl = _obtener_config_admin()

    usuario_ok = hmac.compare_digest(usuario.strip(), expected_user)
    password_ok = hmac.compare_digest(password, expected_password)

    if not (usuario_ok and password_ok):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Credenciales administrativas inválidas.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = crear_token_admin(expected_user, token_secret, ttl)
    return token, expected_user, ttl


def verificar_token_admin(token: str) -> str:
    """Verifica firma HMAC-SHA256 y expiración de un token administrativo."""
    _, _, token_secret, _ = _obtener_config_admin()

    error_401 = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Token de administrador inválido o expirado.",
        headers={"WWW-Authenticate": "Bearer"},
    )

    partes = token.split(".")
    if len(partes) != 3:
        raise error_401

    header_b64, payload_b64, signature_b64 = partes
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    expected_sig = hmac.new(
        token_secret.encode("utf-8"), signing_input, hashlib.sha256
    ).digest()
    expected_sig_b64 = _b64url_encode(expected_sig)

    if not hmac.compare_digest(signature_b64, expected_sig_b64):
        raise error_401

    try:
        header: dict[str, Any] = json.loads(_b64url_decode(header_b64).decode("utf-8"))
        payload: dict[str, Any] = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except Exception as exc:
        raise error_401 from exc

    if header.get("alg") != "HS256" or payload.get("role") != "admin":
        raise error_401

    exp = payload.get("exp")
    sub = payload.get("sub")
    if not isinstance(exp, int) or exp <= int(time.time()):
        raise error_401
    if not isinstance(sub, str) or not sub.strip():
        raise error_401

    return sub


def verificar_admin(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
) -> str:
    """Dependencia FastAPI que exige un Bearer token administrativo válido."""
    if (
        credentials is None
        or credentials.scheme.lower() != "bearer"
        or not credentials.credentials.strip()
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Se requiere autenticación de administrador (Bearer token).",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return verificar_token_admin(credentials.credentials.strip())
