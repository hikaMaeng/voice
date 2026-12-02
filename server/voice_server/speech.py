"""OpenAI 호환 음성 합성 API(스트리밍) — `POST /v1/audio/speech` · `/v1/audio/voices` · `/v1/models`.

계약은 docs/speech-api.md. 형식은 OpenAI Audio API(https://developers.openai.com/api/reference/resources/audio)를 따르고,
목소리는 OpenAI 의 고정 이름(alloy …) 대신 이 서비스의 참조 세트(refs)다 — 샘플을 올려 만들고 id 나 이름으로 고른다.

스트리밍은 문장 단위다. 대본을 문장으로 나눠 상주 작업자에 하나씩 넘기고, 한 문장이 나오면 곧바로 인코딩해 흘려보낸다.
첫 소리는 첫 문장 생성이 끝나는 시점에 나간다(Qwen3-TTS 패키지는 토큰 단위 스트리밍 생성을 열어 두지 않았다 —
`generate_voice_clone(non_streaming_mode=…)` 설명: 「스트리밍 입력을 흉내만 낼 뿐 스트리밍 생성을 켜지 않는다」).

중지: 클라이언트가 연결을 끊으면(브라우저 AbortController) 남은 문장을 만들지 않는다. 지금 만드는 한 문장은 끝까지 간다 —
작업자를 죽이면 상주 모델이 내려가 다음 요청이 수십 초 늦어진다. `POST /v1/audio/speech/{id}/cancel` 도 같은 일을 한다.
일시 중지·재개는 재생기 쪽 일이다(서버는 계속 만들어 둔다 — 문서 「브라우저 재생」).
"""
from __future__ import annotations

import asyncio
import base64
import json
import random
import re
import shutil
import struct
import subprocess
import threading
import time
from pathlib import Path

import numpy as np
import soundfile as sf
from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel

from . import audio as A
from . import scheduler as S
from . import tasks as T
from .catalog import ENGINES, MODELS, resolve_params
from .config import DATA, settings
from .db import new_id, store
from .textnorm import read_numbers

router = APIRouter()

SR = 24000                     # 내보내는 표본율 — OpenAI 의 pcm 은 24 kHz 16 bit 단일 채널
SPEECH_DIR = DATA / "speech"   # 요청마다 <id>/parts/pNN.wav + meta.json(무엇을 어떤 설정으로 만들었나)
SPEECH_KEEP = 200              # 최근 이만큼만 남긴다(넘으면 오래된 폴더부터 지운다)
# OpenAI 의 모델 이름 → 이 서비스의 기본 TTS 모델(설정 default_tts_model)
OPENAI_MODELS = {"tts-1", "tts-1-hd", "gpt-4o-mini-tts", "gpt-4o-mini-tts-2025-03-20", "gpt-4o-mini-tts-2025-12-15"}
# OpenAI 의 고정 목소리 이름 — 참조 세트가 아니므로 설정 speech_default_voice 로 보낸다
OPENAI_VOICES = {"alloy", "ash", "ballad", "coral", "echo", "fable", "onyx", "nova", "sage", "shimmer", "verse", "marin", "cedar"}
FORMATS = {   # response_format → (Content-Type, ffmpeg 출력 인자 | None = 직접 만든다)
    "mp3": ("audio/mpeg", ["-c:a", "libmp3lame", "-b:a", "128k", "-f", "mp3"]),
    "opus": ("audio/ogg", ["-c:a", "libopus", "-b:a", "64k", "-f", "ogg"]),
    "aac": ("audio/aac", ["-c:a", "aac", "-b:a", "128k", "-f", "adts"]),
    "flac": ("audio/flac", ["-c:a", "flac", "-f", "flac"]),
    "wav": ("audio/wav", None),
    "pcm": ("audio/pcm", None),
}
CONSENT_BASIS = ("self", "other_consent", "licensed", "synthetic")
# 진행 중 스트림 — 키 speech id, 범위 이 프로세스, 수명 요청 시작~스트림 종료, 상한 동시 요청 수, 지우는 쪽 _finish()
STREAMS: dict[str, "Stream"] = {}
_sl = threading.Lock()


