import base64
import hashlib
import json
import secrets
import time
from dataclasses import dataclass
from urllib.parse import urlencode

import httpx
from fastapi import HTTPException, Request

from backend import config
from backend.db import get_connection

SESSION_COOKIE = "planner_google_session"
STATE_COOKIE = "planner_oauth_state"
STATE_LIFETIME = 600
SESSION_LIFETIME = 86_400
TOKEN_URL = "https://oauth2.googleapis.com/token"
USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
CALENDAR_SCOPES = {
    "https://www.googleapis.com/auth/calendar.freebusy",
    "https://www.googleapis.com/auth/calendar.events.owned",
}


class GoogleAuthError(RuntimeError):
    pass


@dataclass(frozen=True)
class GoogleAccount:
    user_id: str
    email: str
    display_name: str
    refresh_token: str


def configured() -> bool:
    return all(value and not value.startswith("your_") for value in (
        config.GOOGLE_CLIENT_ID, config.GOOGLE_CLIENT_SECRET,
    ))


def cookie_is_secure() -> bool:
    return config.GOOGLE_REDIRECT_URI.startswith("https://")


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def start_login() -> tuple[str, str]:
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(48)
    now = int(time.time())
    with get_connection() as conn:
        conn.execute("DELETE FROM google_oauth_attempts WHERE expires_at <= ?", (now,))
        conn.execute(
            "INSERT INTO google_oauth_attempts VALUES (?, ?, ?)",
            (_digest(state), verifier, now + STATE_LIFETIME),
        )
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    params = urlencode({
        "client_id": config.GOOGLE_CLIENT_ID,
        "redirect_uri": config.GOOGLE_REDIRECT_URI,
        "response_type": "code",
        "scope": " ".join(["openid", "email", "profile", *sorted(CALENDAR_SCOPES)]),
        "access_type": "offline",
        "prompt": "consent select_account",
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    })
    return f"https://accounts.google.com/o/oauth2/v2/auth?{params}", state


def _exchange_token(**params: str) -> dict:
    try:
        response = httpx.post(
            TOKEN_URL,
            data={
                "client_id": config.GOOGLE_CLIENT_ID,
                "client_secret": config.GOOGLE_CLIENT_SECRET,
                **params,
            },
            timeout=10,
        )
        response.raise_for_status()
        token = response.json()
        if not isinstance(token.get("access_token"), str) or not token["access_token"]:
            raise ValueError
        return token
    except (httpx.HTTPError, ValueError, AttributeError) as exc:
        raise GoogleAuthError("Google authorization failed. Reconnect Google Calendar.") from exc


def refresh_access_token(refresh_token: str) -> str:
    return _exchange_token(grant_type="refresh_token", refresh_token=refresh_token)["access_token"]


