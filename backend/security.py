from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from hashlib import sha256
from threading import Lock
from time import monotonic

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import HTTPException, Request, Response
import jwt

from backend.config import settings

COOKIE = "speechsense_session"
ISSUER = "speechsense"
SESSION_SECONDS = 12 * 3600
hasher = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2)
dummy_hash = hasher.hash("invalid-credentials-placeholder")
buckets = defaultdict(deque)
limiter_lock = Lock()

def issue(response: Response, subject: str):
    token = jwt.encode({"sub": subject, "iss": ISSUER,
                        "exp": datetime.now(timezone.utc) + timedelta(seconds=SESSION_SECONDS)}, settings.secret,
                       algorithm="HS256")
    response.set_cookie(COOKIE, token, max_age=SESSION_SECONDS, httponly=True,
                        secure=settings.secure_cookie, samesite="strict", path="/")

def identity(cookie: str | None, authorization: str | None = None) -> str:
    token = authorization.removeprefix("Bearer ") if authorization and authorization.startswith("Bearer ") else cookie
    try:
        return jwt.decode(token or "", settings.secret, algorithms=["HS256"], issuer=ISSUER,
                          options={"require": ["exp", "sub", "iss"]})["sub"]
    except jwt.InvalidTokenError as exc:
        raise HTTPException(401, "Sign in to continue.") from exc

def user_id(request: Request) -> str:
    return identity(request.cookies.get(COOKIE), request.headers.get("authorization"))

def password_valid(encoded: str | None, password: str) -> bool:
    try:
        return bool(hasher.verify(encoded or dummy_hash, password) and encoded)
    except (VerificationError, InvalidHashError):
        return False

def limit(key: str, count: int, window: int = 60):
    if settings.redis:
        _enforce_redis(key, count, window)
        return
    t = monotonic()
    with limiter_lock:
        if len(buckets) > 4096:
            for old_key in list(buckets):
                if buckets[old_key][-1] < t - 3600:
                    del buckets[old_key]
            if len(buckets) > 4096 and key not in buckets:
                raise HTTPException(429, "Too many requests. Try again shortly.")
        hit = buckets[key]
        while hit and hit[0] <= t - window:
            hit.popleft()
        if len(hit) >= count:
            raise HTTPException(429, "Too many requests. Try again shortly.")
        hit.append(t)

@lru_cache
def redis_client():
    from redis import Redis
    return Redis.from_url(settings.redis, socket_timeout=2, socket_connect_timeout=2)

def _enforce_redis(key: str, count: int, window: int):
    name = "speechsense:rate:" + sha256(key.encode()).hexdigest()
    try:
        hits = redis_client().eval(
            "local hits=redis.call('INCR',KEYS[1]); if hits==1 then redis.call('EXPIRE',KEYS[1],ARGV[1]) end; return hits",
            1, name, window)
    except Exception as exc:
        raise HTTPException(503, "Rate limiting service is unavailable.") from exc
    if hits > count:
        raise HTTPException(429, "Too many requests. Try again shortly.")

