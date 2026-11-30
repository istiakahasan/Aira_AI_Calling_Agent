from typing import Any, Dict, List

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from api import auth
from api.admin_store import admin_store

# Public: only the login endpoint. Everything else under /admin requires the admin bearer token.
public_router = APIRouter(prefix="/admin", tags=["admin"])
router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(auth.require_admin)])


class LoginIn(BaseModel):
	password: str


@public_router.post("/login")
def login(body: LoginIn, request: Request) -> Dict[str, Any]:
	return {"token": auth.login(body.password, request), "expires_in": auth.TOKEN_TTL_SECONDS}


@router.get("/me")
def me() -> Dict[str, Any]:
	return {"ok": True}


@router.get("/conversations/stats")
def get_conversation_stats() -> Dict[str, int]:
	"""Counts only. The conversations themselves (and deleting them) are not offered to the company admin any more."""
	return admin_store.get_conversation_stats()

@router.get("/collected_data")
def get_collected_data() -> List[Dict[str, Any]]:
	return admin_store.get_collected_data()

@router.get("/auth_codes")
def get_auth_codes() -> List[Dict[str, Any]]:
	return admin_store.get_auth_codes()

# Cost, token counts and the money settings (exchange rate, test numbers) are NOT served here any more: they live in the ops API
# (api/routers/billing.py, key-protected) for the central super-admin site. The company admin only sets the agent language.
_SETTING_KEYS = ("agent_language",)
_SETTING_DEFAULTS = {"agent_language": "Bengali"}

@router.get("/settings")
def get_settings() -> Dict[str, Any]:
	return {k: admin_store.get_setting(k, _SETTING_DEFAULTS[k]) for k in _SETTING_KEYS}

class SettingUpdate(BaseModel):
	key: str
	value: str

@router.post("/settings")
def update_settings(setting: SettingUpdate):
	if setting.key not in _SETTING_KEYS:
		raise HTTPException(422, "unknown setting")
	success = admin_store.update_setting(setting.key, setting.value.strip())
	if success:
		return {"status": "success"}
	return {"status": "error", "message": "Failed to update setting"}
