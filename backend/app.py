import asyncio
import json
import os
import random
import re
import secrets
import string
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

import db
from game_logic import advance_bot, current_hint, initial_bot_state, new_puzzle_state, process_move

DURATION_BY_MODE = {
    "rush3": 180,
    "rush5": 300,
    "arena": 180,
    "daily": 60,
    "bot_rookie": 180,
    "bot_club": 180,
    "bot_gm": 180,
}
PUZZLE_SEQUENCE_LENGTH = 36
USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{3,16}$")


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    yield


app = FastAPI(title="Chess Puzzle Rush Arena API", lifespan=lifespan)

allowed_origins = [origin.strip() for origin in os.getenv("CORS_ORIGINS", "*").split(",") if origin.strip()] or ["*"]
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=not (len(allowed_origins) == 1 and allowed_origins[0] == "*"),
    allow_methods=["*"],
    allow_headers=["*"],
)


class AuthRequest(BaseModel):
    username: str = Field(min_length=3, max_length=16)
    password: str = Field(min_length=8, max_length=72)


class RunStartRequest(BaseModel):
    player_id: int | None = None
    mode: str = "rush3"


class MoveRequest(BaseModel):
    player_id: int | None = None
    move: str = Field(min_length=4, max_length=5)


class FinishRequest(BaseModel):
    player_id: int | None = None
    reason: str = "finished"


class HintRequest(BaseModel):
    player_id: int | None = None


def public_puzzle(puzzle: dict) -> dict:
    return {
        "id": puzzle["id"],
        "fen": puzzle["fen"],
        "rating": puzzle["rating"],
        "category": puzzle["category"],
        "themes": puzzle["themes"],
    }


def puzzle_map(puzzle_ids: list[int]) -> dict[int, dict]:
    puzzles = {}
    for pid in puzzle_ids:
        puzzle = db.get_puzzle(pid)
        if puzzle:
            puzzles[pid] = puzzle
    return puzzles


def run_response(run: dict) -> dict:
    state = run["state"]
    puzzle = db.get_puzzle(run["puzzle_ids"][state["puzzle_index"]]) if not state.get("finished") and state["puzzle_index"] < len(run["puzzle_ids"]) else None
    return {
        "run_id": run["id"],
        "mode": run["mode"],
        "status": run["status"],
        "duration_seconds": run["duration_seconds"],
        "started_at": run["started_at"],
        "puzzle_ids": run["puzzle_ids"],
        "state": state,
        "puzzle": public_puzzle(puzzle) if puzzle else None,
        "rating_delta": run.get("rating_delta"),
        "new_rating": run.get("new_rating"),
        "daily": run.get("daily"),
    }


def bearer_token(request: Request) -> str | None:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return request.headers.get("x-session-token")


def require_player(request: Request, player_id: int | None = None) -> dict:
    player = db.get_session_player(bearer_token(request))
    if not player:
        raise HTTPException(status_code=401, detail="Authentication required")
    if player_id is not None and int(player_id) != player["id"]:
        raise HTTPException(status_code=403, detail="Player mismatch")
    return player


def auth_response(player: dict) -> dict:
    return {"player": db.public_player(player), "token": db.create_session(player["id"])}


def advance_bot_run(run: dict) -> dict:
    if run["status"] != "active" or not run["mode"].startswith("bot_"):
        return run
    state = run["state"]
    bot = state.get("bot")
    if not bot or bot.get("finished"):
        return run
    puzzles = puzzle_map(run["puzzle_ids"])
    if advance_bot(state, run["puzzle_ids"], puzzles, time.time()):
        db.save_run_state(run["id"], state)
        return db.get_run(run["id"]) or run
    return run


def finish_run_with_bot(run_id: str, reason: str) -> dict | None:
    run = db.get_run(run_id)
    if not run:
        return None
    run = advance_bot_run(run)
    return db.finish_run(run_id, reason)


