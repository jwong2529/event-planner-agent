from fastapi import APIRouter

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.get("/login")
def login():
    return {"status": "not_implemented", "message": "Google OAuth login endpoint"}


@router.get("/callback")
def callback(code: str = ""):
    return {"status": "not_implemented", "code_received": bool(code)}
