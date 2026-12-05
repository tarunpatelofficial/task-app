import asyncio
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

from app.core.config import settings

_hasher = PasswordHasher()

# Argon2 is deliberately slow and memory-hungry (about 64 MiB per hash). Running it on the event loop would freeze
# every request and WebSocket while it works, so it runs in a small thread pool. The pool is bounded on purpose:
# a burst of logins queues instead of using unlimited memory.
_hash_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="argon2")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    try:
        return _hasher.verify(hashed, password)
    except VerifyMismatchError:
        return False


async def hash_password_async(password: str) -> str:
    return await asyncio.get_running_loop().run_in_executor(_hash_pool, hash_password, password)


async def verify_password_async(password: str, hashed: str) -> bool:
    return await asyncio.get_running_loop().run_in_executor(_hash_pool, verify_password, password, hashed)


@dataclass(frozen=True)
class TokenClaims:
    user_id: int
    token_version: int


def _create_token(subject: int, token_type: str, expires: timedelta, token_version: int) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(subject),
        "type": token_type,
        "tv": token_version,  # the user's token_version when issued; a password change makes it stale
        "iat": now,
        "exp": now + expires,
    }
    return jwt.encode(payload, settings.secret_key, algorithm=settings.algorithm)


def create_access_token(user_id: int, token_version: int = 0) -> str:
    return _create_token(user_id, "access", timedelta(minutes=settings.access_token_expire_minutes), token_version)


def create_refresh_token(user_id: int, token_version: int = 0) -> str:
    return _create_token(user_id, "refresh", timedelta(days=settings.refresh_token_expire_days), token_version)


def decode_token(token: str, expected_type: str) -> TokenClaims | None:
    """Return the claims if the token is valid and of the expected type, else None.

    The caller must still compare `token_version` with the user's current one. Tokens issued before the `tv` claim
    existed count as version 0, so upgrading does not log anyone out.
    """
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=[settings.algorithm])
    except jwt.PyJWTError:
        return None
    if payload.get("type") != expected_type:
        return None
    tv = payload.get("tv", 0)
    if isinstance(tv, bool) or not isinstance(tv, int):
        return None
    try:
        return TokenClaims(user_id=int(payload["sub"]), token_version=tv)
    except (KeyError, ValueError, TypeError):
        return None
