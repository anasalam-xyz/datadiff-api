import secrets

from fastapi import Header, HTTPException

from app.core.config import get_settings


def require_api_key(x_api_key: str = Header(...)):
    if not secrets.compare_digest(x_api_key, get_settings().api_key):
        raise HTTPException(status_code=401, detail="Invalid API key")


def get_actor(x_actor: str = Header(default="anonymous")) -> str:
    return x_actor[:100]