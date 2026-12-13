import random
import time

import chess


def player_color_for_fen(fen: str) -> str:
    return "b" if fen.split()[1] == "w" else "w"


def blank_state(now: float | None = None) -> dict:
    return {
        "puzzle_index": 0,
        "ply_index": 0,
        "fen": "",
        "player_color": "w",
        "puzzle_started_at": now if now is not None else time.time(),
        "score": 0,
        "mistakes": 0,
        "streak": 0,
        "best_streak": 0,
        "solved": 0,
        "attempted": 0,
        "results": [],
        "hint_penalty": 0,
        "finished": False,
    }


def _push_uci(board: chess.Board, uci: str) -> tuple[str, str]:
    move = chess.Move.from_uci(uci)
    san = board.san(move)
    board.push(move)
    return san, uci


def _load_puzzle(state: dict, puzzle: dict, now: float) -> None:
    board = chess.Board(puzzle["fen"])
    moves = puzzle["moves"]
    ply_index = 0
    last_opponent = None

    while ply_index < len(moves) and ply_index % 2 == 0 and not board.is_game_over():
        try:
            san, uci = _push_uci(board, moves[ply_index])
        except (ValueError, chess.IllegalMoveError, chess.InvalidMoveError):
            break
        last_opponent = {"san": san, "uci": uci}
        ply_index += 1

    state["fen"] = board.fen()
    state["ply_index"] = ply_index
    state["player_color"] = player_color_for_fen(puzzle["fen"])
    state["puzzle_started_at"] = now
    state["last_opponent"] = last_opponent


def new_puzzle_state(puzzle: dict, now: float | None = None) -> dict:
    now = now if now is not None else time.time()
    state = blank_state(now)
    _load_puzzle(state, puzzle, now)
    return state


def _finish(state: dict, reason: str) -> None:
    state["finished"] = True
    state["finish_reason"] = reason
    state["fen"] = ""


def _advance_to_next_puzzle(state: dict, puzzle_ids: list[int], puzzles: dict[int, dict], now: float) -> None:
    state["puzzle_index"] += 1
    if state["puzzle_index"] >= len(puzzle_ids):
        _finish(state, "completed")
        return
    _load_puzzle(state, puzzles[puzzle_ids[state["puzzle_index"]]], now)


def _missed_result(state: dict, puzzle_id: int, puzzle_index: int, puzzle: dict, ply_index: int,
                   status: str, expected_san: str | None = None) -> dict:
    result = {"puzzle_id": puzzle_id, "status": status, "index": puzzle_index}
    if expected_san is not None:
        result["expected_san"] = expected_san
    state["results"].append(result)
    return result


