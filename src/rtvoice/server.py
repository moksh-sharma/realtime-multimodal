from __future__ import annotations

import json
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse

from rtvoice.config import get_settings
from rtvoice.pipeline import VoicePipeline

STATIC = Path(__file__).resolve().parents[2] / "static"

app = FastAPI(title="Realtime Multimodal Voice Pipeline")
pipeline = VoicePipeline()


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(STATIC / "index.html")


@app.get("/health")
async def health() -> dict:
    s = get_settings()
    return {"status": "ok", "mock": s.mock_backends, "e2e_budget_ms": s.e2e_budget_ms}


@app.websocket("/ws/voice")
async def voice_ws(ws: WebSocket) -> None:
    await ws.accept()
    try:
        while True:
            raw = await ws.receive_text()
            msg = json.loads(raw)
            if msg.get("type") == "ping":
                await ws.send_json({"type": "pong"})
                continue
            if msg.get("type") != "turn":
                await ws.send_json({"type": "error", "message": "expected type=turn"})
                continue

            audio_b64 = msg.get("audio")
            audio_bytes = None
            if audio_b64:
                import base64

                audio_bytes = base64.b64decode(audio_b64)

            async def on_event(ev: dict) -> None:
                await ws.send_json(ev)

            result = await pipeline.run_turn(audio_bytes, on_event=on_event)
            await ws.send_json(
                {
                    "type": "turn_complete",
                    "transcript": result.transcript,
                    "response": result.response_text,
                    "report": result.report.to_dict(),
                }
            )
    except WebSocketDisconnect:
        pass


def main() -> None:
    import uvicorn

    uvicorn.run("rtvoice.server:app", host="127.0.0.1", port=8765, reload=False)


if __name__ == "__main__":
    main()
