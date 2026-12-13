import argparse
import bz2
import json
from pathlib import Path

import chess

CATEGORY_THEMES = {
    "mate-in-1": "mateIn1",
    "mate-in-2": "mateIn2",
    "discovered-attack": "discoveredAttack",
    "fork": "fork",
    "pin": "pin",
    "skewer": "skewer",
}
QUOTAS = {
    "mate-in-1": 20,
    "mate-in-2": 22,
    "discovered-attack": 18,
    "fork": 24,
    "pin": 18,
    "skewer": 18,
}


def validate_puzzle(fen: str, moves: list[str]) -> tuple[bool, list[str]]:
    board = chess.Board(fen)
    if not board.is_valid():
        return False, []
    sans = []
    try:
        for uci in moves:
            move = chess.Move.from_uci(uci)
            if move not in board.legal_moves:
                return False, []
            sans.append(board.san(move))
            board.push(move)
    except (ValueError, chess.IllegalMoveError, chess.InvalidMoveError):
        return False, []
    return True, sans


def choose_spread(candidates: list[dict], count: int) -> list[dict]:
    candidates = sorted(candidates, key=lambda item: (item["rating"], item["fen"]))
    if len(candidates) <= count:
        return candidates
    indexes = [round(i * (len(candidates) - 1) / (count - 1)) for i in range(count)]
    chosen = []
    seen = set()
    for index in indexes:
        candidate = candidates[index]
        key = (candidate["fen"], tuple(candidate["moves"]))
        if key not in seen:
            chosen.append(candidate)
            seen.add(key)
    return chosen


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--scan-lines", type=int, default=1500)
    args = parser.parse_args()

    candidates = {category: [] for category in QUOTAS}
    opener = bz2.open(args.source, "rt", encoding="utf-8") if args.source.suffix == ".bz2" else args.source.open("r", encoding="utf-8")
    try:
        for line_number, line in enumerate(opener):
            if line_number >= args.scan_lines:
                break
            try:
                puzzle = json.loads(line)["puzzle"]
                fen = puzzle["FEN"]
                moves = puzzle["Moves"].split()
                rating = int(puzzle["Rating"])
                themes = set(puzzle.get("Themes", "").split())
            except (KeyError, TypeError, ValueError, json.JSONDecodeError):
                continue
            if not (800 <= rating <= 2200) or not (1 <= len(moves) <= 6):
                continue
            valid, sans = validate_puzzle(fen, moves)
            if not valid:
                continue
            for category, theme in CATEGORY_THEMES.items():
                if theme in themes:
                    candidates[category].append(
                        {
                            "fen": fen,
                            "moves": moves,
                            "solution_san": sans,
                            "rating": rating,
                            "category": category,
                            "themes": sorted(themes),
                            "source_id": puzzle.get("PuzzleId", ""),
                        }
                    )
                    break
    finally:
        opener.close()

    selected = []
    for category, quota in QUOTAS.items():
        selected.extend(choose_spread(candidates[category], quota))

    if len(selected) < 120:
        raise SystemExit(f"Only found {len(selected)} valid categorized puzzles")

    selected = selected[:120]
    for index, puzzle in enumerate(selected, start=1):
        puzzle["id"] = index
        puzzle.pop("source_id", None)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(selected, indent=2) + "\n", encoding="utf-8")
    counts = {category: sum(p["category"] == category for p in selected) for category in QUOTAS}
    print(f"Wrote {len(selected)} puzzles to {args.output}")
    print(counts)


if __name__ == "__main__":
    main()
