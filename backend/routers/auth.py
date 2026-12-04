from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse

from backend import config
from backend.services import google_auth

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _frontend_redirect(status: str) -> RedirectResponse:
    return RedirectResponse(
        f"{config.FRONTEND_URL.rstrip('/')}/?calendar_connection={status}",
        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
    )


@router.get("/login")
def login():
    if not google_auth.configured():
        return _frontend_redirect("unavailable")
    url, state = google_auth.start_login()
    response = RedirectResponse(url, headers={"Cache-Control": "no-store"})
    response.set_cookie(
        google_auth.STATE_COOKIE, state, max_age=google_auth.STATE_LIFETIME,
        path="/api/auth/callback", httponly=True, samesite="lax", secure=google_auth.cookie_is_secure(),
    )
    return response


@router.get("/callback")
def callback(request: Request, code: str = "", state: str = ""):
    if not google_auth.configured():
        return _frontend_redirect("unavailable")
    try:
        session = google_auth.finish_login(
            code, state, request.cookies.get(google_auth.STATE_COOKIE, ""),
            request.cookies.get(google_auth.SESSION_COOKIE, ""),
        )
    except google_auth.GoogleAuthError:
        response = _frontend_redirect("error")
    else:
        response = _frontend_redirect("connected")
        response.set_cookie(
            google_auth.SESSION_COOKIE, session, max_age=google_auth.SESSION_LIFETIME,
            httponly=True, samesite="lax", secure=google_auth.cookie_is_secure(),
        )
    response.delete_cookie(google_auth.STATE_COOKIE, path="/api/auth/callback")
    return response


@router.get("/session")
def session(request: Request):
    account = google_auth.signed_in_account(request)
    return {
        "enabled": google_auth.configured(),
        "account": {
            "user_id": account.user_id, "email": account.email, "display_name": account.display_name,
        } if account else None,
    }
