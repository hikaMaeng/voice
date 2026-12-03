# voice

내 PC에 설치해 쓰는 음성 합성(TTS)·음성 인식(ASR) 웹 서비스다. 짧은 음성 샘플 하나로 그 목소리를 복제해 대본을 읽힌다. 음성·영상 파일은 받아 적어 자막으로 내보낸다.
엔진은 TTS 10종 12모델, ASR 5종 9모델이다(정본 `server/voice_server/catalog.py`). 모델 받기, 참조 목소리 관리, 생성 결과 재현, OpenAI 호환 스트리밍 API까지 한 저장소에 들어 있다.

## 목적

2026-11-02 처음 정한 요구는 다음과 같다(원문 전체는 [docs/overview.md](docs/overview.md)).

1. 모델 관리 화면에서 정해 둔 ASR·TTS 모델을 받거나, 이미 받은 위치를 지정한다.
2. TTS에서는 참고 음성을 올리고 언어·전사문을 ASR로 자동 처리하거나 직접 넣는다. 이 묶음(참조 세트)을 저장해 다시 쓴다.
3. 대본을 넣어 음성을 만든다. 모델마다 다른 옵션도 화면에서 고친다.
4. 결과물은 만들 때의 파라미터와 함께 저장한다. 불러오면 그때 설정이 그대로 돌아온다.
5. ASR 화면에서 시각이 붙은 전사를 만들고 SRT 등으로 내보낸다.

이후 더한 요구:

* 2026-12-02 「내 음성샘플로부터 스크립트를 음성파일로 만들어주는 부분만 추출해서 api서비스를 만들고 싶다. 근데 스트리밍이 되어야해」. 그래서 OpenAI Audio API 형식의 `/v1/audio/speech`를 붙였다([docs/speech-api.md](docs/speech-api.md)).
* 2026-12-02 「나는 모든게 프로젝트 폴더 안에 있길 원한다」. 파이썬 인터프리터, 캐시, 임시 파일을 모두 저장소 안에 둔다. 모델 가중치만 NAS에 있다.
* 2026-12-03 웹 화면은 Docker 컨테이너로 서빙한다. 서버와 엔진은 네이티브로 돌린다.

## 구조

```text
브라우저
  │  http://127.0.0.1:8780
  ▼
voice-dashboard (Docker, nginx:1.27-alpine)
  ├ /            web/dist (React 빌드, 읽기 전용 마운트)
  └ /api /v1 /player ──▶ host.docker.internal:8765
                          │
                          ▼
                voice-server (FastAPI, 네이티브, 저장소 .venv)
                  ├ catalog    엔진·모델·파라미터 정의
                  ├ models     모델 위치 확인·받기
                  ├ envs       엔진별 uv 환경 설치
                  ├ scheduler  작업 큐 · GPU 카드별 락 · 상주 작업자
                  ├ tasks      참조 세트 · TTS · ASR
                  ├ speech     OpenAI 호환 /v1 (문장 단위 스트리밍)
                  └ SQLite(data/voice.db) + data/ 파일
                          │ stdin/stdout JSON Lines
                          ▼
                엔진 작업자: envs/<env>/Scripts/python engines/runtime/voice_worker.py --adapter <a>
                (엔진마다 따로 된 uv 환경, CUDA_VISIBLE_DEVICES=<GPU uuid>)
```

엔진끼리 torch·transformers 판이 서로 맞지 않는다. 예를 들어 Qwen은 transformers 4.57.3, MOSS는 5.0.0, CosyVoice는 torch 2.3.1을 요구한다.
그래서 서버에는 torch를 넣지 않는다. 엔진마다 환경과 작업자 프로세스를 따로 둔다. 작업자는 모델을 실은 채 상주한다. NAS에서 4.2 GB 모델을 싣는 데 119 s가 걸렸기 때문이다.
설계 근거는 [docs/architecture.md](docs/architecture.md)에 있다.

### 폴더

