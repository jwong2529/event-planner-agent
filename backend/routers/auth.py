from fastapi import APIRouter
from fastapi.responses import RedirectResponse

from backend.config import FRONTEND_URL

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.get("/login")
def login():
    # The OAuth flow will redirect to Google here and return through the callback.
    return RedirectResponse(f"{FRONTEND_URL.rstrip('/')}/?calendar_connection=unavailable")


@router.get("/callback")
def callback(code: str = ""):
    return {"status": "not_implemented", "code_received": bool(code)}
