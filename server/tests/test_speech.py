"""음성 합성 API(/v1) 시험 — 모의 엔진으로 스트리밍·형식·목소리·중지를 본다. GPU·가중치 없이 돈다."""
from __future__ import annotations

import base64
import io
import json
import os
import tempfile
import time

os.environ.setdefault("VOICE_DATA_DIR", tempfile.mkdtemp(prefix="voice-test-"))
os.environ["VOICE_TEST_ENGINES"] = "1"
os.environ["SPEECH_PRELOAD"] = "0"

import numpy as np  # noqa: E402
import pytest  # noqa: E402
import soundfile as sf  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from voice_server.config import settings  # noqa: E402
from voice_server.speech import SPEECH_DIR, split_sentences  # noqa: E402
from voice_server.speech_app import app  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def voice(client):
    sr = 24000
    t = np.arange(int(sr * 10)) / sr
    y = (0.3 * np.sin(2 * np.pi * 180 * t)).astype(np.float32)
    buf = io.BytesIO()
    sf.write(buf, y, sr, format="WAV")
    r = client.post("/v1/audio/voices", data={"name": "시험 목소리", "consent": "self", "text": "시험 전사문입니다", "language": "ko"},
                    files={"audio_sample": ("sample.wav", buf.getvalue(), "audio/wav")})
    assert r.status_code == 200, r.text
    v = r.json()
    assert v["object"] == "audio.voice" and v["type"] == "audio_sample" and v["consent"] == "self"
    return v


def test_split_sentences():
    assert split_sentences("첫째. 둘째 문장입니다! 셋째?") == ["첫째. 둘째 문장입니다!", "셋째?"] or \
        split_sentences("첫째. 둘째 문장입니다! 셋째?")[0].startswith("첫째")
    long = "가" * 300
    assert all(len(x) <= 121 for x in split_sentences(long))
    assert split_sentences("  \n ") == []


def test_voice_requires_consent(client):
    r = client.post("/v1/audio/voices", data={"name": "x", "consent": "nope"},
                    files={"audio_sample": ("a.wav", b"RIFF", "audio/wav")})
    assert r.status_code == 400


def test_list_and_get_voice(client, voice):
    lst = client.get("/v1/audio/voices").json()
    assert lst["object"] == "list" and voice["id"] in [v["id"] for v in lst["data"]]
    assert client.get(f"/v1/audio/voices/{voice['id']}").json()["name"] == "시험 목소리"
    assert client.get("/v1/audio/voices/시험 목소리").json()["id"] == voice["id"]   # 이름으로도 고른다


def _speech(client, v, **kw):
    body = {"model": "mock-tts", "input": "첫 번째 문장을 읽습니다. 두 번째 문장을 읽습니다. 세 번째 문장을 읽습니다.", "voice": v["id"]} | kw
    return client.post("/v1/audio/speech", json=body)


def test_pcm_stream(client, voice):
    r = _speech(client, voice, response_format="pcm")
    assert r.status_code == 200 and r.headers["content-type"].startswith("audio/pcm")
    sid = r.headers["x-speech-id"]
    pcm = np.frombuffer(r.content, "<i2")
    assert len(pcm) > 24000   # 문장 셋 + 쉼 — 1초보다 길다
    meta = client.get(f"/v1/audio/speech/{sid}").json()
    assert meta["status"] == "ok" and len(meta["parts"]) == 3 and meta["format"] == "pcm"
    assert meta["first_audio_s"] is not None and meta["seed"] >= 0


def test_wav_and_mp3(client, voice):
    w = _speech(client, voice, response_format="wav")
    assert w.content[:4] == b"RIFF" and w.content[8:12] == b"WAVE"
    m = _speech(client, voice, response_format="mp3")
    assert m.headers["content-type"] == "audio/mpeg"
    assert m.content[:3] == b"ID3" or (m.content[0] == 0xFF and m.content[1] & 0xE0 == 0xE0)
    assert len(m.content) > 4000


def test_speed_changes_length(client, voice):
    a = len(_speech(client, voice, response_format="pcm", seed=1).content)
    b = len(_speech(client, voice, response_format="pcm", seed=1, speed=2.0).content)
    assert 0.4 * a < b < 0.65 * a


def test_sse(client, voice):
    r = _speech(client, voice, response_format="pcm", stream_format="sse")
    assert r.headers["content-type"].startswith("text/event-stream")
    ev = [json.loads(l[6:]) for l in r.text.splitlines() if l.startswith("data: ")]
    assert ev[-1]["type"] == "speech.audio.done" and "usage" in ev[-1]
    deltas = [e for e in ev if e["type"] == "speech.audio.delta"]
    assert deltas and sum(len(base64.b64decode(e["audio"])) for e in deltas) > 24000


