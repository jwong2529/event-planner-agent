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

Copy `.env.example` to `.env` and fill in your API keys:

```bash
cp .env.example .env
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