@app.get("/api/health")
def health():
    return {"status": "ok", "puzzles": len(db.all_puzzles())}


@app.post("/api/auth/signup")
def signup(body: AuthRequest):
    username = body.username.strip()
    if not USERNAME_RE.fullmatch(username):
        raise HTTPException(status_code=400, detail="Username must be 3-16 letters, numbers, or underscores")
    try:
        player = db.create_registered_user(username, body.password)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return auth_response(player)


@app.post("/api/auth/login")
def login(body: AuthRequest):
    player = db.authenticate_user(body.username, body.password)
    if not player:
        raise HTTPException(status_code=401, detail="Invalid username or password")
    return auth_response(player)


@app.post("/api/auth/guest")
def guest():
    return auth_response(db.create_guest_player())


@app.post("/api/auth/logout")
def logout(request: Request):
    db.delete_session(bearer_token(request))
    return {"ok": True}


@app.get("/api/auth/me")
def me(request: Request):
    player = require_player(request)
    return {"player": db.public_player(player)}


@app.get("/api/leaderboard")
def leaderboard(limit: int = 20):
    return {"players": db.leaderboard(min(max(limit, 1), 100))}


@app.get("/api/daily")
def daily(request: Request):
    player = db.get_session_player(bearer_token(request))
    status = db.daily_status(player["id"] if player else None)
    puzzle = db.get_puzzle(status["puzzle_id"])
    return {
        "date": status["date"],
        "puzzle": public_puzzle(puzzle) if puzzle else None,
        "completed": status["completed"],
        "streak": status["streak"],
        "last_daily_date": status["last_daily_date"],
        "requires_account": status["requires_account"],
        "can_play": status["can_play"],
        "player": db.public_player(player) if player else None,
    }


@app.get("/api/puzzles")
def list_puzzles():
    return {"puzzles": [public_puzzle(p) for p in db.all_puzzles()]}


@app.get("/api/puzzles/{puzzle_id}")
def get_puzzle(puzzle_id: int):
    puzzle = db.get_puzzle(puzzle_id)
    if not puzzle:
        raise HTTPException(status_code=404, detail="Puzzle not found")
    return public_puzzle(puzzle)


@app.get("/api/puzzles/{puzzle_id}/solution")
def get_puzzle_solution(puzzle_id: int):
    puzzle = db.get_puzzle(puzzle_id)
    if not puzzle:
        raise HTTPException(status_code=404, detail="Puzzle not found")
    return {"id": puzzle["id"], "moves": puzzle["moves"], "solution_san": puzzle["solution_san"]}


@app.post("/api/runs/start")
def start_run(body: RunStartRequest, request: Request):
    player = require_player(request, body.player_id)
    mode = body.mode if body.mode in DURATION_BY_MODE else "rush3"
    duration = DURATION_BY_MODE[mode]

    if mode == "daily":
        if player.get("is_guest"):
            raise HTTPException(status_code=403, detail="Daily challenge requires a registered account")
        daily = db.daily_status(player["id"])
        if daily["completed"]:
            raise HTTPException(status_code=409, detail="Today's daily challenge is already completed")
        puzzle_ids = [daily["puzzle_id"]]
        seed = daily["puzzle_id"] * 100003 + player["id"]
    else:
        seed = random.SystemRandom().randrange(1, 2_000_000_000)
        puzzle_ids = db.select_puzzle_sequence(player["rating"], seed, PUZZLE_SEQUENCE_LENGTH)

    run_id = db.create_run(player["id"], mode, duration, puzzle_ids, seed)
    run = db.get_run(run_id)
    if mode.startswith("bot_"):
        puzzles = puzzle_map(run["puzzle_ids"])
        state = run["state"]
        state["bot"] = initial_bot_state(mode, run["seed"], run["started_at"], run["duration_seconds"])
        db.save_run_state(run_id, state)
        run = db.get_run(run_id)
    return run_response(run)


