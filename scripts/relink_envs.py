"""엔진 환경(envs/*)의 파이썬 런처를 저장소 안 인터프리터(.uv/python)로 다시 만들고 설치 확인(env.json 의 check)을 돌린다.

  node scripts/voice.mjs uv -- run --frozen python scripts/relink_envs.py [env …]

왜: uv 가 만든 venv 의 `Scripts/python.exe` 는 기반 인터프리터 경로를 실행 파일 안에 박아 둔다(pyvenv.cfg 만 고쳐서는
안 된다 — 2026-12-02 F:→G: 이전 때 확인). `uv venv --allow-existing` 은 설치된 패키지를 두고 런처·pyvenv.cfg 만 새로 쓴다.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
from voice_server.config import LOCAL_ENV  # noqa: E402,F401  — 저장소 안 경로를 os.environ 에 건다


def main() -> None:
    uv = shutil.which("uv")
    names = sys.argv[1:] or sorted(p.name for p in (ROOT / "envs").iterdir() if (p / "pyvenv.cfg").exists())
    bad = []
    for env in names:
        d = ROOT / "envs" / env
        man = json.loads((ROOT / "engines" / "envs" / env / "env.json").read_text(encoding="utf-8"))
        r = subprocess.run([uv, "venv", "--allow-existing", "--python", man.get("python", "3.12"), str(d)],
                           capture_output=True, text=True, env=os.environ)
        if r.returncode:
            bad.append((env, "venv", r.stderr.strip()[-300:]))
            continue
        py = d / "Scripts" / "python.exe"
        base = subprocess.run([str(py), "-c", "import sys; print(sys.base_prefix)"], capture_output=True, text=True)
        ok_base = str(ROOT / ".uv" / "python").lower() in base.stdout.lower()
        chk = man.get("check")
        out = ""
        if chk and not chk.endswith(".exe"):
            c = subprocess.run([str(py), "-c", chk], capture_output=True, text=True, env={**os.environ, "PYTHONUTF8": "1"})
            out = (c.stdout.strip().splitlines() or [""])[-1] if c.returncode == 0 else "실패: " + c.stderr.strip()[-200:]
            if c.returncode:
                bad.append((env, "check", out))
        print(f"{env:11s} base={'저장소 안' if ok_base else base.stdout.strip()}  check={out or '-'}", flush=True)
        if not ok_base:
            bad.append((env, "base", base.stdout.strip()))
    print("실패:", bad if bad else "없음")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
