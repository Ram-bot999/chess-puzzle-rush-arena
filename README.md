# Chess Puzzle Rush Arena

A fast-paced competitive chess tactics game with solo rush modes and real-time 1v1 arena races.

## Features

- **Accounts**: username + password sign up/login with bcrypt-hashed passwords and SQLite session tokens, plus Play as Guest. Registered progress (rating, streaks, puzzles solved/attempted, accuracy, best score, daily streak) persists across logins.
- **Solo Rush**: 3-minute and 5-minute blitz runs with escalating puzzle difficulty and 3 strikes.
- **Vs. Bot**: race Rookie, Club, or Grandmaster bots with live score/streak/lives on the opponent bar.
- **Daily Challenge**: one deterministic UTC puzzle per day with consecutive-day streak tracking and replay protection.
- **1v1 Live Arena**: create/join rooms with 6-character codes; both players receive the same puzzle sequence in real time.
- **Built-in puzzle engine**: 120 curated Lichess-derived tactical puzzles across mate-in-1, mate-in-2, discovered attacks, forks, pins, and skewers.
- **Interactive board**: click-to-move and drag-and-drop, legal move highlights, last-move highlights, check indicators, captured pieces, hints (-10 seconds), and post-game review.
- **Progression**: puzzle ELO-style rating, highest streak, accuracy, personal best score, daily streak, and a registered-users-only top-20 leaderboard that starts empty.
- **Stack**: React + Vite + `chess.js` frontend; FastAPI + `python-chess` + WebSockets + SQLite backend.

## Project structure

```text
chess-puzzle-rush-arena/
├── frontend/                 # React + Vite app
│   ├── src/components/       # Board, solo game, arena, review screens
│   ├── src/api.js            # REST/WebSocket client
│   └── package.json
├── backend/
│   ├── app.py                # FastAPI routes and arena WebSocket
│   ├── db.py                 # SQLite schema, runs, ratings, leaderboard
│   ├── game_logic.py         # Server-side puzzle move verification
│   ├── data/puzzles.json     # Built-in puzzle dataset
│   ├── scripts/              # Dataset builder and WebSocket smoke test
│   └── requirements.txt
└── README.md
```

## Local setup

### Backend

```bash
cd backend
python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS/Linux
source .venv/bin/activate

pip install -r requirements.txt
uvicorn app:app --reload --host 0.0.0.0 --port 8000
```

The API will be available at `http://localhost:8000`.

### Frontend

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`.

For local development the frontend defaults to `VITE_API_URL=http://localhost:8000`. To override it, copy `frontend/.env.example` to `frontend/.env` and edit the value.

## Verification commands

```bash
# Frontend
cd frontend
npm run lint
npm run build

# Backend smoke tests
cd backend
python -m py_compile app.py db.py game_logic.py
python scripts/smoke_arena.py
```

`smoke_arena.py` expects the backend to be running on `http://127.0.0.1:8000`.

## Deployment

### Backend on Render

1. Push this repository to GitHub.
2. Create a new Render **Web Service** from the repository.
3. Set:
   - Build command: `pip install -r requirements.txt`
   - Start command: `uvicorn app:app --host 0.0.0.0 --port $PORT`
4. Add environment variable `CORS_ORIGINS` with your frontend origin, for example `https://your-user.github.io`.
5. Deploy. Render provides an HTTPS URL such as `https://chess-arena-api.onrender.com`.

SQLite is stored in `backend/chess_arena.db`. For production persistence across deploys, attach a Render persistent disk and set the working directory/database path accordingly, or migrate `db.py` to PostgreSQL.

### Frontend on GitHub Pages

1. Build with the production API URL:

   ```bash
   cd frontend
   echo VITE_API_URL=https://chess-arena-api.onrender.com > .env.production
   npm run build
   ```

2. Deploy the generated `frontend/dist` folder to GitHub Pages (for example with GitHub Actions or the `gh-pages` package).
3. Ensure the backend `CORS_ORIGINS` includes the GitHub Pages URL.

### Render full-stack alternative

You can also deploy the FastAPI backend as a Render static site by serving `frontend/dist` from FastAPI. Add this near the bottom of `backend/app.py` if you want that option:

```python
from fastapi.staticfiles import StaticFiles

app.mount("/", StaticFiles(directory="../frontend/dist", html=True), name="frontend")
```

Then build the frontend first and deploy only the backend service.

## API overview

Authenticated endpoints expect `Authorization: Bearer <session-token>` (or `X-Session-Token`). The WebSocket arena sends the token in the `create`/`join` message.

- `GET /api/health`
- `POST /api/auth/signup` / `POST /api/auth/login` / `POST /api/auth/guest` — create session token
- `POST /api/auth/logout` / `GET /api/auth/me` — session management
- `GET /api/daily` — today's deterministic puzzle, completion state, and streak
- `GET /api/leaderboard?limit=20` — registered users with completed runs only
- `GET /api/puzzles` — public puzzle metadata
- `GET /api/puzzles/{id}/solution` — solution moves for review
- `POST /api/runs/start` — start `rush3`, `rush5`, `bot_rookie`, `bot_club`, `bot_gm`, or `daily`
- `POST /api/runs/{run_id}/move` — server-verified move
- `POST /api/runs/{run_id}/hint` — costs 10 seconds
- `POST /api/runs/{run_id}/finish`
- `GET /api/runs/{run_id}/bot` — live bot progress for bot runs
- `WS /ws/arena` — real-time 1v1 rooms (requires session token)

## Puzzle dataset

The included dataset was derived from the CC0 Lichess puzzle database sample and filtered to ratings 800–2200 with legal, server-validated move lines. Move lists keep the original Lichess order: even plies are the opponent's setup/reply moves and odd plies are the human player's moves. Rebuild it with:

```bash
python backend/scripts/build_puzzle_dataset.py \
  --source /path/to/combined_puzzle_db_first_50k.ndjson.bz2 \
  --output backend/data/puzzles.json
```