@app.post("/api/runs/{run_id}/move")
def submit_move(run_id: str, body: MoveRequest, request: Request):
    player = require_player(request, body.player_id)
    run = db.get_run(run_id)
    if not run or run["player_id"] != player["id"]:
        raise HTTPException(status_code=404, detail="Run not found")
    if run["status"] != "active":
        raise HTTPException(status_code=400, detail="Run is already finished")
    state = run["state"]
    penalty = state.get("hint_penalty", 0)
    if time.time() > run["started_at"] + run["duration_seconds"] - penalty + 2:
        finished = finish_run_with_bot(run_id, "timeout")
        return run_response(finished)
    puzzles = puzzle_map(run["puzzle_ids"])
    result = process_move(state, run["puzzle_ids"], puzzles, body.move)
    if state.get("finished"):
        db.save_run_state(run_id, state, state["score"], state["mistakes"], state["streak"],
                          state["best_streak"], state["solved"], state["attempted"])
        finished = finish_run_with_bot(run_id, state.get("finish_reason", "finished"))
        response = run_response(finished)
        response["last_move"] = result
        return response
    if run["mode"].startswith("bot_"):
        advance_bot_run(run)
    db.save_run_state(run_id, state, state["score"], state["mistakes"], state["streak"],
                      state["best_streak"], state["solved"], state["attempted"])
    response = run_response(db.get_run(run_id))
    response["last_move"] = result
    return response


@app.post("/api/runs/{run_id}/hint")
def hint(run_id: str, body: HintRequest, request: Request):
    player = require_player(request, body.player_id)
    run = db.get_run(run_id)
    if not run or run["player_id"] != player["id"]:
        raise HTTPException(status_code=404, detail="Run not found")
    state = run["state"]
    puzzles = puzzle_map(run["puzzle_ids"])
    hint_data = current_hint(state, run["puzzle_ids"], puzzles)
    if not hint_data:
        raise HTTPException(status_code=400, detail="No hint available")
    state["hint_penalty"] = state.get("hint_penalty", 0) + 10
    db.save_run_state(run_id, state)
    return {**hint_data, "hint_penalty": state["hint_penalty"]}


@app.post("/api/runs/{run_id}/finish")
def finish(run_id: str, body: FinishRequest, request: Request):
    player = require_player(request, body.player_id)
    run = db.get_run(run_id)
    if not run or run["player_id"] != player["id"]:
        raise HTTPException(status_code=404, detail="Run not found")
    reason = body.reason if body.reason in {"timeout", "three_strikes", "completed", "finished"} else "finished"
    finished = finish_run_with_bot(run_id, reason)
    return run_response(finished)


@app.get("/api/runs/{run_id}/bot")
def bot_state(run_id: str, request: Request):
    player = require_player(request)
    run = db.get_run(run_id)
    if not run or run["player_id"] != player["id"]:
        raise HTTPException(status_code=404, detail="Run not found")
    if not run["mode"].startswith("bot_"):
        raise HTTPException(status_code=400, detail="Run is not a bot match")
    run = advance_bot_run(run)
    return run_response(run)


rooms: dict[str, dict] = {}
ROOM_CODE_ALPHABET = string.ascii_uppercase + string.digits


def room_code() -> str:
    while True:
        code = "".join(secrets.choice(ROOM_CODE_ALPHABET) for _ in range(6))
        if code not in rooms:
            return code


def public_player_state(player: dict) -> dict:
    state = player.get("state") or {}
    return {
        "name": player["name"],
        "rating": player["rating"],
        "score": state.get("score", 0),
        "mistakes": state.get("mistakes", 0),
        "lives": max(0, 3 - state.get("mistakes", 0)),
        "streak": state.get("streak", 0),
        "best_streak": state.get("best_streak", 0),
        "solved": state.get("solved", 0),
        "attempted": state.get("attempted", 0),
        "puzzle_index": state.get("puzzle_index", 0),
        "hint_penalty": state.get("hint_penalty", 0),
        "last_opponent": state.get("last_opponent"),
        "finished": state.get("finished", False),
        "finish_reason": state.get("finish_reason"),
        "results": state.get("results", []),
    }


