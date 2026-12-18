from __future__ import annotations

import base64
import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from cryptography.fernet import Fernet, InvalidToken

from app.core.config import Settings, get_settings
from app.core.exceptions import UnauthorizedError

_password_hasher = PasswordHasher(
    time_cost=2,
    memory_cost=65536,
    parallelism=2,
)


def hash_password(plain_password: str) -> str:
    return _password_hasher.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    try:
        return _password_hasher.verify(password_hash, plain_password)
    except VerifyMismatchError:
        return False
    except Exception:
        return False


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _build_fernet(settings: Settings | None = None) -> Fernet:
    cfg = settings or get_settings()
    raw_key = cfg.fernet_key.strip().encode("utf-8")
    try:
        return Fernet(raw_key)
    except Exception:
        # Derive deterministic valid 32-byte urlsafe base64 key if user supplied arbitrary string
        digest = hashlib.sha256(raw_key).digest()
        return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_secret(plaintext: str | None, settings: Settings | None = None) -> str | None:
    if not plaintext:
        return None
    fernet = _build_fernet(settings)
    return fernet.encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_secret(ciphertext: str | None, settings: Settings | None = None) -> str | None:
    if not ciphertext:
        return None
    fernet = _build_fernet(settings)
    try:
        return fernet.decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except InvalidToken:
        return None


def mask_api_key(plaintext: str | None) -> str | None:
    if not plaintext:
        return None
    cleaned = plaintext.strip()
    if len(cleaned) <= 8:
        return "****"
    return f"{cleaned[:4]}****{cleaned[-4:]}"


def create_access_token(
    user_id: UUID | str,
    role: str,
    settings: Settings | None = None,
) -> str:
    cfg = settings or get_settings()
    now = datetime.now(timezone.utc)
    exp = now + timedelta(minutes=cfg.system.security.access_token_expire_minutes)
    payload = {
        "sub": str(user_id),
        "role": role,
        "type": "access",
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
        "jti": secrets.token_hex(12),
    }
    return jwt.encode(payload, cfg.jwt_secret, algorithm=cfg.system.security.jwt_algorithm)


def create_refresh_token(
    user_id: UUID | str,
    role: str,
    settings: Settings | None = None,
) -> tuple[str, datetime]:
    cfg = settings or get_settings()
    now = datetime.now(timezone.utc)
    exp = now + timedelta(days=cfg.system.security.refresh_token_expire_days)
    payload = {
        "sub": str(user_id),
        "role": role,
        "type": "refresh",
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
        "jti": secrets.token_hex(16),
    }
    token = jwt.encode(payload, cfg.jwt_secret, algorithm=cfg.system.security.jwt_algorithm)
    return token, exp


def create_device_token(
    device_id: UUID | str,
    user_id: UUID | str,
    mac_address: str,
    settings: Settings | None = None,
) -> str:
    cfg = settings or get_settings()
    now = datetime.now(timezone.utc)
    exp = now + timedelta(days=cfg.system.security.device_token_expire_days)
    payload = {
        "sub": str(device_id),
        "user_id": str(user_id),
        "mac": mac_address.upper(),
        "type": "device",
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    return jwt.encode(payload, cfg.jwt_secret, algorithm=cfg.system.security.jwt_algorithm)


def decode_token(
    token: str,
    *,
    expected_type: str | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    cfg = settings or get_settings()
    try:
        payload = jwt.decode(
            token,
            cfg.jwt_secret,
            algorithms=[cfg.system.security.jwt_algorithm],
        )
    except jwt.ExpiredSignatureError as exc:
        raise UnauthorizedError("Token đã hết hạn, vui lòng đăng nhập lại.", code="TOKEN_EXPIRED") from exc
    except jwt.InvalidTokenError as exc:
        raise UnauthorizedError("Token xác thực không hợp lệ.", code="INVALID_TOKEN") from exc

    if expected_type and payload.get("type") != expected_type:
        raise UnauthorizedError("Loại token không phù hợp.", code="INVALID_TOKEN_TYPE")
    return payload


def generate_pairing_code(digits: int = 6) -> str:
    upper = 10**digits
    lower = 10 ** (digits - 1)
    return str(secrets.randbelow(upper - lower) + lower)
