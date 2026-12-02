"""음성 합성 API 단독 서비스 — voice 웹 서비스에서 「샘플 목소리로 대본 읽기」만 떼어 낸 것.

`uv run speech-api [--host 127.0.0.1] [--port 8770]`. 엔진 작업자·GPU 스케줄러·참조 세트 저장소는 voice 서버와 같은
코드(voice_server.*)를 쓰고, 데이터 폴더도 같다(VOICE_DATA_DIR) — 웹에서 만든 참조 세트가 그대로 목소리 목록이 된다.
같은 데이터 폴더로 voice-server 와 speech-api 를 함께 띄우지 않는다(GPU 스케줄러가 둘이 돼 카드 락이 갈린다).
"""
from __future__ import annotations

import os
import threading

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse

from . import models as M
from . import scheduler as S
from . import tasks as T
from .catalog import MODELS
from .config import DATA, settings
from .speech import router

app = FastAPI(title="speech-api", version=T.SERVICE["version"],
              description="OpenAI 호환 음성 합성(스트리밍) — docs/speech-api.md")
app.include_router(router)
# 브라우저가 다른 출처에서 부를 수 있게. 막으려면 SPEECH_CORS_ORIGINS 에 허용 출처를 쉼표로 적는다
_origins = [o.strip() for o in os.environ.get("SPEECH_CORS_ORIGINS", "*").split(",") if o.strip()]
app.add_middleware(CORSMiddleware, allow_origins=_origins, allow_methods=["*"], allow_headers=["*"],
                   expose_headers=["X-Speech-Id"])


@app.exception_handler(RuntimeError)
async def _rt(_, ex):
    return JSONResponse({"detail": str(ex)}, status_code=400)


@app.get("/api/health")
def health():
    return {"ok": True, "service": {**T.SERVICE, "name": "speech-api"}, "data_dir": str(DATA),
            "default_model": settings.get("default_tts_model"), "default_voice": settings.get("speech_default_voice") or None}


@app.get("/api/jobs/{jid}")
def job(jid: str):
    """목소리 만들기가 wait_s 안에 안 끝났을 때(202) 상태를 본다."""
    j = S.JOBS.get(jid)
    return j.view(with_log=True) if j else JSONResponse({"detail": "없다"}, status_code=404)


@app.get("/", include_in_schema=False)
def root():
    return RedirectResponse("/player")


@app.on_event("startup")
def _warm():
    threading.Thread(target=lambda: [M.check(k) for k in MODELS], daemon=True, name="warm-check").start()
    if os.environ.get("SPEECH_PRELOAD", "1") != "0":   # 기본 모델을 미리 실어 첫 요청의 첫 소리를 당긴다
        mid = settings.get("default_tts_model")

        def fn(job):
            w = S.acquire(job, MODELS[mid]["engine"], mid)
            S.release(job, w)
            return {"model": mid}
        S.submit(S.Job("load", f"시작 예열 {MODELS[mid]['label']}", {"model": mid}), fn)


@app.on_event("shutdown")
def _bye():
    S.shutdown_all()