# ───────────────────────── 글 나누기 ─────────────────────────

def split_sentences(text: str, max_len: int = 120, min_len: int = 10) -> list[str]:
    """스트리밍 단위로 나눈다 — 문장 끝(마침표·물음표·느낌표·줄바꿈). 너무 짧은 조각은 다음 것과 합치고(엔진이 짧은 글에서
    길이·억양이 흔들린다), 너무 긴 문장은 쉼표·공백에서 끊는다(첫 소리가 늦어지지 않게)."""
    raw = [s.strip() for s in re.split(r"(?<=[.!?。！？…])\s+|\n+", text.replace("\r\n", "\n")) if s.strip()]
    out: list[str] = []
    for s in raw:
        while len(s) > max_len:
            cut = max(s.rfind(c, 0, max_len) for c in (",", "，", "、", ";", " "))
            cut = cut if cut > max_len // 3 else max_len
            out.append(s[:cut + 1].strip())
            s = s[cut + 1:].strip()
        if s:
            out.append(s)
    merged: list[str] = []
    for s in out:
        if merged and (len(merged[-1]) < min_len or len(s) < min_len) and len(merged[-1]) + len(s) <= max_len:
            merged[-1] = merged[-1] + " " + s
        else:
            merged.append(s)
    return merged


def guess_language(text: str) -> str:
    if re.search(r"[가-힣]", text):
        return "ko"
    if re.search(r"[぀-ヿ]", text):
        return "ja"
    if re.search(r"[一-鿿]", text):
        return "zh"
    return "en"


# ───────────────────────── 인코딩 ─────────────────────────

def wav_header(sr: int = SR) -> bytes:
    """길이를 모르는 스트리밍 WAV 머리(RIFF·data 크기 0xFFFFFFFF — 재생기는 끝까지 읽는다)."""
    return (b"RIFF" + struct.pack("<I", 0xFFFFFFFF) + b"WAVE" + b"fmt " + struct.pack("<IHHIIHH", 16, 1, 1, sr, sr * 2, 2, 16)
            + b"data" + struct.pack("<I", 0xFFFFFFFF))