def player_payload(player: dict, room: dict) -> dict:
    state = player.get("state") or {}
    payload = public_player_state(player)
    base_end = room.get("base_ends_at", room.get("ends_at"))
    payload.update({
        "fen": state.get("fen", ""),
        "ply_index": state.get("ply_index", 0),
        "deadline": base_end - state.get("hint_penalty", 0) if base_end else None,
    })
    return payload


async def send_json(ws: WebSocket, payload: dict):
    await ws.send_text(json.dumps(payload))


async def broadcast(room: dict, payload: dict, exclude: str | None = None):
    for player in room["players"].values():
        if player["id"] != exclude:
            await send_json(player["ws"], payload)


async def send_personal_states(room: dict):
    opponents = []
    for player in room["players"].values():
        state = player.get("state") or {}
        opponents.append({
            "id": player["id"],
            "name": player["name"],
            "rating": player["rating"],
            "score": state.get("score", 0),
            "mistakes": state.get("mistakes", 0),
            "lives": max(0, 3 - state.get("mistakes", 0)),
            "streak": state.get("streak", 0),
            "solved": state.get("solved", 0),
            "attempted": state.get("attempted", 0),
            "puzzle_index": state.get("puzzle_index", 0),
            "finished": state.get("finished", False),
        })
    for player in room["players"].values():
        others = [p for p in opponents if p["id"] != player["id"]]
        await send_json(player["ws"], {
            "type": "state",
            "you": player_payload(player, room),
            "opponents": others,
            "puzzle_ids": room.get("puzzle_ids", []),
            "ends_at": room.get("ends_at"),
            "base_ends_at": room.get("base_ends_at"),
            "status": room["status"],
        })


def new_player_state(puzzle: dict, starts_at: float) -> dict:
    return new_puzzle_state(puzzle, starts_at)


def load_room_puzzles(room: dict) -> dict[int, dict]:
    return puzzle_map(room["puzzle_ids"])


async def finalize_room(room: dict, reason: str = "finished"):
    if room.get("finalized"):
        return
    room["finalized"] = True
    timer_task = room.get("timer_task")
    if timer_task and timer_task is not asyncio.current_task() and not timer_task.done():
        timer_task.cancel()
    room["status"] = "finished"
    players = list(room["players"].values())
    if len(players) < 2:
        for player in players:
            try:
                await send_json(player["ws"], {"type": "error", "message": "Opponent left the room"})
            except Exception:
                pass
        return

    ranked = sorted(players, key=lambda p: (p["state"]["score"], p["state"]["solved"], p["rating"]), reverse=True)
    winner = ranked[0]
    tied = len(ranked) > 1 and (ranked[0]["state"]["score"], ranked[0]["state"]["solved"]) == (ranked[1]["state"]["score"], ranked[1]["state"]["solved"])
    puzzles = load_room_puzzles(room)
    summaries = []
    for player in players:
        state = player["state"]
        player_reason = "draw" if tied else ("win" if player is winner else "loss")
        record = db.record_arena_result(
            player["player_id"], "arena", room["duration_seconds"], room["puzzle_ids"], room["seed"],
            state, state["score"], player_reason,
        )
        summaries.append({
            "id": player["id"],
            "name": player["name"],
            "score": state["score"],
            "solved": state["solved"],
            "attempted": state["attempted"],
            "best_streak": state["best_streak"],
            "mistakes": state["mistakes"],
            "result": state.get("results", []),
            "rating_delta": record["rating_delta"],
            "new_rating": record["new_rating"],
            "outcome": player_reason,
        })
    for player in players:
        own = next(s for s in summaries if s["id"] == player["id"])
        other = next(s for s in summaries if s["id"] != player["id"])
        try:
            await send_json(player["ws"], {
                "type": "game_over",
                "reason": reason,
                "winner_id": None if tied else winner["id"],
                "you": own,
                "opponent": other,
            })
        except Exception:
            pass
    asyncio.create_task(cleanup_room(room["code"], 120))


