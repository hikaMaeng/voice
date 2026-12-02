# 설치 · 실행

필요: Node 20+, uv, Git. (Windows 에서 X-Voice 의 eSpeak 은 MSI 를 **풀기만** 한다 — 시스템 설치 없음.)
ZONOS3-Mini 엔진 환경을 설치하려면 Rust 툴체인(cargo)도 있어야 한다 — 텍스트 정규화기를 그 자리에서 빌드한다.

| 명령 | 하는 일 |
|---|---|
| `npm run deploy` | `uv sync --frozen` → `web` 의 `npm ci` → 웹 빌드 → 이전 서버(PID 파일) 트리째 종료·포트 해제 확인 → 새 서버 백그라운드 기동 → `/api/health` 확인 → 대시보드 컨테이너 `docker compose down --remove-orphans` · `up -d` |
| `npm start` | 서버를 앞에서 실행(Ctrl+C 로 끝) — 웹이 이미 빌드돼 있어야 한다 |
| `npm run stop` · `npm run status` | 백그라운드 서버와 대시보드 컨테이너 종료 / 상태 |
| `npm run setup` · `npm run build` | 의존성만 / 웹 빌드만 |
| `npm run test:unit` · `npm run test:e2e` | pytest(모의 엔진) / Playwright(배포된 서버, 브라우저는 `.cache/ms-playwright` 에 받는다) |

환경 변수: `VOICE_PORT`(8765) · `VOICE_HOST`(127.0.0.1 — 다른 기계에서 열려면 0.0.0.0) · `VOICE_DATA_DIR`(./data) · `VOICE_ENVS_DIR`(./envs) ·
`VOICE_DASHBOARD_PORT`(8780) · `VOICE_TEST_ENGINES=1`(모의 엔진 표시) · `VOICE_EXTERNAL_PATHS=1`(아래 「저장소 밖에 쓰지 않는다」를 끈다).

웹 화면은 Docker 컨테이너 `voice-dashboard`(공용 이미지 `nginx:1.27-alpine`)가 `http://127.0.0.1:8780` 으로 서빙한다.
컨테이너는 `web/dist` 와 `docker/dashboard/default.conf.template` 을 읽기 전용으로 마운트한다. `/api` 는 `host.docker.internal:8765` 의 서버로 넘긴다.
서버와 엔진 작업자는 GPU 를 바로 쓰려고 컨테이너 밖(네이티브)에서 돈다. Docker 가 없는 기계에서는 대시보드를 건너뛰고 서버 주소(8765)로 웹을 연다.

## 폴더 구조

저장소 폴더 하나에 코드 · 실행 자원 · 데이터가 다 들어 있다(2026-12-02 사용자 지시 「g드라이브의 프로젝트 폴더외엔 어디에도 관련 파일이 존재해서는 안된다」).
예외는 모델 가중치 하나로, NAS(`model_root`)에 둔다.

| 폴더 | 내용 | git | 지워도 되나 |
|---|---|---|---|
| `server/` · `web/src/` · `engines/adapters/` · `engines/runtime/` | 서버 · 웹 · 엔진 어댑터 · 작업자 코드 | 추적 | 아니오 |
| `engines/envs/<env>/` | 엔진 환경 설치 정의(`env.json`, 고정 목록) | 추적 | 아니오 |
| `docker/` · `docker-compose.yml` | 대시보드 컨테이너(nginx 설정 틀) | 추적 | 아니오 |
| `scripts/` | `voice.mjs`(배포 · 시험 진입점), `import_data.py`, `speech_probe.py`, `relocate.py` · `relink_envs.py`(폴더 옮긴 뒤) | 추적 | 아니오 |
| `docs/` · `tests/` | 문서 · 시험 코드 · 시험 계획과 보고 | 추적 | 아니오 |
| `envs/<env>/` | 엔진별 uv 환경(설치하면 생김, 합쳐 수십 GB) | 제외 | 다시 설치해야 함 |
| `engines/vendor/` | 엔진 코드 저장소 · 실행 파일(설치 때 받음) | 제외 | 다시 설치해야 함 |
| `data/` | 참조 세트 · 업로드 · 생성 결과 · `voice.db` · 로그 | 제외 | **아니오**(사용자 데이터) |
| `.venv/` · `node_modules/` · `web/node_modules/` · `web/dist/` | 서버 환경 · Node 의존성 · 웹 빌드 | 제외 | `npm run deploy` 가 다시 만듦 |
| `.uv/` | uv 의 파이썬 인터프리터(`python/`)와 캐시(`cache/`) | 제외 | `python/` 은 아니오(`envs` 가 기댄다), `cache/` 는 예 |
| `.cache/` | HF · torch · nltk · modelscope · npm · Playwright 브라우저 캐시 | 제외 | 예(다시 받음) |
| `.tmp/` | 임시 파일(시험 데이터 폴더 · pytest 캐시 포함) | 제외 | 예(서버가 꺼져 있을 때) |
| `tests/e2e/.artifacts/` | Playwright 결과 · 스크린샷 | 제외 | 예 |

`data/` 의 하위 폴더는 DB 행과 짝이다. 참조 세트 만들기 · TTS 생성이 기록 전에 실패하거나 취소되면 그 작업이 만든 폴더도 지운다(`tasks._drop_on_error`).

## 첫 사용

1. **설정** — 쓸 GPU 를 고른다(예: 이 PC 는 RTX 3090 만 체크). 모델 루트 확인.
2. **모델 관리** — 쓸 엔진의 「환경 설치」(엔진마다 수 GB, 한 번) → 모델 「받기」 또는 「위치 지정」(이미 받은 폴더).
3. **TTS** — 참고 음성 올리기 → 자동/직접 → 동의 근거 → 참조 세트 저장 → 대본·옵션 → 생성.
4. **ASR** — 파일 → 모델 → 실행 → 타임라인 확인·수정 → SRT 내려받기.

