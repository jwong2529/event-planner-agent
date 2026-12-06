import sqlite3
from contextlib import contextmanager
from backend.config import DATABASE_URL


def get_db_path() -> str:
    prefix = "sqlite:///"
    if DATABASE_URL.startswith(prefix):
        return DATABASE_URL[len(prefix):]
    return DATABASE_URL


@contextmanager
def get_connection():
    conn = sqlite3.connect(get_db_path())
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with get_connection() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                user_id TEXT PRIMARY KEY,
                email TEXT UNIQUE NOT NULL,
                display_name TEXT NOT NULL,
                oauth_token_json TEXT
            );

            CREATE TABLE IF NOT EXISTS user_preferences (
                user_id TEXT PRIMARY KEY,
                dietary_restrictions TEXT NOT NULL DEFAULT '[]',
                budget_preference TEXT,
                preferred_neighborhoods TEXT NOT NULL DEFAULT '[]',
                liked_activities TEXT NOT NULL DEFAULT '[]',
                disliked_activities TEXT NOT NULL DEFAULT '[]',
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users (user_id)
            );

            CREATE TABLE IF NOT EXISTS plan_history (
                history_id TEXT PRIMARY KEY,
                participant_ids TEXT NOT NULL,
                venue_name TEXT NOT NULL,
                category TEXT NOT NULL,
                status TEXT NOT NULL,
                feedback TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS scheduled_events (
                event_id TEXT PRIMARY KEY,
                calendar_event_id TEXT,
                title TEXT NOT NULL,
                participant_ids TEXT NOT NULL,
                start_iso TEXT NOT NULL,
                end_iso TEXT NOT NULL,
                venue_name TEXT NOT NULL,
                neighborhood TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'confirmed',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS google_accounts (
                user_id TEXT PRIMARY KEY REFERENCES users(user_id),
                google_subject TEXT NOT NULL UNIQUE
            );

            CREATE TABLE IF NOT EXISTS google_oauth_attempts (
                state_hash TEXT PRIMARY KEY,
                verifier TEXT NOT NULL,
                expires_at INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS google_sessions (
                session_hash TEXT PRIMARY KEY,
                user_id TEXT NOT NULL REFERENCES google_accounts(user_id),
                expires_at INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS google_event_owners (
                event_id TEXT PRIMARY KEY REFERENCES scheduled_events(event_id),
                user_id TEXT NOT NULL REFERENCES google_accounts(user_id)
            );

            CREATE TABLE IF NOT EXISTS agent_sessions (
                scope_id TEXT PRIMARY KEY,
                selection TEXT NOT NULL,
                turn_id TEXT NOT NULL,
                history TEXT NOT NULL,
                updated_at INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS agent_actions (
                action_id TEXT PRIMARY KEY,
                scope_id TEXT NOT NULL,
                turn_id TEXT NOT NULL,
                kind TEXT NOT NULL,
                payload TEXT NOT NULL,
                expires_at INTEGER NOT NULL,
                local_event_id TEXT
            );
            CREATE INDEX IF NOT EXISTS agent_actions_scope ON agent_actions(scope_id);
            """
        )