def test_errors(client, voice):
    assert _speech(client, voice, response_format="xyz").status_code == 400
    assert _speech(client, voice, voice="없는 목소리").status_code == 404
    assert _speech(client, voice, input="  ").status_code == 400
    assert _speech(client, voice, speed=9).status_code == 400
    assert client.post("/v1/audio/speech", json={"model": "없는모델", "input": "가", "voice": voice["id"]}).status_code == 404


def test_openai_voice_name_uses_default(client, voice):
    settings.update({"speech_default_voice": ""})
    assert _speech(client, voice, voice="alloy").status_code == 400
    settings.update({"speech_default_voice": voice["id"]})
    try:
        assert _speech(client, voice, voice="alloy", response_format="pcm").status_code == 200
    finally:
        settings.update({"speech_default_voice": ""})


@pytest.fixture(scope="module")
def live(client):
    """진짜 HTTP 서버(uvicorn) — TestClient 는 응답을 끝까지 모아서 돌려주므로 스트리밍·연결 끊김을 못 본다."""
    import socket
    import threading
    import uvicorn
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", lifespan="off"))
    th = threading.Thread(target=server.run, daemon=True)
    th.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    th.join(timeout=10)


def _wait_meta(sid):
    p = SPEECH_DIR / sid / "meta.json"
    for _ in range(200):
        if p.exists():
            return json.loads(p.read_text(encoding="utf-8"))
        time.sleep(0.1)
    raise AssertionError("meta.json 이 안 생겼다")


LONG = " ".join(f"{i}번째 문장을 길게 읽습니다." for i in range(40))


def test_live_stream_first_chunk_before_end(live, voice):
    import httpx
    t0 = time.time()
    with httpx.stream("POST", live + "/v1/audio/speech", timeout=60,
                      json={"model": "mock-tts", "input": LONG, "voice": voice["id"], "response_format": "pcm",
                            "params": {"delay_s": 0.1}}) as r:
        it = r.iter_bytes()
        first = next(it)
        t_first = time.time() - t0
        rest = b"".join(it)
        t_all = time.time() - t0
    assert first and rest
    assert t_first < t_all / 3   # 첫 조각이 전체가 끝나기 훨씬 전에 온다(문장 40개 × 0.1 s)


def test_live_disconnect_stops(live, voice):
    """브라우저의 중지 = 연결 끊기 → 남은 문장을 만들지 않는다."""
    import httpx
    with httpx.stream("POST", live + "/v1/audio/speech", timeout=60,
                      json={"model": "mock-tts", "input": LONG, "voice": voice["id"], "response_format": "pcm",
                            "params": {"delay_s": 0.2}}) as r:
        sid = r.headers["x-speech-id"]
        it = r.iter_bytes()
        next(it)   # 첫 조각만 받고 with 를 나가며 연결을 끊는다
    meta = _wait_meta(sid)
    assert meta["status"] == "stopped" and len(meta["parts"]) < 10 < len(meta["pieces"])


def test_live_cancel_api(live, voice):
    import httpx
    with httpx.stream("POST", live + "/v1/audio/speech", timeout=60,
                      json={"model": "mock-tts", "input": LONG, "voice": voice["id"], "response_format": "mp3",
                            "params": {"delay_s": 0.2}}) as r:
        sid = r.headers["x-speech-id"]
        it = r.iter_bytes()
        next(it)
        assert httpx.post(f"{live}/v1/audio/speech/{sid}/cancel").json()["stopping"] is True
        b"".join(it)   # 지금 만드는 문장까지 보내고 닫힌다
    meta = _wait_meta(sid)
    assert meta["status"] == "stopped" and len(meta["parts"]) < 10


def test_api_key(client, voice):
    settings.update({"speech_api_key": "k1"})
    try:
        assert client.get("/v1/audio/voices").status_code == 401
        assert client.get("/v1/audio/voices", headers={"Authorization": "Bearer k1"}).status_code == 200
    finally:
        settings.update({"speech_api_key": ""})


def test_models_and_player(client):
    ms = client.get("/v1/models").json()
    assert ms["object"] == "list" and any(m["id"] == "qwen3-tts-1.7b-base" for m in ms["data"])
    p = client.get("/player")
    assert p.status_code == 200 and 'data-testid="play"' in p.text
