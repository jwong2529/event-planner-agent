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
GEMINI_PLANNER_MODEL=gemini-3.1-flash-lite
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

Run `npm --prefix frontend test` for the chat stream client tests and `npm --prefix frontend run build` to verify the production frontend build.

### Planning chat

Set `GEMINI_API_KEY` and `GOOGLE_PLACES_API_KEY` in the backend `.env`. Enable Places API (New) for the Places key. Open-Meteo provides city lookup and weather without a key. Keep credentials on the backend. `GEMINI_PLANNER_MODEL` can override the default planner model if your Gemini account uses a different function-calling model.

Save `.env` in the repository root and restart the backend after changing it. `git check-ignore .env` verifies that Git ignores the file. If chat reports missing configuration, check that the file is saved and the corresponding value is nonempty.

1. Start the backend and frontend, then open `http://localhost:5173`.
2. Add at least two participants, fill in the city, and ask for a plan such as “Find a café or museum for us this weekend.” For an ambiguous city, include the full state or country.
3. Watch **Agent Progress** and review the returned plans. Use **Confirm plan** to create the selected event.
4. Ask “Move our café hangout to Friday at 3 PM” or “Cancel the café hangout.” Review the event preview and use its confirmation button to apply the change. The existing **Scheduled events** controls also support both actions.

The [agent evaluation guide](docs/agent-evaluation.md) lists credential-free test scenarios, a live evaluation rubric, and integration limits. Starting chat without Gemini credentials explains the missing configuration. The mocked tests exercise planning and calendar changes without live accounts.

### Google Calendar smoke test

1. In Google Cloud, enable the Google Calendar API, add both accounts as OAuth test users, and register `http://localhost:8000/api/auth/callback` on the Web application client. The app requests `calendar.freebusy` and `calendar.events.owned` along with basic account identity.
2. Start both servers. Open the frontend at `http://localhost:5173` and use **Connect Google Calendar** in two separate browser profiles, one for each test account. Use the same hostname for the frontend and the OAuth callback so the browser sends the OAuth state cookie. Connect both accounts to the same running backend. SQLite stores the accounts' refresh tokens.
3. In the organizer's browser, add the other account by email. Set the event city's time zone and click **Check availability**. A conflicting private event should block time without exposing details. The app reads each connected participant's primary calendar.
4. For a read-only check, ask chat for a plan and stop at the preview. To exercise real writes, use dedicated test calendars. Confirm a proposal and verify the invitation, then reschedule and cancel it from **Scheduled events**. The automated suite covers all three writes with mocked Google responses.
5. In **Participant preferences**, click **Import Calendar preferences** to test the 90-day history flow. Gemini receives only broad activity labels. Private events, raw titles, links, notes, and attendee identities are excluded.

Calendar testing does not need a Places API key. Omit the Google OAuth credentials to use the local SQLite calendar provider.
