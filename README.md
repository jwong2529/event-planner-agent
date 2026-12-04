# Event Planner Agent

Final project for COMS4995 Designing LLM Agents.

## Project Structure

- `backend/` — FastAPI application, SQLite persistence, Google/Weather integrations, and Gemini agent orchestrator
  - `backend/models.py`
  - `backend/db.py`
  - `backend/routers/`
  - `backend/services/` 
  - `backend/agent/` 
- `frontend/` — React + Vite single-page application
- `tests/` — Pytest suite

## Local Setup

### 1. Environment Variables

Set the following in your local `.env` as needed:

```dotenv
GEMINI_API_KEY=
GOOGLE_CLIENT_ID=
GOOGLE_CLIENT_SECRET=
GOOGLE_REDIRECT_URI=http://localhost:8000/api/auth/callback
GOOGLE_PLACES_API_KEY=
DATABASE_URL=sqlite:///./planner.db
FRONTEND_URL=http://localhost:5173
```

### 2. Backend

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn backend.main:app --reload --port 8000
```

### 3. Frontend

```bash
cd frontend
npm install
npm run dev
```

The frontend runs on `http://localhost:5173` and proxies `/api` requests to `http://localhost:8000`.

### 4. Tests

```bash
pytest
```

### Google Calendar smoke test

1. In Google Cloud, enable the Google Calendar API, add both accounts as OAuth test users, and register `http://localhost:8000/api/auth/callback` on the Web application client. The app requests `calendar.freebusy` and `calendar.events.owned` along with basic account identity.
2. Start both servers. Open the frontend at `http://localhost:5173` and use **Connect Google Calendar** in two separate browser profiles, one for each test account. Connect both accounts to the same running backend. SQLite stores the accounts' refresh tokens.
3. In the organizer's browser, add the other account by email. Set the event city's time zone and click **Check availability**. A conflicting private event should block time without exposing details. The app reads each connected participant's primary calendar.
4. Confirm a proposal and check that it appears in the organizer's Google Calendar with the other account invited. If chat proposal generation is unavailable, submit a test proposal to `POST /api/calendar/confirm` from the same browser at `http://localhost:8000/docs`. Reload the frontend to see it in **Scheduled events**, then reschedule and cancel it there.
5. In **Participant preferences**, click **Import Calendar preferences** to test the 90-day history flow. Gemini receives only broad activity labels. Private events, raw titles, links, notes, and attendee identities are excluded.

Calendar testing does not need a Places API key. Omit the Google OAuth credentials to use the local SQLite calendar provider.
