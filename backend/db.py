import hashlib
import json
import random
import secrets
import sqlite3
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import bcrypt

DB_PATH = Path(__file__).with_name("chess_arena.db")
PUZZLES_PATH = Path(__file__).parent / "data" / "puzzles.json"
SESSION_TTL_SECONDS = 30 * 24 * 60 * 60


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _ensure_columns(conn: sqlite3.Connection, table: str, columns: dict[str, str]) -> None:
    existing = {row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    for name, definition in columns.items():
        if name not in existing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")


def init_db() -> None:
    with connect() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS players (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                password_hash TEXT,
                is_guest INTEGER NOT NULL DEFAULT 0,
                rating INTEGER NOT NULL DEFAULT 1000,
                highest_streak INTEGER NOT NULL DEFAULT 0,
                daily_streak INTEGER NOT NULL DEFAULT 0,
                last_daily_date TEXT,
                games INTEGER NOT NULL DEFAULT 0,
                wins INTEGER NOT NULL DEFAULT 0,
                puzzles_solved INTEGER NOT NULL DEFAULT 0,
                puzzles_attempted INTEGER NOT NULL DEFAULT 0,
                best_score INTEGER NOT NULL DEFAULT 0,
                created_at REAL NOT NULL
            );

            CREATE TABLE IF NOT EXISTS sessions (
                token_hash TEXT PRIMARY KEY,
                player_id INTEGER NOT NULL REFERENCES players(id) ON DELETE CASCADE,
                created_at REAL NOT NULL,
                expires_at REAL NOT NULL
            );

            CREATE TABLE IF NOT EXISTS daily_completions (
                player_id INTEGER NOT NULL REFERENCES players(id) ON DELETE CASCADE,
                date TEXT NOT NULL,
                puzzle_id INTEGER NOT NULL,
                run_id TEXT,
                score INTEGER NOT NULL DEFAULT 0,
                completed_at REAL NOT NULL,
                PRIMARY KEY (player_id, date)
            );

            CREATE TABLE IF NOT EXISTS puzzles (
                id INTEGER PRIMARY KEY,
                fen TEXT NOT NULL,
                moves TEXT NOT NULL,
                solution_san TEXT NOT NULL,
                rating INTEGER NOT NULL,
                category TEXT NOT NULL,
                themes TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS runs (
                id TEXT PRIMARY KEY,
                player_id INTEGER NOT NULL REFERENCES players(id),
                mode TEXT NOT NULL,
                status TEXT NOT NULL,
                duration_seconds INTEGER NOT NULL,
                seed INTEGER NOT NULL,
                puzzle_ids TEXT NOT NULL,
                state TEXT NOT NULL,
                score INTEGER NOT NULL DEFAULT 0,
                mistakes INTEGER NOT NULL DEFAULT 0,
                streak INTEGER NOT NULL DEFAULT 0,
                best_streak INTEGER NOT NULL DEFAULT 0,
                puzzles_solved INTEGER NOT NULL DEFAULT 0,
                puzzles_attempted INTEGER NOT NULL DEFAULT 0,
                started_at REAL NOT NULL,
                ended_at REAL,
                reason TEXT
            );

            CREATE INDEX IF NOT EXISTS idx_players_rating ON players(rating DESC, games DESC);
            CREATE INDEX IF NOT EXISTS idx_runs_player ON runs(player_id, started_at DESC);
            CREATE INDEX IF NOT EXISTS idx_sessions_player ON sessions(player_id);
            """
        )
        _ensure_columns(conn, "players", {
            "password_hash": "TEXT",
            "is_guest": "INTEGER NOT NULL DEFAULT 0",
            "daily_streak": "INTEGER NOT NULL DEFAULT 0",
            "last_daily_date": "TEXT",
        })
        count = conn.execute("SELECT COUNT(*) FROM puzzles").fetchone()[0]
        if count == 0:
            puzzles = json.loads(PUZZLES_PATH.read_text(encoding="utf-8"))
            conn.executemany(
                "INSERT OR REPLACE INTO puzzles (id, fen, moves, solution_san, rating, category, themes) VALUES (?, ?, ?, ?, ?, ?, ?)",
                [
                    (
                        puzzle["id"],
                        puzzle["fen"],
                        json.dumps(puzzle["moves"]),
                        json.dumps(puzzle["solution_san"]),
                        puzzle["rating"],
                        puzzle["category"],
                        json.dumps(puzzle["themes"]),
                    )
                    for puzzle in puzzles
                ],
            )


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str | None) -> bool:
    if not password_hash:
        return False
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


def _player_row(row: sqlite3.Row | None) -> dict | None:
    return dict(row) if row else None


def get_player(player_id: int) -> dict | None:
    with connect() as conn:
        return _player_row(conn.execute("SELECT * FROM players WHERE id = ?", (player_id,)).fetchone())


def get_player_by_name(name: str) -> dict | None:
    with connect() as conn:
        return _player_row(conn.execute("SELECT * FROM players WHERE name = ?", (name,)).fetchone())


def public_player(player: dict | None) -> dict | None:
    if not player:
        return None
    attempted = int(player.get("puzzles_attempted") or 0)
    solved = int(player.get("puzzles_solved") or 0)
    return {
        "id": player["id"],
        "name": player["name"],
        "is_guest": bool(player.get("is_guest")),
        "rating": int(player.get("rating") or 1000),
        "highest_streak": int(player.get("highest_streak") or 0),
        "daily_streak": int(player.get("daily_streak") or 0),
        "last_daily_date": player.get("last_daily_date"),
        "games": int(player.get("games") or 0),
        "wins": int(player.get("wins") or 0),
        "puzzles_solved": solved,
        "puzzles_attempted": attempted,
        "accuracy": round((solved / attempted) * 100) if attempted else 0,
        "best_score": int(player.get("best_score") or 0),
    }


def create_registered_user(username: str, password: str) -> dict:
    clean_name = username.strip()
    with connect() as conn:
        if conn.execute("SELECT 1 FROM players WHERE name = ?", (clean_name,)).fetchone():
            raise ValueError("Username is already taken")
        cur = conn.execute(
            "INSERT INTO players (name, password_hash, is_guest, rating, created_at) VALUES (?, ?, 0, 1000, ?)",
            (clean_name, hash_password(password), time.time()),
        )
        return _player_row(conn.execute("SELECT * FROM players WHERE id = ?", (cur.lastrowid,)).fetchone())


def authenticate_user(username: str, password: str) -> dict | None:
    player = get_player_by_name(username.strip())
    if not player or player.get("is_guest") or not verify_password(password, player.get("password_hash")):
        return None
    return player


def create_guest_player() -> dict:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    with connect() as conn:
        for _ in range(20):
            name = "Guest-" + "".join(secrets.choice(alphabet) for _ in range(6))
            if not conn.execute("SELECT 1 FROM players WHERE name = ?", (name,)).fetchone():
                cur = conn.execute(
                    "INSERT INTO players (name, is_guest, rating, created_at) VALUES (?, 1, 1000, ?)",
                    (name, time.time()),
                )
                return _player_row(conn.execute("SELECT * FROM players WHERE id = ?", (cur.lastrowid,)).fetchone())
    raise RuntimeError("Could not allocate guest name")


def get_or_create_player(name: str) -> dict:
    clean_name = " ".join(name.strip().split())[:24] or "Player"
    with connect() as conn:
        row = conn.execute("SELECT * FROM players WHERE name = ?", (clean_name,)).fetchone()
        if row:
            return _player_row(row)
        cur = conn.execute(
            "INSERT INTO players (name, is_guest, rating, created_at) VALUES (?, 1, 1000, ?)",
            (clean_name, time.time()),
        )
        return _player_row(conn.execute("SELECT * FROM players WHERE id = ?", (cur.lastrowid,)).fetchone())


def create_session(player_id: int) -> str:
    token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    now = time.time()
    with connect() as conn:
        conn.execute("DELETE FROM sessions WHERE expires_at <= ?", (now,))
        conn.execute(
            "INSERT INTO sessions (token_hash, player_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
            (token_hash, player_id, now, now + SESSION_TTL_SECONDS),
        )
    return token


def get_session_player(token: str | None) -> dict | None:
    if not token:
        return None
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    with connect() as conn:
        row = conn.execute(
            """
            SELECT players.* FROM sessions
            JOIN players ON players.id = sessions.player_id
            WHERE sessions.token_hash = ? AND sessions.expires_at > ?
            """,
            (token_hash, time.time()),
        ).fetchone()
    return _player_row(row)


def delete_session(token: str | None) -> None:
    if not token:
        return
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    with connect() as conn:
        conn.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash,))


def leaderboard(limit: int = 20) -> list[dict]:
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT * FROM players
            WHERE is_guest = 0 AND games > 0
            ORDER BY rating DESC, highest_streak DESC, puzzles_solved DESC, games DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [public_player(dict(row)) for row in rows]


def get_puzzle(puzzle_id: int) -> dict | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM puzzles WHERE id = ?", (puzzle_id,)).fetchone()
        if not row:
            return None
        data = dict(row)
        data["moves"] = json.loads(data["moves"])
        data["solution_san"] = json.loads(data["solution_san"])
        data["themes"] = json.loads(data["themes"])
        return data


def all_puzzles() -> list[dict]:
    with connect() as conn:
        rows = conn.execute("SELECT id, fen, moves, solution_san, rating, category, themes FROM puzzles ORDER BY id").fetchall()
    puzzles = []
    for row in rows:
        data = dict(row)
        data["moves"] = json.loads(data["moves"])
        data["solution_san"] = json.loads(data["solution_san"])
        data["themes"] = json.loads(data["themes"])
        puzzles.append(data)
    return puzzles


def daily_puzzle_id(day: datetime.date | None = None) -> int:
    day = day or datetime.now(timezone.utc).date()
    puzzles = sorted(all_puzzles(), key=lambda puzzle: puzzle["id"])
    return puzzles[day.toordinal() % len(puzzles)]["id"]


def daily_completion_exists(player_id: int, day: datetime.date | str | None = None) -> bool:
    if isinstance(day, datetime):
        day = day.date()
    day_text = (day or datetime.now(timezone.utc).date()).isoformat() if not isinstance(day, str) else day
    with connect() as conn:
        return bool(conn.execute(
            "SELECT 1 FROM daily_completions WHERE player_id = ? AND date = ?",
            (player_id, day_text),
        ).fetchone())


def daily_status(player_id: int | None = None, day: datetime.date | None = None) -> dict:
    day = day or datetime.now(timezone.utc).date()
    puzzle_id = daily_puzzle_id(day)
    status = {
        "date": day.isoformat(),
        "puzzle_id": puzzle_id,
        "completed": False,
        "streak": 0,
        "last_daily_date": None,
        "requires_account": True,
        "can_play": False,
    }
    if not player_id:
        return status
    player = get_player(player_id)
    if not player:
        return status
    completed = daily_completion_exists(player_id, day)
    is_guest = bool(player.get("is_guest"))
    status.update({
        "completed": completed,
        "streak": int(player.get("daily_streak") or 0),
        "last_daily_date": player.get("last_daily_date"),
        "requires_account": is_guest,
        "can_play": not is_guest and not completed,
        "player": public_player(player),
    })
    return status


def select_puzzle_sequence(player_rating: int, seed: int, count: int = 36) -> list[int]:
    puzzles = all_puzzles()
    rng = random.Random(seed)
    start_rating = max(800, player_rating - 100)
    end_rating = min(2200, player_rating + 500)
    selected = []
    used = set()
    for index in range(count):
        target = start_rating + (end_rating - start_rating) * index / max(1, count - 1)
        candidates = [p for p in puzzles if p["id"] not in used]
        candidates.sort(key=lambda p: abs(p["rating"] - target) + rng.random() * 45)
        chosen = candidates[0]
        selected.append(chosen["id"])
        used.add(chosen["id"])
    return selected


def create_run(player_id: int, mode: str, duration_seconds: int, puzzle_ids: list[int], seed: int) -> str:
    from game_logic import new_puzzle_state

    run_id = uuid.uuid4().hex
    first = get_puzzle(puzzle_ids[0])
    state = new_puzzle_state(first, time.time())
    with connect() as conn:
        conn.execute(
            """
            INSERT INTO runs (id, player_id, mode, status, duration_seconds, seed, puzzle_ids, state, started_at)
            VALUES (?, ?, ?, 'active', ?, ?, ?, ?, ?)
            """,
            (run_id, player_id, mode, duration_seconds, seed, json.dumps(puzzle_ids), json.dumps(state), time.time()),
        )
    return run_id


def get_run(run_id: str) -> dict | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
    if not row:
        return None
    data = dict(row)
    data["puzzle_ids"] = json.loads(data["puzzle_ids"])
    data["state"] = json.loads(data["state"])
    return data


def save_run_state(run_id: str, state: dict, score: int | None = None, mistakes: int | None = None,
                   streak: int | None = None, best_streak: int | None = None,
                   solved: int | None = None, attempted: int | None = None) -> None:
    fields = ["state = ?"]
    values = [json.dumps(state)]
    for column, value in [
        ("score", score), ("mistakes", mistakes), ("streak", streak),
        ("best_streak", best_streak), ("puzzles_solved", solved), ("puzzles_attempted", attempted),
    ]:
        if value is not None:
            fields.append(f"{column} = ?")
            values.append(value)
    values.append(run_id)
    with connect() as conn:
        conn.execute(f"UPDATE runs SET {', '.join(fields)} WHERE id = ?", values)


def _rating_update(player: dict, puzzle_ids: list[int], state: dict) -> tuple[int, int]:
    puzzles = [get_puzzle(pid) for pid in puzzle_ids[: state.get("attempted", 0)]]
    attempted = max(1, state.get("attempted", 0))
    solved = state.get("solved", 0)
    accuracy = solved / attempted if attempted else 0
    expected_parts = [
        1 / (1 + 10 ** ((puzzle["rating"] - player["rating"]) / 400))
        for puzzle in puzzles[:attempted]
        if puzzle
    ]
    expected_accuracy = sum(expected_parts) / len(expected_parts) if expected_parts else 0.5
    rating_delta = max(-80, min(80, round(36 * (accuracy - expected_accuracy))))
    new_rating = max(400, min(2400, player["rating"] + rating_delta))
    return rating_delta, new_rating


def finish_run(run_id: str, reason: str) -> dict | None:
    run = get_run(run_id)
    if not run:
        return None
    state = run["state"]
    if state.get("finished") and run.get("status") == "completed":
        return run
    ended_at = float(state.get("ended_at") or time.time())
    state["finished"] = True
    state["ended_at"] = ended_at
    mode = run["mode"]
    rating_delta = None
    new_rating = None
    daily_result = None
    with connect() as conn:
        conn.execute(
            "UPDATE runs SET status = 'completed', state = ?, ended_at = ?, reason = ? WHERE id = ?",
            (json.dumps(state), ended_at, reason, run_id),
        )
        player = _player_row(conn.execute("SELECT * FROM players WHERE id = ?", (run["player_id"],)).fetchone())
        if player:
            new_rating = int(player.get("rating") or 1000)
            solved = int(state.get("solved") or 0)
            attempted = int(state.get("attempted") or 0)
            score = int(state.get("score") or 0)
            if mode == "daily":
                today = datetime.now(timezone.utc).date()
                today_text = today.isoformat()
                already = conn.execute(
                    "SELECT 1 FROM daily_completions WHERE player_id = ? AND date = ?",
                    (run["player_id"], today_text),
                ).fetchone()
                if already:
                    daily_result = {"date": today_text, "completed": True, "already_completed": True}
                elif solved > 0:
                    puzzle_id = run["puzzle_ids"][0] if run["puzzle_ids"] else daily_puzzle_id(today)
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO daily_completions (player_id, date, puzzle_id, run_id, score, completed_at)
                        VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (run["player_id"], today_text, puzzle_id, run_id, score, ended_at),
                    )
                    last = player.get("last_daily_date")
                    yesterday = (today - timedelta(days=1)).isoformat()
                    if last == yesterday:
                        streak = int(player.get("daily_streak") or 0) + 1
                    elif last == today_text:
                        streak = int(player.get("daily_streak") or 0)
                    else:
                        streak = 1
                    rating_delta, new_rating = _rating_update(player, run["puzzle_ids"], state)
                    conn.execute(
                        """
                        UPDATE players SET rating = ?, highest_streak = MAX(highest_streak, ?),
                            daily_streak = ?, last_daily_date = ?, games = games + 1,
                            puzzles_solved = puzzles_solved + ?, puzzles_attempted = puzzles_attempted + ?,
                            best_score = MAX(best_score, ?)
                        WHERE id = ?
                        """,
                        (
                            new_rating,
                            state.get("best_streak", 0),
                            streak,
                            today_text,
                            solved,
                            attempted,
                            score,
                            run["player_id"],
                        ),
                    )
                    daily_result = {"date": today_text, "completed": True, "streak": streak}
                else:
                    daily_result = {"date": today_text, "completed": False}
            else:
                rating_delta, new_rating = _rating_update(player, run["puzzle_ids"], state)
                conn.execute(
                    """
                    UPDATE players SET rating = ?, highest_streak = MAX(highest_streak, ?),
                        games = games + 1, puzzles_solved = puzzles_solved + ?,
                        puzzles_attempted = puzzles_attempted + ?, best_score = MAX(best_score, ?)
                    WHERE id = ?
                    """,
                    (
                        new_rating,
                        state.get("best_streak", 0),
                        solved,
                        attempted,
                        score,
                        run["player_id"],
                    ),
                )
    run = get_run(run_id)
    if rating_delta is not None:
        run["rating_delta"] = rating_delta
        run["new_rating"] = new_rating
    if daily_result:
        run["daily"] = daily_result
    return run


def record_arena_result(player_id: int, mode: str, duration_seconds: int, puzzle_ids: list[int],
                        seed: int, state: dict, score: int, reason: str) -> dict:
    run_id = uuid.uuid4().hex
    completed_state = dict(state)
    completed_state["finished"] = True
    completed_state["ended_at"] = time.time()
    with connect() as conn:
        conn.execute(
            """
            INSERT INTO runs (id, player_id, mode, status, duration_seconds, seed, puzzle_ids, state,
                              score, mistakes, streak, best_streak, puzzles_solved, puzzles_attempted,
                              started_at, ended_at, reason)
            VALUES (?, ?, ?, 'completed', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_id, player_id, mode, duration_seconds, seed, json.dumps(puzzle_ids), json.dumps(completed_state),
                score, state.get("mistakes", 0), state.get("streak", 0), state.get("best_streak", 0),
                state.get("solved", 0), state.get("attempted", 0), time.time() - duration_seconds, time.time(), reason,
            ),
        )
        player = _player_row(conn.execute("SELECT * FROM players WHERE id = ?", (player_id,)).fetchone())
        if not player:
            return {"run_id": run_id, "rating_delta": 0, "new_rating": 1000}
        rating_delta, new_rating = _rating_update(player, puzzle_ids, state)
        conn.execute(
            """
            UPDATE players SET rating = ?, highest_streak = MAX(highest_streak, ?),
                games = games + 1, wins = wins + ?, puzzles_solved = puzzles_solved + ?,
                puzzles_attempted = puzzles_attempted + ?, best_score = MAX(best_score, ?)
            WHERE id = ?
            """,
            (new_rating, state.get("best_streak", 0), 1 if reason == "win" else 0,
             state.get("solved", 0), int(state.get("attempted") or 0), score, player_id),
        )
    return {"run_id": run_id, "rating_delta": rating_delta, "new_rating": new_rating}
