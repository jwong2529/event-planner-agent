import base64
import hashlib
import json
from datetime import datetime
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi.testclient import TestClient

from backend import config, db
from backend.main import app
from backend.services import google_auth, memory_service
from tests.test_event_lifecycle import proposal

ALICE = "alice@example.test"
BOB = "bob@example.test"


@pytest.fixture
def google(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATABASE_URL", f"sqlite:///{tmp_path / 'google.db'}")
    monkeypatch.setattr(config, "GOOGLE_CLIENT_ID", "fake-client-id")
    monkeypatch.setattr(config, "GOOGLE_CLIENT_SECRET", "fake-client-secret")
    monkeypatch.setattr(config, "GOOGLE_REDIRECT_URI", "http://testserver/api/auth/callback")
    monkeypatch.setattr(config, "GEMINI_API_KEY", "fake-gemini-key")
    monkeypatch.setattr(memory_service, "GEMINI_API_KEY", "fake-gemini-key")
    upstream = SimpleNamespace(calls=[], events={}, challenges={}, busy={}, overlapping={})

    def handler(request):
        path = request.url.path
        account = request.headers.get("Authorization", "").removeprefix("Bearer access-")
        body = json.loads(request.content) if request.content and path != "/token" else None
        upstream.calls.append((request.method, path, account, dict(request.url.params), body))
        if request.url.host == "oauth2.googleapis.com":
            values = parse_qs(request.content.decode())
            assert values["client_secret"] == ["fake-client-secret"]
            if values["grant_type"] == ["authorization_code"]:
                email = values["code"][0]
                challenge = base64.urlsafe_b64encode(
                    hashlib.sha256(values["code_verifier"][0].encode()).digest()
                ).decode().rstrip("=")
                assert upstream.challenges[email] == challenge
                assert values["redirect_uri"] == ["http://testserver/api/auth/callback"]
                return httpx.Response(200, json={
                    "access_token": f"access-{email}",
                    "refresh_token": f"refresh-{email}",
                    "scope": " ".join(google_auth.CALENDAR_SCOPES),
                })
            email = values["refresh_token"][0].removeprefix("refresh-")
            return httpx.Response(200, json={"access_token": f"access-{email}"})
        if path == "/v1/userinfo":
            return httpx.Response(200, json={
                "email": account, "email_verified": True, "sub": account.split("@")[0], "name": account,
            })
        if path.endswith("/freeBusy"):
            assert body["items"] == [{"id": "primary"}]
            return httpx.Response(200, json={
                "timeMin": body["timeMin"], "timeMax": body["timeMax"],
                "calendars": {account: upstream.busy.get(account, {"busy": []})},
            })
        if path.endswith("/primary/events"):
            if request.method == "POST":
                assert account == ALICE
                assert body["attendees"] == [{"email": BOB}]
                assert request.url.params["sendUpdates"] == "all"
                event = {**body, "iCalUID": "invite-uid", "status": "confirmed"}
                upstream.events[body["id"]] = event
                return httpx.Response(200, json=event)
            fields = request.url.params["fields"]
            if "summary" in fields:
                assert fields == "nextPageToken,items(summary,visibility,status)"
                if request.url.params.get("pageToken") == "page-two":
                    return httpx.Response(200, json={"items": [{"summary": "Museum with Bob"}]})
                return httpx.Response(200, json={
                    "nextPageToken": "page-two",
                    "items": [
                        {"summary": "Coffee with Alice", "description": "Private notes"},
                        {"summary": "Dinner", "visibility": "private"},
                    ],
                })
            assert fields == "nextPageToken,items(iCalUID,status,transparency,attendees(self,responseStatus))"
            return httpx.Response(200, json={"items": [
                {"iCalUID": "invite-uid"}, *upstream.overlapping.get(account, []),
            ]})
        event_id = path.rsplit("/", 1)[1]
        assert account == ALICE
        if event_id not in upstream.events:
            return httpx.Response(404)
        event = upstream.events[event_id]
        if request.method == "GET":
            return httpx.Response(200, json=event)
        assert request.url.params["sendUpdates"] == "all"
        if request.method == "PATCH":
            event.update(body)
            return httpx.Response(200, json=event)
        assert request.method == "DELETE"
        del upstream.events[event_id]
        return httpx.Response(204)

    with httpx.Client(transport=httpx.MockTransport(handler)) as http, TestClient(
        app, base_url="http://testserver", follow_redirects=False
    ) as alice, TestClient(app, base_url="http://testserver", follow_redirects=False) as bob:
        monkeypatch.setattr(httpx, "post", http.post)
        monkeypatch.setattr(httpx, "get", http.get)
        monkeypatch.setattr(httpx, "request", http.request)
        yield upstream, alice, bob


def begin_sign_in(client, upstream, email):
    login = client.get("/api/auth/login")
    assert login.status_code == 307
    assert "HttpOnly" in login.headers["Set-Cookie"]
    url = urlparse(login.headers["Location"])
    assert url.netloc == "accounts.google.com"
    authorization = parse_qs(url.query)
    assert authorization["code_challenge_method"] == ["S256"]
    upstream.challenges[email] = authorization["code_challenge"][0]
    return authorization["state"][0]


def sign_in(client, upstream, email):
    state = begin_sign_in(client, upstream, email)
    result = client.get("/api/auth/callback", params={"state": state, "code": email})
    assert result.headers["location"].endswith("calendar_connection=connected")
    assert "HttpOnly" in result.headers.get_list("set-cookie")[0]
    return state


def google_proposal():
    return {**proposal(), "participant_ids": [ALICE, BOB]}


def test_google_oauth_requires_state_and_rejects_reuse(google):
    upstream, alice, _ = google
    state = begin_sign_in(alice, upstream, ALICE)
    result = alice.get("/api/auth/callback", params={"state": "incorrect", "code": ALICE})
    assert result.headers["location"].endswith("calendar_connection=error")
    assert upstream.calls == []
    state = sign_in(alice, upstream, ALICE)
    alice.cookies.set(google_auth.STATE_COOKIE, state, path="/api/auth/callback")
    result = alice.get("/api/auth/callback", params={"state": state, "code": ALICE})
    assert result.headers["location"].endswith("calendar_connection=error")
    assert alice.get("/api/auth/session").json()["account"]["email"] == ALICE
    assert len([call for call in upstream.calls if call[1] == "/token"]) == 1


def test_google_availability_reads_both_accounts_and_rejects_calendar_error(google):
    upstream, alice, bob = google
    params = {"participant_ids": f"{ALICE},{BOB}", "event_timezone": "America/New_York"}
    assert alice.get("/api/calendar/availability", params=params).status_code == 401
    sign_in(alice, upstream, ALICE)
    assert alice.get("/api/calendar/availability", params=params).status_code == 422
    sign_in(bob, upstream, BOB)
    result = alice.get("/api/calendar/availability", params=params)
    assert result.status_code == 200
    assert result.json()["source"] == "google"
    assert result.json()["windows"]
    assert [call[2] for call in upstream.calls if call[1].endswith("/freeBusy")] == [ALICE, BOB]
    upstream.busy[BOB] = {"errors": [{"reason": "notFound"}]}
    assert alice.get("/api/calendar/availability", params=params).status_code == 502


def test_google_create_invite_move_and_cancel_with_owner_checks(google):
    upstream, alice, bob = google
    sign_in(alice, upstream, ALICE)
    sign_in(bob, upstream, BOB)
    payload = google_proposal()
    upstream.busy[BOB] = {"busy": [{"start": "2030-01-02T19:00:00Z", "end": "2030-01-02T20:00:00Z"}]}
    assert alice.post("/api/calendar/confirm", json=payload).status_code == 409
    upstream.busy.clear()
    response = alice.post("/api/calendar/confirm", json=payload)
    assert response.status_code == 200
    event = response.json()
    event_id = event["event_id"]
    assert event["calendar_event_id"] == event_id
    assert alice.post("/api/calendar/confirm", json=payload).json() == event
    assert alice.get("/api/calendar/events").json() == [event]
    assert bob.get("/api/calendar/events").json() == []

    move = {
        "event_id": event_id,
        "new_start_iso": "2030-01-02T14:30:00-05:00",
        "new_end_iso": "2030-01-02T16:00:00-05:00",
    }
    assert bob.patch("/api/calendar/reschedule", json=move).status_code == 404
    upstream.overlapping[BOB] = [{"iCalUID": "independent-private-event"}]
    assert alice.patch("/api/calendar/reschedule", json=move).status_code == 409
    assert alice.get("/api/calendar/events").json() == [event]
    upstream.overlapping.clear()
    moved = alice.patch("/api/calendar/reschedule", json=move)
    assert moved.json()["status"] == "rescheduled"
    assert upstream.events[event_id]["start"]["dateTime"] == move["new_start_iso"]

    assert bob.post("/api/calendar/cancel", json={"event_id": event_id}).status_code == 404
    cancelled = alice.post("/api/calendar/cancel", json={"event_id": event_id})
    assert cancelled.json()["status"] == "cancelled"
    assert not upstream.events
    assert alice.post("/api/calendar/cancel", json={"event_id": event_id}).json() == cancelled.json()


def test_google_history_import_sends_safe_labels_for_signed_in_user(google, monkeypatch):
    upstream, alice, bob = google
    assert alice.post("/api/calendar/import-preferences").status_code == 401
    sign_in(alice, upstream, ALICE)
    sign_in(bob, upstream, BOB)
    received = []

    def generate(**kwargs):
        received.append(kwargs["contents"].split("\n\nEvents:\n")[1])
        return SimpleNamespace(text='{"liked_activities": ["coffee", "museums"]}')

    monkeypatch.setattr(memory_service.genai, "Client", lambda **kw: SimpleNamespace(
        models=SimpleNamespace(generate_content=generate),
    ))
    result = alice.post("/api/calendar/import-preferences")
    assert result.status_code == 200
    assert result.json()["liked_activities"] == ["coffee", "museums"]
    assert received == ["- coffee\n- museums and exhibitions"]
    history_calls = [call for call in upstream.calls if "summary,visibility,status" in call[3].get("fields", "")]
    assert {call[2] for call in history_calls} == {ALICE}
    assert len(history_calls) == 2
    query = history_calls[0][3]
    assert (datetime.fromisoformat(query["timeMax"]) - datetime.fromisoformat(query["timeMin"])).days == 90
    assert bob.put(f"/api/users/{result.json()['user_id']}/preferences", json=result.json()).status_code == 403
