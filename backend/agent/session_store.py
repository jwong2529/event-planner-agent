import json
from hashlib import sha256
from time import time
from uuid import uuid4

from backend.db import get_connection
from backend.models import ChatRequest, ChatResponse, ConfirmEventRequest, ScheduledEvent

ACTION_LIFETIME = 15 * 60
HISTORY_LIFETIME = 24 * 60 * 60
HISTORY_MESSAGES = 12


def session_scope(session_id: str, owner_id: str | None) -> str:
    return sha256(json.dumps([owner_id, session_id]).encode()).hexdigest()


def begin_turn(scope: str, request: ChatRequest) -> tuple[str, list[tuple[str, str]]]:
    selection = json.dumps([request.city.casefold(), sorted(request.participant_ids)])
    turn_id = uuid4().hex
    now = int(time())
    with get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("DELETE FROM agent_actions WHERE expires_at <= ? AND local_event_id IS NULL", (now,))
        conn.execute("UPDATE agent_actions SET payload = '' WHERE expires_at <= ? AND payload != ''", (now,))
        conn.execute("DELETE FROM agent_sessions WHERE updated_at <= ?", (now - HISTORY_LIFETIME,))
        previous = conn.execute("SELECT * FROM agent_sessions WHERE scope_id = ?", (scope,)).fetchone()
        history = json.loads(previous["history"]) if previous and previous["selection"] == selection else []
        conn.execute(
            """
            INSERT INTO agent_sessions (scope_id, selection, turn_id, history, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(scope_id) DO UPDATE SET selection = excluded.selection, turn_id = excluded.turn_id,
                history = excluded.history, updated_at = excluded.updated_at
            """,
            (scope, selection, turn_id, json.dumps(history), now),
        )
    return turn_id, history


def finish_turn(
    scope: str, turn_id: str, participant_ids: list[str], response: ChatResponse,
    messages: list[tuple[str, str]],
) -> bool:
    now = int(time())
    with get_connection() as conn:
        # Claim the latest turn before publishing its actions. An older concurrent
        # request must never replace the current turn's follow-up context.
        updated = conn.execute(
            "UPDATE agent_sessions SET history = ?, updated_at = ? WHERE scope_id = ? AND turn_id = ?",
            (json.dumps(messages[-HISTORY_MESSAGES:]), now, scope, turn_id),
        )
        if updated.rowcount != 1:
            return False

        actions = [
            (proposal.proposal_id, "create", ConfirmEventRequest(
                session_id=response.session_id, proposal=proposal, participant_ids=participant_ids,
            ).model_dump_json())
            for proposal in response.proposals
        ]
        if response.event_change:
            change = response.event_change
            actions.append((change.action_id, change.kind, change.model_dump_json()))
        conn.executemany(
            """
            INSERT INTO agent_actions (action_id, scope_id, turn_id, kind, payload, expires_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            [(action_id, scope, turn_id, kind, payload, now + ACTION_LIFETIME)
             for action_id, kind, payload in actions],
        )
    return True


def get_pending_action(scope: str, action_id: str) -> tuple[str, str]:
    with get_connection() as conn:
        action = conn.execute(
            """
            SELECT a.kind, a.payload
            FROM agent_actions a JOIN agent_sessions s USING (scope_id, turn_id)
            WHERE a.scope_id = ? AND a.action_id = ? AND a.expires_at > ?
            """,
            (scope, action_id, int(time())),
        ).fetchone()
    if action is None:
        raise LookupError("This chat preview is unavailable or expired. Request a new preview.")
    return action["kind"], action["payload"]


def remember_local_event(scope: str, action_id: str, event_id: str) -> None:
    with get_connection() as conn:
        conn.execute(
            "UPDATE agent_actions SET local_event_id = ? WHERE scope_id = ? AND action_id = ?",
            (event_id, scope, action_id),
        )


def list_local_events(scope: str) -> list[ScheduledEvent]:
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT e.* FROM agent_actions a JOIN scheduled_events e ON a.local_event_id = e.event_id
            WHERE a.scope_id = ? ORDER BY e.start_iso
            """,
            (scope,),
        ).fetchall()
    return [
        ScheduledEvent.model_validate({**dict(row), "participant_ids": json.loads(row["participant_ids"])})
        for row in rows
    ]