def process_move(state: dict, puzzle_ids: list[int], puzzles: dict[int, dict], move_uci: str,
                 now: float | None = None) -> dict:
    now = now if now is not None else time.time()
    if state.get("finished"):
        return {"correct": False, "error": "game_finished"}

    puzzle_index = state["puzzle_index"]
    puzzle_id = puzzle_ids[puzzle_index]
    puzzle = puzzles[puzzle_id]
    moves = puzzle["moves"]
    sans = puzzle["solution_san"]
    ply_index = state["ply_index"]
    expected_uci = moves[ply_index] if ply_index < len(moves) else None
    first_player_ply = 1

    board = chess.Board(state["fen"])
    try:
        move = chess.Move.from_uci(move_uci.strip().lower())
        legal = move in board.legal_moves
    except (ValueError, chess.IllegalMoveError, chess.InvalidMoveError):
        move = None
        legal = False

    def wrong_payload(illegal: bool) -> dict:
        return {
            "correct": False,
            "illegal": illegal,
            "score": state["score"],
            "mistakes": state["mistakes"],
            "streak": state["streak"],
            "solved": state["solved"],
            "attempted": state["attempted"],
            "puzzle_index": state["puzzle_index"],
            "puzzle_id": puzzle_id if not state["finished"] else None,
            "fen": state["fen"],
            "finished": state["finished"],
            "finish_reason": state.get("finish_reason"),
        }

    if not legal:
        if ply_index == first_player_ply:
            state["attempted"] += 1
        state["mistakes"] += 1
        state["streak"] = 0
        _missed_result(state, puzzle_id, puzzle_index, puzzle, ply_index, "illegal")
        if state["mistakes"] >= 3:
            _finish(state, "three_strikes")
        else:
            _advance_to_next_puzzle(state, puzzle_ids, puzzles, now)
        return {**wrong_payload(True), "expected_uci": expected_uci}

    if move_uci.strip().lower() != expected_uci:
        if ply_index == first_player_ply:
            state["attempted"] += 1
        state["mistakes"] += 1
        state["streak"] = 0
        _missed_result(
            state, puzzle_id, puzzle_index, puzzle, ply_index, "missed",
            sans[ply_index] if ply_index < len(sans) else None,
        )
        if state["mistakes"] >= 3:
            _finish(state, "three_strikes")
        else:
            _advance_to_next_puzzle(state, puzzle_ids, puzzles, now)
        payload = wrong_payload(False)
        payload["expected_uci"] = expected_uci
        return payload

    player_san = board.san(move)
    board.push(move)
    elapsed = max(0, int(now - state["puzzle_started_at"]))
    streak_before = state["streak"]
    if ply_index == first_player_ply:
        state["attempted"] += 1
    points = max(40, 145 - elapsed + (puzzle["rating"] - 800) // 25 + min(streak_before, 10) * 5)
    state["score"] += points

    opponent_san = None
    opponent_uci = None
    opponent_fen = None
    next_ply = ply_index + 1
    puzzle_complete = next_ply >= len(moves)

    if not puzzle_complete and not board.is_game_over():
        try:
            opponent_san, opponent_uci = _push_uci(board, moves[next_ply])
            opponent_fen = board.fen()
        except (ValueError, chess.IllegalMoveError, chess.InvalidMoveError):
            puzzle_complete = True

    if puzzle_complete or next_ply + 1 >= len(moves):
        state["solved"] += 1
        state["streak"] += 1
        state["best_streak"] = max(state["best_streak"], state["streak"])
        state["results"].append({
            "puzzle_id": puzzle_id,
            "status": "solved",
            "index": puzzle_index,
            "solution_san": sans,
        })
        _advance_to_next_puzzle(state, puzzle_ids, puzzles, now)
    else:
        state["ply_index"] = next_ply + 1
        state["fen"] = board.fen()
        state["last_opponent"] = {"san": opponent_san, "uci": opponent_uci} if opponent_uci else state.get("last_opponent")

    return {
        "correct": True,
        "san": player_san,
        "opponent_san": opponent_san,
        "opponent_uci": opponent_uci,
        "opponent_fen": opponent_fen,
        "points": points,
        "elapsed": elapsed,
        "puzzle_complete": puzzle_complete or next_ply + 1 >= len(moves),
        "score": state["score"],
        "mistakes": state["mistakes"],
        "streak": state["streak"],
        "solved": state["solved"],
        "attempted": state["attempted"],
        "puzzle_index": state["puzzle_index"],
        "puzzle_id": puzzle_id if not state["finished"] else None,
        "fen": state["fen"],
        "finished": state["finished"],
        "finish_reason": state.get("finish_reason"),
    }


def current_hint(state: dict, puzzle_ids: list[int], puzzles: dict[int, dict]) -> dict | None:
    if state.get("finished"):
        return None
    puzzle = puzzles[puzzle_ids[state["puzzle_index"]]]
    ply = state["ply_index"]
    if ply >= len(puzzle["moves"]):
        return None
    return {"uci": puzzle["moves"][ply], "san": puzzle["solution_san"][ply]}


BOT_PROFILES = {
    "bot_rookie": {"label": "Rookie Bot", "min_seconds": 18, "max_seconds": 25, "mistake_rate": 0.16},
    "bot_club": {"label": "Club Player Bot", "min_seconds": 10, "max_seconds": 15, "mistake_rate": 0.06},
    "bot_gm": {"label": "Grandmaster Bot", "min_seconds": 4, "max_seconds": 7, "mistake_rate": 0.01},
}


def _bot_random(seed: int, *parts) -> random.Random:
    return random.Random(f"{seed}:" + ":".join(str(part) for part in parts))


def _schedule_bot_puzzle(bot: dict, now: float) -> None:
    profile = BOT_PROFILES[bot["difficulty"]]
    rng = _bot_random(bot["seed"], bot["difficulty"], bot["puzzle_index"], "solve")
    solve_seconds = rng.uniform(profile["min_seconds"], profile["max_seconds"])
    bot["current_started_at"] = now
    bot["solve_seconds"] = solve_seconds
    bot["next_action_at"] = now + solve_seconds


def initial_bot_state(mode: str, seed: int, starts_at: float, duration_seconds: int) -> dict:
    difficulty = mode if mode in BOT_PROFILES else "bot_club"
    profile = BOT_PROFILES[difficulty]
    now = starts_at
    bot = {
        "difficulty": difficulty,
        "label": profile["label"],
        "seed": seed,
        "ends_at": starts_at + duration_seconds,
        "puzzle_index": 0,
        "score": 0,
        "mistakes": 0,
        "streak": 0,
        "best_streak": 0,
        "solved": 0,
        "attempted": 0,
        "results": [],
        "finished": False,
        "finish_reason": None,
        "current_started_at": now,
        "solve_seconds": 0,
        "next_action_at": now,
    }
    _schedule_bot_puzzle(bot, now)
    return bot


def advance_bot(state: dict, puzzle_ids: list[int], puzzles: dict[int, dict], now: float) -> bool:
    bot = state.get("bot")
    if not bot or bot.get("finished"):
        return False
    changed = False
    ends_at = float(bot.get("ends_at", now))
    profile = BOT_PROFILES.get(bot.get("difficulty"), BOT_PROFILES["bot_club"])

    while not bot.get("finished"):
        if bot["puzzle_index"] >= len(puzzle_ids):
            bot["finished"] = True
            bot["finish_reason"] = "completed"
            changed = True
            break
        action_at = float(bot.get("next_action_at", now))
        limit = min(now, ends_at)
        if action_at > limit + 1e-9:
            break

        puzzle_id = puzzle_ids[bot["puzzle_index"]]
        puzzle = puzzles.get(puzzle_id)
        bot["attempted"] += 1
        mistake_roll = _bot_random(bot["seed"], bot["difficulty"], bot["puzzle_index"], "mistake").random()
        if puzzle and mistake_roll < profile["mistake_rate"]:
            bot["mistakes"] += 1
            bot["streak"] = 0
            bot["results"].append({"puzzle_id": puzzle_id, "status": "missed", "index": bot["puzzle_index"]})
        elif puzzle:
            elapsed = min(float(bot.get("solve_seconds") or profile["min_seconds"]), 60)
            streak_before = bot["streak"]
            points = max(
                40,
                145 - int(elapsed) + (puzzle["rating"] - 800) // 25 + min(streak_before, 10) * 5,
            )
            bot["score"] += points
            bot["solved"] += 1
            bot["streak"] += 1
            bot["best_streak"] = max(bot["best_streak"], bot["streak"])
            bot["results"].append({"puzzle_id": puzzle_id, "status": "solved", "index": bot["puzzle_index"]})
        else:
            bot["mistakes"] += 1
            bot["streak"] = 0

        bot["puzzle_index"] += 1
        changed = True
        if bot["mistakes"] >= 3:
            bot["finished"] = True
            bot["finish_reason"] = "three_strikes"
            break
        if bot["puzzle_index"] >= len(puzzle_ids):
            bot["finished"] = True
            bot["finish_reason"] = "completed"
            break
        _schedule_bot_puzzle(bot, action_at)

    if not bot.get("finished") and now >= ends_at:
        bot["finished"] = True
        bot["finish_reason"] = "timeout"
        changed = True
    return changed
