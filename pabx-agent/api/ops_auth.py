"""Machine-to-machine key for the central super-admin site.

The ops API (api/routers/billing.py, mounted at /api/ops) carries everything the company must never see: what the AI costs, token
counts, the price table. It is NOT behind the company admin login. It needs the secret OPS_API_TOKEN from this stack's .env, sent as
the header `X-Ops-Key`, and that secret is held only by the central super-admin site. Empty / short token = the ops API is off.
"""
import hmac
import os
import time
from typing import Dict, List

from fastapi import Header, HTTPException, Request

OPS_API_TOKEN = os.getenv("OPS_API_TOKEN", "").strip()
MIN_TOKEN_LEN = 32
_fails: Dict[str, List[float]] = {}   # per worker: slows down guessing


def require_ops(request: Request, x_ops_key: str = Header("")) -> None:
    if len(OPS_API_TOKEN) < MIN_TOKEN_LEN:
        raise HTTPException(503, "the ops API is not configured on this server")
    ip = request.client.host if request.client else "?"
    now = time.time()
    recent = [t for t in _fails.get(ip, []) if now - t < 300]
    if len(recent) >= 10:
        raise HTTPException(429, "too many failed attempts, try again in a few minutes")
    if not hmac.compare_digest((x_ops_key or "").encode(), OPS_API_TOKEN.encode()):
        recent.append(now)
        _fails[ip] = recent
        raise HTTPException(401, "bad ops key")
    _fails.pop(ip, None)
