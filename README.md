# VoiceDesk AI

An AI voice receptionist for a demo clinic. A patient speaks in Hindi, English or Hinglish, and the agent checks free slots, books the appointment and confirms by voice.

All patient data in this project is fake.

**Status:** early development. Database, booking logic and a basic web page are in place.

## Setup (Windows, PowerShell)

Requirements: Python 3.11, Node.js 20.19+ or 22.12+, Docker Desktop.

```powershell
# 1. Environment file: then edit .env and replace "change-me" in both places
Copy-Item .env.example .env

# 2. Database
docker compose up -d

# 3. Backend (http://127.0.0.1:8000)
cd backend
py -3.11 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\alembic.exe upgrade head      # create tables
.venv\Scripts\python.exe -m app.seed       # load the fake demo clinic
.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

In a second terminal:

```powershell
# 4. Frontend (http://localhost:5173)
cd frontend
npm install
npm run dev
```

## Tests

Tests need the database container running. They use a separate `voicedesk_test` database, which is created automatically and wiped on every run.

```powershell
cd backend
.venv\Scripts\python.exe -m pytest
```
