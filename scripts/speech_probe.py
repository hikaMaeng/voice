"""speech-api 실측 — 첫 소리까지 걸린 시간·전체 시간·받은 양을 재고 결과 파일을 남긴다.

  uv run python scripts/speech_probe.py --voice <id|이름> --text "…" [--format mp3] [--base http://127.0.0.1:8770] [--out out.mp3]
"""
from __future__ import annotations

import argparse
import json
import time

import httpx


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8770")
    ap.add_argument("--voice", required=True)
    ap.add_argument("--text", required=True)
    ap.add_argument("--format", default="mp3")
    ap.add_argument("--model", default="")
    ap.add_argument("--out", default="")
    ap.add_argument("--key", default="")
    a = ap.parse_args()
    h = {"Authorization": f"Bearer {a.key}"} if a.key else {}
    t0 = time.time()
    first, n, chunks = None, 0, []
    with httpx.stream("POST", a.base + "/v1/audio/speech", headers=h, timeout=600,
                      json={"model": a.model, "input": a.text, "voice": a.voice, "response_format": a.format}) as r:
        if r.status_code != 200:
            r.read()
            raise SystemExit(f"HTTP {r.status_code}: {r.text}")
        sid = r.headers.get("x-speech-id")
        for b in r.iter_bytes():
            if first is None:
                first = time.time() - t0
            n += len(b)
            chunks.append(b)
    total = time.time() - t0
    if a.out:
        open(a.out, "wb").write(b"".join(chunks))
    meta = httpx.get(f"{a.base}/v1/audio/speech/{sid}", headers=h, timeout=30).json()
    print(json.dumps({"speech_id": sid, "client_first_byte_s": round(first or -1, 3), "client_total_s": round(total, 3),
                      "bytes": n, "server_first_audio_s": meta.get("first_audio_s"), "wait_load_s": meta.get("wait_load_s"),
                      "status": meta.get("status"), "pieces": len(meta.get("pieces", [])), "device": meta.get("device"),
                      "total_s_server": meta.get("total_s"), "groups": meta.get("groups"),
                      "parts": [{"i": p["i"], "dur": p["dur"], "sent_at_s": p.get("sent_at_s"), "call_s": p["tries"][-1]["call_s"],
                                 "batch": p["tries"][-1]["batch"], "check": p["tries"][-1]["check"]}
                                for p in meta.get("parts", [])], "out": a.out}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