| 폴더 | 내용 | git |
|---|---|---|
| `server/voice_server/` | FastAPI 서버(오케스트레이션만) | 추적 |
| `web/` | React + Vite 웹 화면 | 추적 |
| `engines/adapters/` · `engines/runtime/` | 엔진별 어댑터, 작업자 본체 | 추적 |
| `engines/envs/<env>/` | 엔진 환경 설치 정의(`env.json`, 고정 목록) | 추적 |
| `docker-compose.yml` · `docker/` | 대시보드 컨테이너와 nginx 설정 틀 | 추적 |
| `scripts/` | `voice.mjs`(배포·시험 진입점), 데이터 가져오기, 폴더 이전 도구 | 추적 |
| `docs/` · `tests/` | 문서, 단위·브라우저 시험, 시험 계획과 보고 | 추적 |
| `envs/` · `engines/vendor/` | 설치된 엔진 환경과 엔진 코드(합쳐 수십 GB) | 제외 |
| `data/` | 참조 세트, 업로드, 생성 결과, 전사, `voice.db`, 로그 | 제외 |
| `.uv/` · `.cache/` · `.tmp/` | uv 파이썬과 캐시, HF·torch·npm·Playwright 캐시, 임시 파일 | 제외 |

지워도 되는 폴더와 안 되는 폴더는 [docs/usage.md 「폴더 구조」](docs/usage.md#폴더-구조)에 있다. `data/`는 사용자 데이터라 지우면 안 된다.

## 설치와 실행

필요한 것: Node 20 이상, [uv](https://docs.astral.sh/uv/), Git, Docker(웹 화면용). ZONOS3-Mini 환경을 설치하려면 Rust 툴체인(cargo)도 있어야 한다.
NVIDIA GPU가 있으면 쓴다. 없으면 CPU로 도는 엔진(faster-whisper, Whisper, SenseVoice)만 쓴다.

```powershell
npm run deploy
```

이 명령 하나가 다음을 차례로 한다.

1. `uv sync --frozen`으로 서버 환경을 맞춘다. 이어서 `web`의 `npm ci`와 웹 빌드를 한다.
2. 이전 서버를 PID 파일 기준으로 프로세스 트리째 끄고 포트가 풀렸는지 확인한다.
3. 새 서버를 백그라운드로 띄우고 `/api/health`를 확인한다.
4. 대시보드 컨테이너를 `docker compose down --remove-orphans` 한 뒤 `up -d` 한다.

끝나면 `http://127.0.0.1:8780`을 연다. Docker가 없는 기계에서는 서버 주소 `http://127.0.0.1:8765`로 바로 연다.

| 명령 | 하는 일 |
|---|---|
| `npm run deploy` | 빌드 → 이전 서버 종료 → 새 서버 기동 → 대시보드 컨테이너 재생성 |
| `npm run stop` · `npm run status` | 서버와 대시보드 컨테이너 종료 / 상태 |
| `npm start` | 서버를 앞에서 실행(Ctrl+C로 끝남). 웹은 미리 빌드돼 있어야 한다 |
| `npm run speech:deploy` | 음성 합성 API만 단독으로 8770에 띄운다(웹 화면 없음) |
| `npm run test:unit` · `npm run test:e2e` | 단위 시험(모의 엔진) / 배포된 서버를 대상으로 한 Playwright 시험 |

| 환경 변수 | 기본값 | 뜻 |
|---|---|---|
| `VOICE_PORT` · `VOICE_HOST` | `8765` · `127.0.0.1` | 서버 주소. 인증이 없으니 `0.0.0.0`은 믿는 LAN에서만 |
| `VOICE_DASHBOARD_PORT` | `8780` | 대시보드 컨테이너 포트 |
| `VOICE_DATA_DIR` · `VOICE_ENVS_DIR` | `./data` · `./envs` | 데이터와 엔진 환경 위치 |
| `VOICE_TEST_ENGINES` | 꺼짐 | `1`이면 모의 엔진을 목록에 보인다 |
| `VOICE_EXTERNAL_PATHS` | 꺼짐 | `1`이면 저장소 안 캐시·임시 폴더 강제를 끈다 |

## 처음 쓰는 순서

1. **설정**에서 쓸 GPU를 고르고 모델 루트를 확인한다. 카드는 uuid로 고정하며 코드에 카드 번호를 쓰지 않는다.
2. **모델 관리**에서 쓸 엔진의 「환경 설치」를 한 번 누른다(엔진마다 수 GB). 그다음 모델을 「받기」 하거나 이미 받은 폴더를 「위치 지정」 한다.
3. **TTS**에서 참고 음성을 올린다. 언어와 전사문은 자동(ASR이 받아 적고 8~15 s 구간을 고른다)이나 직접 입력 중에서 고른다. 목소리 사용 근거를 고른 뒤 참조 세트로 저장한다.
4. 같은 화면에서 대본과 엔진 옵션을 넣고 생성한다. 결과는 **결과물** 화면에 남는다. 「불러오기」를 누르면 생성 당시 설정이 폼에 돌아온다.
5. **ASR**에서 파일과 모델을 고르고 실행한다. 타임라인에서 구간을 고친 뒤 SRT · VTT · TXT · JSON으로 내려받는다.
6. 긴 일은 모두 **작업** 화면에 나온다. 취소하면 작업자 프로세스 트리를 끄고 꺼졌는지 확인한다.

목소리 사용 근거는 `self`(본인), `other_consent`(당사자 동의), `licensed`(사용권), `synthetic`(합성 목소리) 중 하나다. 근거 없이는 참조 세트를 만들지 않는다.

## 음성 합성 API

OpenAI Audio API와 같은 경로·필드를 쓴다. 대본을 문장으로 나눠 만드는 대로 보낸다. 대본 전체가 끝나기 전에 재생이 시작된다.

```bash
curl -N http://127.0.0.1:8780/v1/audio/speech \
  -H "Content-Type: application/json" \
  -d '{"model": "omnivoice", "input": "읽을 대본", "voice": "<참조 세트 id>", "response_format": "mp3"}' \
  -o out.mp3
```

| 경로 | 하는 일 |
|---|---|
| `POST /v1/audio/speech` | 대본을 읽어 스트리밍(mp3 · opus · aac · flac · wav · pcm, `stream_format: "sse"` 지원) |
| `GET/POST/DELETE /v1/audio/voices` | 목소리(참조 세트) 목록 · 샘플 파일로 만들기 · 지우기 |
| `GET /v1/models` | TTS 모델과 설치 상태 |
| `POST /v1/audio/speech/{id}/cancel` | 연결을 끊지 않고 서버 쪽 생성만 멈춤(확장) |
| `GET /player` | 브라우저 재생기. 재생 · 일시 정지 · 재개 · 중지를 MediaSource와 Web Audio 두 방식으로 구현 |

2026-12-02 이 PC(RTX 3090)에서 7문장을 mp3로 읽힌 실측이다(`tests/reports/speech-api/20261202_measure.json`).

| 모델 | 모델 싣기 대기 | 첫 소리 | 재생 중 끊김 합계 |
|---|---|---|---|
| OmniVoice(상주) | 0.08 s | 2.342 s | 0.23 s |
| ZONOS3-Mini(상주) | 0.08 s | 4.896 s | 15.55 s |
| Qwen3-TTS 1.7B(기본) | 56.35 s | 63.301 s(싣기 뒤 약 7 s) | 30.39 s |

기본 모델은 사용자 결정에 따라 Qwen으로 둔다. 끊김 없이 들어야 하면 요청에서 `"model": "omnivoice"`를 고른다.
필드별 차이, 브라우저 재생 코드, 측정 방법은 [docs/speech-api.md](docs/speech-api.md)에 있다.

## 엔진

| 종류 | 엔진 · 모델 |
|---|---|
| TTS | Qwen3-TTS 1.7B Base(기본) · 0.6B Base, MOSS-TTS v1.5 4B · 8B(카드 2장), Higgs v3 4B, OmniVoice 0.6B, Chatterbox Multilingual V3, Fun-CosyVoice3 0.5B, Fish S2-Pro 4B, Fish Drama 3 GGUF, X-Voice Stage1, ZONOS3-Mini |
| ASR | faster-whisper large-v3(기본) · large-v3-turbo · medium, Whisper large-v3 · large-v3-turbo, Qwen3-ASR 1.7B · 0.6B(+ForcedAligner), SenseVoice Small(+FSMN VAD), Nemotron 3.5 ASR 0.6B |

상업적으로 쓸 수 없는 모델이 있다: Higgs v3, Fish S2-Pro, X-Voice. Fish Drama 3는 조건부다. 모델 관리 화면이 모델마다 라이선스를 보여 주고 결과 기록에도 남긴다.
엔진별 VRAM, 받아쓰기 일치율, 알려진 결함은 [docs/internals.md](docs/internals.md)에 있다.

## 데이터와 모델 위치

* 사용자 데이터는 `data/`에 있다. `voice.db`(SQLite)와 `uploads/` · `refs/` · `generations/` · `logs/` · `settings.json`으로 이뤄진다.
* 생성 결과는 출력 wav, 문장별 조각, 참고 음성 사본(`generations/<id>/ref/`)과 함께 파라미터 · 모델 지문 · 환경 판을 기록한다.
  원래 참조 세트를 지워도 사본으로 다시 만든다. 같은 해시까지 나오는 것은 결정적 엔진(모의 · CosyVoice)뿐이다. 다른 엔진은 GPU 비결정성 때문에 비트 단위로는 달라질 수 있다.
* 모델 기본 루트는 Windows에서 `S:\models`다. 없으면 `N:\models`를, 그것도 없으면 `data/models`를 쓴다. 폴더 이름은 `<루트>\<owner>\<repo>`(HF 저장소 이름)이다.
* 다른 기계의 데이터는 `uv run python scripts/import_data.py <받은 폴더>`로 합친다. sha256으로 파일을 대조하고 같은 id는 덮지 않는다.
* 저장소 폴더를 통째로 옮길 때는 `scripts/relocate.py`와 `scripts/relink_envs.py`를 쓴다. 엔진 환경을 다시 설치하지 않아도 된다([docs/usage.md](docs/usage.md#같은-pc-에서-폴더-옮기기)).

## 운영

| 역할 | 기계 |
|---|---|
| 코드 수정과 커밋, 음성 합성 API 운영 | 개발 PC(`G:\voice`, RTX 3090) |
| 서버 실행과 GPU 실측 | 원격 RTX 4080 x2(`D:\voice`, `git pull` 후 `npm run deploy`) |

저장소는 공개 저장소(https://github.com/hikaMaeng/voice)다. 생성한 목소리 음성은 git에 넣지 않는다.

## 시험

| 층 | 명령 | 기록 |
|---|---|---|
| 단위·통합(모의 엔진) | `npm run test:unit` | pytest 출력 |
| 엔진 실측(GPU) | `uv run python tests/integration/engine_matrix.py …` | `tests/reports/engine-matrix/` |
| 브라우저(헤드리스) | `VOICE_E2E_BASE=<주소> npm run test:e2e` | `tests/reports/<이름>/` |

계획서는 `tests/plans/`에, 실행 보고는 `tests/reports/`에 둔다. 화면의 시험용 선택자 계약은 [docs/ui-contract.md](docs/ui-contract.md)에 있다.

## 문서

| 알고 싶은 것 | 파일 |
|---|---|
| 요구 원문, 화면별 기능, 기본값 근거 | [docs/overview.md](docs/overview.md) |
| 서버 · 작업자 · 큐 구조와 설계 근거 | [docs/architecture.md](docs/architecture.md) |
| 설치, 실행, 폴더 구조, 이식, 폴더 이전 | [docs/usage.md](docs/usage.md) |
| HTTP API(`/api`) | [docs/api.md](docs/api.md) |
| OpenAI 호환 음성 합성 API와 브라우저 재생 | [docs/speech-api.md](docs/speech-api.md) |
| 엔진 · 모델 · 라이선스 · 설치 정의 | [docs/internals.md](docs/internals.md) |
| 지켜야 할 제약 | [docs/constraints.md](docs/constraints.md) |
| 시험 층과 실행 기록 | [docs/testing.md](docs/testing.md) |
| 화면 선택자 계약과 디자인 토큰 | [docs/ui-contract.md](docs/ui-contract.md) |
