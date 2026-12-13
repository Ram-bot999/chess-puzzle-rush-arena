import asyncio
import json
import urllib.request

import websockets

BASE = "http://127.0.0.1:8000"
WS = "ws://127.0.0.1:8000/ws/arena"


def request(path, data=None, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(
        BASE + path,
        data=json.dumps(data).encode() if data is not None else None,
        headers=headers,
    )
    return json.load(urllib.request.urlopen(req))


async def recv_type(ws, wanted, timeout=5):
    while True:
        raw = await asyncio.wait_for(ws.recv(), timeout)
        message = json.loads(raw)
        print("recv", message.get("type"), str(message)[:300])
        if message.get("type") in wanted:
            return message


async def main():
    p1 = request("/api/auth/guest", {})
    p2 = request("/api/auth/guest", {})
    async with websockets.connect(WS) as ws1, websockets.connect(WS) as ws2:
        await ws1.send(json.dumps({"type": "create", "player_id": p1["player"]["id"], "token": p1["token"]}))
        created = await recv_type(ws1, {"created"})
        code = created["room"]
        await ws2.send(json.dumps({"type": "join", "player_id": p2["player"]["id"], "token": p2["token"], "room": code}))
        await recv_type(ws2, {"joined"})
        await ws1.send(json.dumps({"type": "start"}))
        start = await recv_type(ws1, {"start"})
        puzzle_id = start["puzzle_ids"][0]
        solution = request(f"/api/puzzles/{puzzle_id}/solution")
        await asyncio.sleep(4.2)
        await ws1.send(json.dumps({"type": "move", "move": solution["moves"][1]}))
        result = await recv_type(ws1, {"move_result", "error"})
        assert result["type"] == "move_result", result
        assert result["result"]["correct"] is True, result
        print("arena smoke ok", code, result["result"]["score"])


if __name__ == "__main__":
    asyncio.run(main())