## 모델 위치

기본 모델 루트: Windows 에서 `S:\models` → 없으면 `N:\models` → 없으면 `data/models`. 같은 NAS 공유(`\\192.168.0.13\file-station\models`)가
데스크톱 세션에서는 S:, SSH 세션에서는 전역 SMB 로 붙인 N: 로 보인다. 폴더 규약 `<루트>\<owner>\<repo>`(HF 저장소 이름 그대로).
받기는 `snapshot_download(local_dir=…)` 로 평범한 폴더에 받는다(HF 캐시 구조 아님 — 옮기기·위치 지정이 쉽다).

## 운영 방식(2026-11-02 사용자 지시)

| 역할 | 기계 | 방법 |
|---|---|---|
| 코드 수정·관리 | 개발 PC(`G:\voice`) | 커밋 → `git push origin main`(https://github.com/hikaMaeng/voice) |
| 서버 실행·실제 시험(GPU) | 원격 4080x2(`D:\voice`) | `git pull` → `npm run deploy`(아래) |
| 개발 PC 서비스 | 개발 PC(`G:\voice`) | `npm run deploy` → 웹 `http://127.0.0.1:8780`(Docker 대시보드), 서버 8765(네이티브) |
| 시험 브라우저 | 개발 PC | Chrome·Playwright |

저장소는 2026-12-02 `F:\dev\voice` 에서 `G:\voice` 로 옮겼다. 옛 폴더는 2026-12-03 지웠다.
2026-12-03 사용자 지시 「이 pc의 도커에서 서빙해」 · 「보이스 구동엔진 자체만 네이티브인거지」에 따라 개발 PC 도 웹은 컨테이너로, 서버와 엔진은 네이티브로 띄운다.
음성 합성 API(speech-api)는 2026-12-02 사용자 지시 「이 서비스는 이 pc에 구현한다」에 따라 개발 PC 에서 `npm run speech:deploy`(8770)로 띄운다.
사용법은 [speech-api.md](speech-api.md). 같은 데이터 폴더로 두 서버를 함께 띄우지 않는다.

원격 배포(PowerShell, uv 가 PATH 밖에 있다):

```powershell
$env:PATH='D:\wanrender\bin;'+$env:PATH; $env:VOICE_HOST='0.0.0.0'; cd D:\voice; git pull; npm run deploy
```

SSH 로 배포하면 서버가 세션과 함께 죽지 않게 `scripts/voice.mjs` 가 WMI(`Win32_Process.Create`)로 세션 밖에서 띄운다.
원격은 SSH 세션에서 S: 가 안 보여 모델 루트가 `N:\models`(같은 NAS 공유)로 잡힌다.

## 다른 PC 로 이식

저장소를 받아 `npm run deploy` 하고, 엔진 환경은 그 PC 에서 웹으로 새로 설치한다(환경 폴더 복사 금지 — uv 실행기가 만든 기계의 Python 경로를 박아 둔다).
데이터(참조 세트·업로드·생성·전사)는 그 기계의 `data/` 와 `voice.db` 를 받아 `uv run python scripts/import_data.py <받은 폴더>` 로 합친다.
DB 에 적힌 sha256 으로 파일을 대조하고, 같은 id 는 덮지 않는다(`--dry-run` 으로 먼저 본다).
SSH 로 띄울 때는 `VOICE_HOST=0.0.0.0` 이면 LAN 에서 열 수 있다. 원격 4080x2 이식 기록은 `tests/reports/` 를 본다.

## 같은 PC 에서 폴더 옮기기

엔진 환경(수십 GB)을 다시 설치하지 않고 저장소 폴더째 옮길 때 쓴다. 2026-12-02 `F:\dev\voice` → `G:\voice` 이전에 썼다.

1. 서버를 끄고(`npm run stop`) 폴더를 통째로 옮긴다.
2. 환경과 엔진 코드에 박힌 옛 절대 경로를 바꾼다. 먼저 `--dry-run` 으로 본다.
   `<새 폴더>\.uv\python\cpython-3.12-windows-x86_64-none\python.exe scripts\relocate.py --old <옛 폴더>`
3. 각 환경의 파이썬 런처를 새 인터프리터로 다시 만들고 설치 확인을 돌린다.
   `node scripts/voice.mjs uv -- run --frozen python scripts/relink_envs.py`
4. 새 폴더에서 `npm run deploy` 한 뒤 옛 폴더를 지운다.

## 명령줄 · 에이전트에서 쓰기

전역 스킬 `voice-service`(`C:\Users\hika0\.claude\skills\voice-service`, 개발 PC)가 이 서비스의 HTTP 클라이언트다 — 표준 라이브러리만 쓰는 `scripts/voice_client.py`.

```bash
python voice_client.py status
python voice_client.py tts --ref <세트 id> --text-file script.txt --out out.wav [--model …] [--seed 7] [--verify]
python voice_client.py asr --audio talk.mp4 --out talk.srt [--model fw-large-v3] [--lang ko]
python voice_client.py replay <결과 id> --out again.wav
```
주소는 `--url` > env `VOICE_URL` > `http://192.168.0.29:8765`. 목소리 사용 근거(`--consent`) 없이는 참조 세트를 만들지 않는다.
2026-11-02 확인: 스킬로 Qwen 생성(2문단 일치율 1.0) → 스킬 ASR 로 SRT 4구간 → `replay` 결과 wav 가 원본과 sha256 동일(같은 카드).