async def cleanup_room(code: str, delay: float):
    await asyncio.sleep(delay)
    room = rooms.get(code)
    if room and room.get("status") == "finished" and room.get("finalized"):
        rooms.pop(code, None)


def restart_arena_timer(room: dict):
    old_task = room.get("timer_task")
    if old_task and old_task is not asyncio.current_task() and not old_task.done():
        old_task.cancel()
    room["timer_task"] = asyncio.create_task(arena_timer(room))


async def arena_timer(room: dict):
    while room.get("status") == "playing" and not room.get("finalized"):
        deadlines = [
            room.get("base_ends_at", room.get("ends_at", time.time())) - p["state"].get("hint_penalty", 0)
            for p in room["players"].values()
            if p.get("state")
        ]
        if not deadlines:
            return
        delay = max(0, min(deadlines) - time.time())
        await asyncio.sleep(delay)
        if room.get("status") != "playing" or room.get("finalized"):
            return
        if time.time() >= min(deadlines) - 0.05:
            await finalize_room(room, "timeout")
            return


@app.websocket("/ws/arena")
async def arena_ws(websocket: WebSocket):
    await websocket.accept()
    room = None
    player = None
    try:
        while True:
            raw = await websocket.receive_text()
            try:
                message = json.loads(raw)
            except json.JSONDecodeError:
                await send_json(websocket, {"type": "error", "message": "Invalid JSON"})
                continue
            msg_type = message.get("type")

            if msg_type in {"create", "join"} and room is None:
                profile = db.get_session_player(message.get("token"))
                if not profile:
                    await send_json(websocket, {"type": "error", "message": "Sign in or play as guest first"})
                    continue
                if message.get("player_id") is not None and int(message.get("player_id")) != profile["id"]:
                    await send_json(websocket, {"type": "error", "message": "Player mismatch"})
                    continue
                if msg_type == "create":
                    code = room_code()
                    room = {
                        "code": code,
                        "status": "waiting",
                        "players": {},
                        "created_at": time.time(),
                        "finalized": False,
                        "host_id": None,
                    }
                    rooms[code] = room
                else:
                    code = str(message.get("room", "")).strip().upper()
                    room = rooms.get(code)
                    if not room or room["status"] not in {"waiting", "ready"} or len(room["players"]) >= 2:
                        await send_json(websocket, {"type": "error", "message": "Room not found or already full"})
                        room = None
                        continue
                player_number = 1
                while f"p{player_number}" in room["players"]:
                    player_number += 1
                player = {
                    "id": f"p{player_number}",
                    "ws": websocket,
                    "player_id": profile["id"],
                    "name": profile["name"],
                    "rating": profile["rating"],
                    "state": None,
                }
                room["players"][player["id"]] = player
                if room.get("host_id") is None:
                    room["host_id"] = player["id"]
                await send_json(websocket, {
                    "type": "created" if msg_type == "create" else "joined",
                    "room": room["code"],
                    "you": {"id": player["id"], "name": player["name"], "rating": player["rating"]},
                    "players": [
                        {"id": p["id"], "name": p["name"], "rating": p["rating"]}
                        for p in room["players"].values()
                    ],
                    "is_host": player["id"] == room.get("host_id"),
                    "status": room["status"],
                })
                if len(room["players"]) == 2 and room["status"] == "waiting":
                    room["status"] = "ready"
                    await broadcast(room, {
                        "type": "opponent_joined",
                        "players": [
                            {"id": p["id"], "name": p["name"], "rating": p["rating"]}
                            for p in room["players"].values()
                        ],
                        "status": room["status"],
                    })
                continue

            if room is None or player is None:
                await send_json(websocket, {"type": "error", "message": "Join or create a room first"})
                continue

            if msg_type == "start" and player["id"] == room.get("host_id") and room["status"] == "ready" and len(room["players"]) == 2:
                avg_rating = sum(p["rating"] for p in room["players"].values()) // 2
                seed = random.SystemRandom().randrange(1, 2_000_000_000)
                puzzle_ids = db.select_puzzle_sequence(avg_rating, seed, PUZZLE_SEQUENCE_LENGTH)
                puzzles = puzzle_map(puzzle_ids)
                first_puzzle = puzzles[puzzle_ids[0]]
                starts_at = time.time() + 4
                room.update({
                    "status": "playing",
                    "puzzle_ids": puzzle_ids,
                    "puzzles": puzzles,
                    "seed": seed,
                    "duration_seconds": DURATION_BY_MODE["arena"],
                    "starts_at": starts_at,
                    "ends_at": starts_at + DURATION_BY_MODE["arena"],
                    "base_ends_at": starts_at + DURATION_BY_MODE["arena"],
                })
                for p in room["players"].values():
                    p["state"] = new_player_state(first_puzzle, starts_at)
                await broadcast(room, {
                    "type": "start",
                    "puzzle_ids": puzzle_ids,
                    "starts_at": starts_at,
                    "ends_at": room["ends_at"],
                    "duration_seconds": room["duration_seconds"],
                })
                await send_personal_states(room)
                restart_arena_timer(room)
                continue

            if msg_type == "move" and room["status"] == "playing":
                if time.time() < room.get("starts_at", 0):
                    continue
                if player["state"].get("finished"):
                    continue
                deadline = room.get("base_ends_at", room.get("ends_at")) - player["state"].get("hint_penalty", 0)
                if deadline and time.time() > deadline:
                    await finalize_room(room, "timeout")
                    continue
                result = process_move(player["state"], room["puzzle_ids"], room["puzzles"], str(message.get("move", "")))
                await send_json(websocket, {"type": "move_result", "result": result})
                if player["state"].get("finished"):
                    opponent = next((p for p in room["players"].values() if p["id"] != player["id"]), None)
                    if opponent and not opponent["state"].get("finished"):
                        await finalize_room(room, player["state"].get("finish_reason", "finished"))
                    elif opponent and opponent["state"].get("finished"):
                        await finalize_room(room, "completed")
                    continue
                await send_personal_states(room)
                continue

            if msg_type == "hint" and room["status"] == "playing":
                if time.time() < room.get("starts_at", 0):
                    continue
                hint_data = current_hint(player["state"], room["puzzle_ids"], room["puzzles"])
                if not hint_data:
                    await send_json(websocket, {"type": "hint", "hint": None})
                    continue
                player["state"]["hint_penalty"] = player["state"].get("hint_penalty", 0) + 10
                restart_arena_timer(room)
                await send_json(websocket, {
                    "type": "hint",
                    "hint": {**hint_data, "hint_penalty": player["state"]["hint_penalty"]},
                })
                await send_personal_states(room)
                continue

            if msg_type == "rematch" and room["status"] == "finished":
                room["status"] = "ready"
                room["finalized"] = False
                room.pop("puzzle_ids", None)
                room.pop("puzzles", None)
                for p in room["players"].values():
                    p["state"] = None
                await broadcast(room, {"type": "rematch_waiting", "status": room["status"]})
                await send_personal_states(room)
                continue

            await send_json(websocket, {"type": "error", "message": f"Unknown message type: {msg_type}"})
    except WebSocketDisconnect:
        if room and player:
            room["players"].pop(player["id"], None)
            if room.get("host_id") == player["id"] and room["players"]:
                room["host_id"] = next(iter(room["players"]))
            if room["status"] == "playing" and len(room["players"]) == 1:
                await finalize_room(room, "opponent_left")
            elif not room["players"]:
                rooms.pop(room["code"], None)
    except Exception as exc:
        try:
            await send_json(websocket, {"type": "error", "message": str(exc)})
        except Exception:
            pass