def finish_login(code: str, state: str, state_cookie: str, previous_session: str = "") -> str:
    if not state or not secrets.compare_digest(state.encode(), state_cookie.encode()):
        raise GoogleAuthError("Google authorization state did not match.")
    with get_connection() as conn:
        attempt = conn.execute(
            "DELETE FROM google_oauth_attempts WHERE state_hash = ? AND expires_at > ? RETURNING verifier",
            (_digest(state), int(time.time())),
        ).fetchone()
    if attempt is None or not code:
        raise GoogleAuthError("Google authorization expired or was declined.")

    token = _exchange_token(
        grant_type="authorization_code",
        code=code,
        redirect_uri=config.GOOGLE_REDIRECT_URI,
        code_verifier=attempt["verifier"],
    )
    if not CALENDAR_SCOPES.issubset(token.get("scope", "").split()):
        raise GoogleAuthError("Both Calendar permissions must be granted.")
    try:
        response = httpx.get(
            USERINFO_URL, headers={"Authorization": f"Bearer {token['access_token']}"}, timeout=10
        )
        response.raise_for_status()
        profile = response.json()
        subject, email = profile["sub"], profile["email"].lower()
        if not subject or not email or profile.get("email_verified") is not True:
            raise ValueError
    except (httpx.HTTPError, KeyError, TypeError, ValueError, AttributeError) as exc:
        raise GoogleAuthError("Could not verify the Google account.") from exc

    session = secrets.token_urlsafe(32)
    now = int(time.time())
    with get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        existing = conn.execute(
            """
            SELECT u.user_id, u.oauth_token_json FROM users u
            JOIN google_accounts ga ON ga.user_id = u.user_id WHERE ga.google_subject = ?
            """,
            (subject,),
        ).fetchone()
        email_owner = conn.execute(
            """
            SELECT u.user_id, ga.google_subject FROM users u
            LEFT JOIN google_accounts ga ON ga.user_id = u.user_id WHERE lower(u.email) = ?
            """,
            (email,),
        ).fetchone()
        if email_owner and email_owner["google_subject"] not in (None, subject):
            raise GoogleAuthError("This email is linked to a different Google account.")
        user_id = existing["user_id"] if existing else (email_owner["user_id"] if email_owner else f"google:{subject}")
        if email_owner and email_owner["user_id"] != user_id:
            raise GoogleAuthError("This email conflicts with an existing profile.")
        refresh_token = token.get("refresh_token")
        if not refresh_token and existing:
            refresh_token = json.loads(existing["oauth_token_json"])["refresh_token"]
        if not isinstance(refresh_token, str) or not refresh_token:
            raise GoogleAuthError("Google did not grant offline Calendar access.")
        conn.execute(
            """
            INSERT INTO users (user_id, email, display_name, oauth_token_json) VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET email = excluded.email, display_name = excluded.display_name,
                oauth_token_json = excluded.oauth_token_json
            """,
            (user_id, email, profile.get("name") or email, json.dumps({"refresh_token": refresh_token})),
        )
        conn.execute(
            "INSERT OR IGNORE INTO google_accounts VALUES (?, ?)", (user_id, subject)
        )
        conn.execute(
            "DELETE FROM google_sessions WHERE expires_at <= ? OR session_hash = ?",
            (now, _digest(previous_session)),
        )
        conn.execute(
            "INSERT INTO google_sessions VALUES (?, ?, ?)",
            (_digest(session), user_id, now + SESSION_LIFETIME),
        )
    return session


def _account(row) -> GoogleAccount:
    return GoogleAccount(
        row["user_id"], row["email"], row["display_name"],
        json.loads(row["oauth_token_json"])["refresh_token"],
    )


def signed_in_account(request: Request) -> GoogleAccount | None:
    session = request.cookies.get(SESSION_COOKIE)
    if not session:
        return None
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT u.* FROM users u JOIN google_sessions s ON s.user_id = u.user_id
            WHERE s.session_hash = ? AND s.expires_at > ?
            """,
            (_digest(session), int(time.time())),
        ).fetchone()
    return _account(row) if row else None


def require_account(request: Request) -> GoogleAccount:
    account = signed_in_account(request)
    if account is None:
        raise HTTPException(status_code=401, detail="Connect Google Calendar to continue.")
    return account


def connected_accounts(participant_ids: list[str]) -> list[GoogleAccount]:
    accounts = {}
    with get_connection() as conn:
        for participant in participant_ids:
            row = conn.execute(
                """
                SELECT u.* FROM users u JOIN google_accounts ga ON ga.user_id = u.user_id
                WHERE u.user_id = ? OR lower(u.email) = lower(?)
                ORDER BY u.user_id = ? DESC LIMIT 1
                """,
                (participant, participant, participant),
            ).fetchone()
            if row is None:
                raise ValueError("Each participant must connect their own Google Calendar first.")
            accounts[row["user_id"]] = _account(row)
    if len(accounts) < 2:
        raise ValueError("At least two distinct connected participants are required.")
    return list(accounts.values())