class Encoder:
    """float32 PCM(24 kHz) 을 받아 요청한 형식의 바이트로 내보낸다. pcm·wav(속도 1)는 직접, 나머지는 ffmpeg 파이프 하나로
    끝까지 이어서 인코딩한다(조각마다 새로 인코딩하면 mp3 프레임 사이에 틈·딸깍 소리가 난다)."""

    def __init__(self, fmt: str, speed: float, emit):
        self.fmt, self.emit = fmt, emit
        self.proc = None
        if FORMATS[fmt][1] is None and abs(speed - 1.0) < 1e-3:
            if fmt == "wav":
                emit(wav_header())
            return
        out_args = FORMATS[fmt][1] or (["-c:a", "pcm_s16le", "-f", "wav"] if fmt == "wav" else ["-c:a", "pcm_s16le", "-f", "s16le"])
        af = []
        if abs(speed - 1.0) >= 1e-3:   # 음높이를 지키는 속도 변경. atempo 한 단은 0.5~2.0
            s, chain = speed, []
            while s > 2.0:
                chain.append("atempo=2.0")
                s /= 2.0
            while s < 0.5:
                chain.append("atempo=0.5")
                s /= 0.5
            chain.append(f"atempo={s:.4f}")
            af = ["-af", ",".join(chain)]
        self.proc = subprocess.Popen(
            # 입력 형식 짐작(probe)을 끈다 — 켜 두면 ffmpeg 가 입력을 모아 두느라 짧은 첫 문장(0.3 s)을 다음 문장이
            # 올 때까지 내보내지 않았다(실측: 2 s 동안 0 B → 끄면 즉시 1,964 B)
            [A.ffmpeg(), "-hide_banner", "-loglevel", "error", "-probesize", "32", "-analyzeduration", "0",
             "-fflags", "+nobuffer", "-f", "s16le", "-ar", str(SR), "-ac", "1", "-i", "pipe:0",
             *af, "-ar", str(SR), "-ac", "1", *out_args, "-flush_packets", "1", "pipe:1"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)
        self.reader = threading.Thread(target=self._pump, daemon=True)
        self.reader.start()

    def _pump(self):
        while True:
            b = self.proc.stdout.read(4096)
            if not b:
                break
            self.emit(b)

    def write(self, pcm: np.ndarray) -> None:
        b = (np.clip(pcm, -1, 1) * 32767).astype("<i2").tobytes()
        if self.proc is None:
            self.emit(b)
            return
        try:
            self.proc.stdin.write(b)
        except (BrokenPipeError, OSError):
            pass

    def close(self) -> None:
        if self.proc is None:
            return
        try:
            self.proc.stdin.close()
        except OSError:
            pass
        self.reader.join(timeout=30)
        try:
            self.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.proc.kill()


def resample(w: np.ndarray, sr: int) -> np.ndarray:
    if sr == SR or not len(w):
        return w.astype(np.float32)
    n = int(round(len(w) * SR / sr))
    return np.interp(np.linspace(0, len(w) - 1, n), np.arange(len(w)), w).astype(np.float32)


# ───────────────────────── 목소리(참조 세트) ─────────────────────────

def voice_view(r: dict) -> dict:
    """OpenAI 의 audio.voice 객체 + 이 서비스가 덧붙이는 칸."""
    return {"id": r["id"], "object": "audio.voice", "type": "audio_sample", "name": r.get("name"),
            "created_at": int(r.get("created") or time.time()), "language": r.get("language"),
            "text": r.get("text"), "duration": r.get("clip_duration"),
            "consent": (r.get("consent") or {}).get("basis")}


def find_voice(v) -> dict:
    """voice 는 문자열(참조 세트 id 또는 이름, OpenAI 고정 이름은 기본 목소리로) 또는 {"id": …}."""
    key = (v.get("id") if isinstance(v, dict) else v) or ""
    key = str(key).strip()
    if not key or key in OPENAI_VOICES or key == "default":
        key = settings.get("speech_default_voice") or ""
        if not key:
            raise HTTPException(400, "목소리를 고른다 — GET /v1/audio/voices 의 id 또는 이름. "
                                     "OpenAI 고정 이름(alloy 등)은 설정 speech_default_voice 가 있을 때만 받는다")
    r = store.get("refs", key)
    if r:
        return r
    hits = [x for x in store.list("refs") if x.get("name") == key]
    if len(hits) == 1:
        return hits[0]
    if len(hits) > 1:
        raise HTTPException(400, f"이름이 같은 목소리가 {len(hits)}개다 — id 로 고른다")
    raise HTTPException(404, f"목소리가 없다: {key}")


def find_model(m: str) -> str:
    m = (m or "").strip()
    if not m or m in OPENAI_MODELS:
        m = settings.get("default_tts_model")
    if m not in MODELS or MODELS[m]["kind"] != "tts":
        raise HTTPException(404, f"TTS 모델이 없다: {m} — GET /v1/models")
    return m


# ───────────────────────── 스트림 ─────────────────────────

class Stream:
    def __init__(self, sid: str, loop: asyncio.AbstractEventLoop, maxsize: int = 0):
        self.id = sid
        self.loop = loop
        self.q: asyncio.Queue = asyncio.Queue(maxsize)
        self.stop = threading.Event()
        self.job: S.Job | None = None
        self.started = time.time()
        self.first_audio_s: float | None = None

    def put(self, item) -> None:   # 작업 스레드에서 부른다
        if item is not None and self.first_audio_s is None:
            self.first_audio_s = round(time.time() - self.started, 3)
        self.loop.call_soon_threadsafe(self.q.put_nowait, item)


def _prune() -> None:
    dirs = sorted((d for d in SPEECH_DIR.glob("*") if d.is_dir()), key=lambda d: d.name)
    for d in dirs[:-SPEECH_KEEP] if len(dirs) > SPEECH_KEEP else []:
        shutil.rmtree(d, ignore_errors=True)


def plan_groups(n: int, batch: bool, bs: int) -> list[list[int]]:
    """문장 번호를 작업자 호출 단위로 묶는다. 첫 묶음은 한 문장(첫 소리를 당긴다), 그다음은 2·4·bs 로 키운다 —
    Qwen 은 문장 하나씩이면 실시간보다 느리고(3090 실측: 4.1 s 음성에 20.8 s) 묶으면 빨라진다
    (원격 4080 실측: 48문단을 6개씩 131 s, 하나씩이면 약 690 s). 묶음을 못 하는 엔진은 하나씩."""
    if not batch or bs <= 1:
        return [[i] for i in range(n)]
    out, i, size = [], 0, 1
    while i < n:
        out.append(list(range(i, min(n, i + size))))
        i += size
        size = min(bs, size * 2)
    return out


def speech_job(job: S.Job, st: Stream, p: dict) -> dict:
    """문장 묶음마다 작업자를 부르고, 나오는 대로 순서대로 인코더에 넣는다. 끝나면 meta.json 에 재현 값을 남긴다."""
    model_id, ref = p["model_id"], p["ref"]
    eng = MODELS[model_id]["engine"]
    e = ENGINES[eng]
    params = resolve_params(eng, p.get("params") or {})
    seed = int(p["seed"]) if p.get("seed") is not None and int(p["seed"]) >= 0 else random.randint(0, 2**31 - 1)
    eng_params = {k: params[k] for k in (q["key"] for q in e["params"])}
    bs = int(eng_params.get("batch_size") or 1)
    gdir = SPEECH_DIR / st.id
    (gdir / "parts").mkdir(parents=True, exist_ok=True)
    snap = T._ref_for({"ref_id": ref["id"], "model": model_id, "job": job}, gdir)   # 참고 사본 + 엔진 참고 길이 상한 맞춤
    pieces = p["pieces"]
    enc = Encoder(p["format"], p["speed"], st.put)
    meta = {"id": st.id, "object": "speech", "model": model_id, "engine": eng, "voice": voice_view(ref), "ref": snap,
            "language": p["language"], "input": p["input"], "text_used": p["text_used"], "pieces": pieces,
            "format": p["format"], "speed": p["speed"], "seed": seed, "params": eng_params, "pause_s": p["pause_s"],
            "parts": [], "status": "running", "created": time.time()}
    pause = np.zeros(int(p["pause_s"] * SR), np.float32)
    w = None
    try:
        t0 = time.time()
        w = S.acquire(job, eng, model_id)
        meta["wait_load_s"] = round(time.time() - t0, 2)
        meta["device"] = w.gpu_indices or ["cpu"]
        groups = plan_groups(len(pieces), bool(e.get("batch")), bs)
        meta["groups"] = groups
        refp = {"audio": str(gdir / "ref" / "clip.wav"), "text": snap["text"], "language": snap["language"]}
        for g in groups:
            if st.stop.is_set():
                meta["status"] = "stopped"
                break
            job.set(stage=f"문장 {g[0] + 1}~{g[-1] + 1}/{len(pieces)}", progress=g[0] / len(pieces))
            tries = {i: [] for i in g}
            todo = list(g)
            for attempt in range(2):   # 무음·길이 이상이면 그 문장만 시드를 바꿔 한 번 더
                t1 = time.time()
                w.call("tts", {"ref": refp, "language": p["language"], "params": {**eng_params, "batch_size": len(todo)},
                               "items": [{"text": pieces[i], "out": str(gdir / "parts" / f"p{i:03d}.wav"),
                                          "seed": seed + i + 7919 * attempt} for i in todo]})
                dt = round(time.time() - t1, 2)
                bad = []
                for i in todo:
                    why = A.check_wav(gdir / "parts" / f"p{i:03d}.wav", pieces[i])
                    tries[i].append({"seed": seed + i + 7919 * attempt, "call_s": dt, "batch": len(todo), "check": why or "ok"})
                    if why:
                        bad.append(i)
                todo = bad
                if not todo:
                    break
            for i in g:
                wav, sr = A.read_mono(gdir / "parts" / f"p{i:03d}.wav")
                wav = resample(A.trim_edges(wav, sr), sr)
                if i:
                    enc.write(pause)
                enc.write(wav)
                meta["parts"].append({"i": i, "text": pieces[i], "file": f"parts/p{i:03d}.wav", "dur": round(len(wav) / SR, 3),
                                      "sent_at_s": round(time.time() - st.started, 2), "tries": tries[i]})
        else:
            meta["status"] = "ok"
    finally:
        if w is not None:
            S.release(job, w)
        enc.close()
        meta["first_audio_s"] = st.first_audio_s
        meta["total_s"] = round(time.time() - st.started, 2)
        if meta["status"] == "running":
            meta["status"] = "error"
        (gdir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        st.put(None)
    return {"speech_id": st.id, "status": meta["status"], "parts": len(meta["parts"])}


def _finish(st: Stream) -> None:
    st.stop.set()
    with _sl:
        STREAMS.pop(st.id, None)


# ───────────────────────── 요청 본문 ─────────────────────────

class SpeechBody(BaseModel):
    model: str = ""
    input: str
    voice: str | dict = ""
    instructions: str = ""          # OpenAI 호환용으로 받기만 한다 — 복제 모델은 말투 지시를 받지 않는다
    response_format: str = "mp3"
    speed: float = 1.0
    stream_format: str = "audio"    # audio | sse
    # ── 이 서비스의 확장 ──
    language: str = ""              # 비우면 글자로 짐작(한글 → ko …)
    seed: int | None = None
    pause_s: float = 0.25           # 문장 사이 쉼
    normalize_numbers: bool = True  # 한국어의 숫자를 한글 읽기로(3도 → 삼도)
    params: dict = {}               # 엔진 파라미터(GET /v1/models 의 params)


def _check_auth(req: Request) -> None:
    key = (settings.get("speech_api_key") or "").strip()
    if key and req.headers.get("authorization", "") != f"Bearer {key}":
        raise HTTPException(401, "Authorization: Bearer <speech_api_key> 가 필요하다")


@router.post("/v1/audio/speech")
async def create_speech(body: SpeechBody, req: Request):
    _check_auth(req)
    if body.response_format not in FORMATS:
        raise HTTPException(400, f"response_format 은 {', '.join(FORMATS)} 중 하나")
    if body.stream_format not in ("audio", "sse"):
        raise HTTPException(400, "stream_format 은 audio 또는 sse")
    if not 0.25 <= body.speed <= 4.0:
        raise HTTPException(400, "speed 는 0.25~4.0")
    text = body.input.strip()
    if not text:
        raise HTTPException(400, "input 이 비었다")
    if len(text) > 4096:
        raise HTTPException(400, "input 은 4096자까지(OpenAI 와 같은 상한)")
    model_id = find_model(body.model)
    ref = find_voice(body.voice)
    lang = body.language or guess_language(text)
    used = read_numbers(text) if body.normalize_numbers and lang == "ko" else text
    pieces = split_sentences(used)
    if not pieces:
        raise HTTPException(400, "읽을 글이 없다")
    sid = new_id()
    st = Stream(sid, asyncio.get_running_loop())
    p = {"model_id": model_id, "ref": ref, "language": lang, "input": text, "text_used": used, "pieces": pieces,
         "format": body.response_format, "speed": body.speed, "seed": body.seed, "pause_s": max(0.0, min(3.0, body.pause_s)),
         "params": body.params}
    job = S.Job("speech", f"음성 스트림 {ref.get('name')} — {text[:24]}", {"speech_id": sid, "model": model_id, "voice": ref["id"]})
    job.extra["speech_id"] = sid
    st.job = job
    with _sl:
        STREAMS[sid] = st
    SPEECH_DIR.mkdir(parents=True, exist_ok=True)
    _prune()
    S.submit(job, lambda j: speech_job(j, st, p))
    ctype = FORMATS[body.response_format][0]
    headers = {"X-Speech-Id": sid, "Cache-Control": "no-store", "X-Accel-Buffering": "no"}

    async def audio_stream():
        try:
            while True:
                b = await st.q.get()
                if b is None:
                    break
                yield b
        finally:   # 정상 종료든 연결 끊김(중지)이든 — 남은 문장은 만들지 않는다
            _finish(st)

    async def sse_stream():
        n = 0
        try:
            while True:
                b = await st.q.get()
                if b is None:
                    break
                n += len(b)
                yield "data: " + json.dumps({"type": "speech.audio.delta", "audio": base64.b64encode(b).decode()}) + "\n\n"
            usage = {"input_tokens": len(text), "output_tokens": 0, "total_tokens": len(text)}
            yield "data: " + json.dumps({"type": "speech.audio.done", "usage": usage}) + "\n\n"
        finally:
            _finish(st)

    if body.stream_format == "sse":
        return StreamingResponse(sse_stream(), media_type="text/event-stream", headers=headers)
    return StreamingResponse(audio_stream(), media_type=ctype, headers=headers)


@router.post("/v1/audio/speech/{sid}/cancel")
def cancel_speech(sid: str, req: Request):
    """확장: 연결을 끊지 않고 서버 쪽에서 멈춘다(지금 만드는 문장까지 보내고 끝난다)."""
    _check_auth(req)
    with _sl:
        st = STREAMS.get(sid)
    if not st:
        raise HTTPException(404, "진행 중인 스트림이 없다")
    st.stop.set()
    return {"id": sid, "stopping": True}


@router.get("/v1/audio/speech/{sid}")
def speech_meta(sid: str, req: Request):
    """확장: 끝난 요청의 재현 기록(meta.json) 또는 진행 상태."""
    _check_auth(req)
    p = SPEECH_DIR / sid / "meta.json"
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    with _sl:
        st = STREAMS.get(sid)
    if st and st.job:
        return {"id": sid, "status": "running", "job": st.job.view()}
    raise HTTPException(404, "없다")


# ───────────────────────── 목소리 API ─────────────────────────

@router.get("/v1/audio/voices")
def list_voices(req: Request):
    _check_auth(req)
    rows = sorted(store.list("refs"), key=lambda r: r.get("created") or 0)
    return {"object": "list", "data": [voice_view(r) for r in rows],
            "default": settings.get("speech_default_voice") or None}


@router.get("/v1/audio/voices/{vid}")
def get_voice(vid: str, req: Request):
    _check_auth(req)
    return voice_view(find_voice(vid))


@router.delete("/v1/audio/voices/{vid}")
def delete_voice(vid: str, req: Request):
    _check_auth(req)
    r = find_voice(vid)
    store.delete("refs", r["id"])
    shutil.rmtree(T.REFS / r["id"], ignore_errors=True)
    return {"id": r["id"], "object": "audio.voice", "deleted": True}


@router.post("/v1/audio/voices")
def create_voice(req: Request, name: str = Form(...), audio_sample: UploadFile = File(...), consent: str = Form(...),
                 text: str = Form(""), language: str = Form(""), start: float | None = Form(None),
                 end: float | None = Form(None), wait_s: float = Form(600)):
    """샘플(음성·영상 파일)에서 목소리를 만든다. OpenAI 는 consent 에 동의 녹음 id 를 받지만, 이 서비스는 근거를 받는다:
    self(본인) · other_consent(당사자 동의) · licensed(사용 허락) · synthetic(합성 음성).
    text 를 비우면 ASR 로 받아 적고 8~15 s 구간을 고른다. start·end(초)를 주면 그 구간을 쓴다."""
    _check_auth(req)
    if consent not in CONSENT_BASIS:
        raise HTTPException(400, f"consent 는 {', '.join(CONSENT_BASIS)} 중 하나 — 남의 목소리는 당사자 동의가 있어야 한다")
    data = audio_sample.file.read()
    if not data:
        raise HTTPException(400, "빈 파일")
    if len(data) > 1024 * 1024 * 1024:
        raise HTTPException(400, "1 GiB 를 넘는 파일")
    up = T.save_upload(audio_sample.filename or "sample", data)
    manual = bool(text.strip()) and bool(language)
    params = {"upload_id": up["id"], "name": name, "mode": "manual" if manual else "auto", "language": language,
              "text": text, "start": start, "end": end, "asr_model": "", "asr_params": {},
              "consent": {"basis": consent, "agreed": True, "note": "speech API"}}
    if manual and (start is None or end is None):
        params.update({"start": None, "end": None})
    job = S.submit(S.Job("ref", f"목소리 {name}", params), T.ref_job)
    t0 = time.time()
    while job.finished is None and time.time() - t0 < wait_s:
        time.sleep(0.25)
    if job.finished is None:
        return JSONResponse({"object": "job", "job_id": job.id, "status": job.status,
                             "detail": "아직 만드는 중 — GET /api/jobs/{job_id} 로 확인"}, status_code=202)
    if job.status != "done":
        raise HTTPException(400, f"목소리를 못 만들었다: {job.error or job.status}")
    return voice_view(store.get("refs", job.result["ref_id"]))


@router.get("/player", include_in_schema=False)
def player():
    """스트리밍 재생 예제(MP3+MediaSource · PCM+Web Audio, 일시 정지·재개·중지)."""
    from fastapi.responses import HTMLResponse
    return HTMLResponse((Path(__file__).parent / "static" / "speech_player.html").read_text(encoding="utf-8"))


# ───────────────────────── 모델·예열 ─────────────────────────

@router.get("/v1/models")
def list_models(req: Request):
    _check_auth(req)
    from . import envs
    from . import models as M
    out = []
    for mid, m in MODELS.items():
        if m["kind"] != "tts" or ENGINES[m["engine"]].get("test"):
            continue
        env = ENGINES[m["engine"]]["env"]
        out.append({"id": mid, "object": "model", "owned_by": "local", "label": m["label"], "engine": m["engine"],
                    "languages": ENGINES[m["engine"]].get("languages"), "license": m.get("license"),
                    "commercial": m.get("commercial"), "env_installed": bool(envs.status(env).get("installed")),
                    "weights_ready": M.check_cached(mid).get("ok"),
                    "default": mid == settings.get("default_tts_model")})
    return {"object": "list", "data": out}


class Warmup(BaseModel):
    model: str = ""


@router.post("/v1/audio/warmup")
def warmup(body: Warmup, req: Request):
    """확장: 모델을 미리 실어 둔다(첫 요청의 첫 소리가 모델 싣기만큼 늦어지지 않게). 실린 뒤 상주 한도(idle_unload_min)까지 남는다."""
    _check_auth(req)
    mid = find_model(body.model)

    def fn(job):
        w = S.acquire(job, MODELS[mid]["engine"], mid)
        S.release(job, w)
        return {"model": mid}
    return S.submit(S.Job("load", f"예열 {MODELS[mid]['label']}", {"model": mid}), fn).view()
