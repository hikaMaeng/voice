"""시험 데이터 폴더 — 저장소 안 .tmp/voice-test-* (저장소 밖에 아무것도 남기지 않는다). 시험이 끝나면 지운다."""
from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path

_TMP = Path(__file__).resolve().parents[2] / ".tmp"
_TMP.mkdir(exist_ok=True)
_DATA = tempfile.mkdtemp(prefix="voice-test-", dir=_TMP)
os.environ["VOICE_DATA_DIR"] = _DATA
os.environ["VOICE_TEST_ENGINES"] = "1"


def pytest_sessionfinish(session, exitstatus):
    try:   # 열린 voice.db 가 있으면 Windows 에서 폴더가 지워지지 않고 남는다
        from voice_server.db import store
        store.close()
    except Exception:
        pass
    shutil.rmtree(_DATA, ignore_errors=True)
