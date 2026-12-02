"""`uv run speech-api [--host 127.0.0.1] [--port 8770]` — 음성 합성 API 단독 서비스(docs/speech-api.md)."""
from __future__ import annotations

import argparse
import os


def main() -> None:
    ap = argparse.ArgumentParser(prog="speech-api")
    ap.add_argument("--host", default=os.environ.get("SPEECH_HOST", "127.0.0.1"))
    ap.add_argument("--port", type=int, default=int(os.environ.get("SPEECH_PORT", "8770")))
    a = ap.parse_args()
    import uvicorn
    uvicorn.run("voice_server.speech_app:app", host=a.host, port=a.port, log_level="info")


if __name__ == "__main__":
    main()
