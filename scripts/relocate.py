"""저장소를 다른 폴더로 옮긴 뒤 엔진 환경(envs/)·엔진 코드(engines/vendor/)에 박힌 옛 절대 경로를 새 경로로 바꾼다.

  <새 저장소>/.uv/python/cpython-3.12-windows-x86_64-none/python.exe scripts/relocate.py --old F:\\dev\\voice [--old-python <옛 uv python 폴더>] [--dry-run]

- 텍스트 파일(4 MB 이하, UTF-8 로 읽히는 것)만 고친다: pyvenv.cfg · .pth · 편집 설치 파인더(.py) · direct_url.json · voice-env.json 등.
- 실행 파일(.exe·.dll)에 박힌 경로는 고치지 못한다 — 목록만 찍는다(콘솔 스크립트 런처 등. 작업자는 python.exe 로 띄워 영향이 없다).
- 경로 표기 세 가지를 다 본다: 역슬래시 하나, JSON 이스케이프(역슬래시 둘), 슬래시. 드라이브 문자는 대소문자를 가리지 않는다.
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BIN = {".exe", ".dll", ".pyd", ".so", ".lib", ".pyc", ".whl", ".zip", ".gz", ".bin", ".safetensors", ".pt", ".onnx"}


def variants(old: str, new: str) -> list[tuple[re.Pattern, str]]:
    o, n = old.rstrip("\\/"), new.rstrip("\\/")
    out = []
    for sep in ("\\", "\\\\", "/"):
        oo, nn = o.replace("\\", sep), n.replace("\\", sep)
        out.append((re.compile(re.escape(oo), re.IGNORECASE), nn.replace("\\", "\\\\")))
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--old", required=True, help="옛 저장소 경로(예: F:\\dev\\voice)")
    ap.add_argument("--old-python", default="", help="옛 uv python 설치 폴더(예: C:\\Users\\me\\AppData\\Roaming\\uv\\python)")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    pats = variants(a.old, str(ROOT))
    if a.old_python:
        pats += variants(a.old_python, str(ROOT / ".uv" / "python"))
    changed, binaries = 0, []
    for base in (ROOT / "envs", ROOT / "engines" / "vendor"):
        for p in base.rglob("*"):
            if not p.is_file() or p.stat().st_size > 4 * 1024 * 1024:
                continue
            raw = p.read_bytes()
            low = raw.lower()
            if not any(k in low for k in (a.old.lower().encode(), a.old.lower().replace("\\", "/").encode(),
                                          a.old_python.lower().encode() if a.old_python else b"\x00\x00")):
                continue
            if p.suffix.lower() in BIN:
                binaries.append(str(p.relative_to(ROOT)))
                continue
            try:
                text = raw.decode("utf-8")
            except UnicodeDecodeError:
                binaries.append(str(p.relative_to(ROOT)))
                continue
            new = text
            for rx, rep in pats:
                new = rx.sub(lambda _m, r=rep: r, new)
            if new != text:
                changed += 1
                if not a.dry_run:
                    p.write_bytes(new.encode("utf-8"))
    print(f"고친 텍스트 파일 {changed}개 · 못 고친 실행 파일 {len(binaries)}개")
    for b in binaries[:40]:
        print("  (실행 파일)", b)
    if len(binaries) > 40:
        print(f"  … 외 {len(binaries) - 40}개")


if __name__ == "__main__":
    main()
