"""다른 기계의 voice 데이터(참조 세트·업로드·생성·전사)를 이 기계 데이터 폴더로 합친다.

  uv run python scripts/import_data.py <가져온 폴더> [--data data] [--dry-run]

<가져온 폴더> 에는 그 기계의 `voice.db`(또는 `voice_*.db`)와 `refs/ uploads/ generations/ transcripts/` 가 있다.
- 파일은 DB 에 적힌 sha256 으로 대조한 뒤에만 들인다(원격 4080x2 는 큰 파일을 읽을 때 비트가 바뀐 전례가 있다 —
  docs/usage.md 「다른 PC 이식」). 대조가 틀리면 그 항목을 건너뛰고 목록을 찍는다.
- 같은 id 가 이미 있으면 덮지 않는다(이 기계 것이 우선). 작업 기록(jobs)은 들이지 않는다.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sqlite3
from pathlib import Path

TABLES = ("refs", "uploads", "generations", "transcripts")


def sha(p: Path) -> str:
    m = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(16 << 20), b""):
            m.update(b)
    return m.hexdigest()


def expected_files(table: str, row: dict) -> list[tuple[str, str]]:
    """(폴더 안 상대 경로, 기대 sha256) — DB 에 해시가 적힌 파일만."""
    if table == "uploads" and row.get("sha256"):
        return [(row["file"], row["sha256"])]
    if table == "refs" and row.get("clip_sha256"):
        return [("clip.wav", row["clip_sha256"])]
    if table == "generations" and (row.get("output") or {}).get("sha256"):
        return [(row["output"].get("file", "output.wav"), row["output"]["sha256"])]
    return []


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("--data", default=str(Path(__file__).resolve().parents[1] / "data"))
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    src, data = Path(a.src), Path(a.data)
    sdb = next(iter(sorted(src.glob("voice*.db"))), None)
    if not sdb:
        raise SystemExit(f"{src} 에 voice*.db 가 없다")
    s = sqlite3.connect(f"file:{sdb}?mode=ro", uri=True)
    d = sqlite3.connect(str(data / "voice.db"))
    added, skipped, bad = {}, {}, []
    for t in TABLES:
        have = {r[0] for r in d.execute(f"SELECT id FROM {t}")}
        added[t] = skipped[t] = 0
        for rid, name, created, body in s.execute(f"SELECT id, name, created, data FROM {t}"):
            if rid in have:
                skipped[t] += 1
                continue
            row = json.loads(body)
            folder = src / t / rid
            wrong = [(f, h) for f, h in expected_files(t, row) if not (folder / f).exists() or sha(folder / f) != h]
            if wrong:
                bad.append((t, rid, name, [f for f, _ in wrong]))
                continue
            if not a.dry_run:
                if folder.exists():
                    shutil.copytree(folder, data / t / rid, dirs_exist_ok=True)
                with d:
                    d.execute(f"INSERT INTO {t} VALUES (?,?,?,?)", (rid, name, created, body))
            added[t] += 1
    print(json.dumps({"source_db": str(sdb), "added": added, "already_here": skipped,
                      "hash_mismatch": bad, "dry_run": a.dry_run}, ensure_ascii=False, indent=1))
    if bad:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
