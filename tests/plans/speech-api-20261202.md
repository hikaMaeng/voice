# Test Plan: speech-api

## Created
2026-12-02

## Goal
사용자 요청: 「내 음성샘플로부터 스크립트를 음성파일로 만들어주는 부분만 추출해서 api서비스를 만들고 싶다. 근데 스트리밍이 되어야해」,
「브라우저에서 재생한다면 어떤 api로 스트리밍 재생을 시킬지 일시 중지나 재게, 중지는 어떻게 할지」,
「업계에 TTS를 제공하는 표준 API가 있다면 그 형식을 따르고 싶다」, 「API는 다양한 샘플로부터 목소리를 생성하는 구조」.

확인할 것:
1. OpenAI `POST /v1/audio/speech` 형식(칸 이름, `response_format` 6종, `stream_format` audio·sse)으로 받고 스트리밍으로 보낸다.
2. 첫 조각이 전체가 끝나기 전에 온다.
3. 연결을 끊으면(브라우저 중지) 남은 문장을 만들지 않는다. 취소 API도 같다.
4. 샘플 파일로 목소리를 만들고(`POST /v1/audio/voices`), id나 이름으로 고른다. 동의 근거 없이는 막는다.
5. 브라우저 재생기에서 재생 · 일시 정지 · 재개 · 중지가 두 방식(MP3+MediaSource, PCM+Web Audio)으로 동작한다.
6. 사용자 본인 목소리(4080x2에서 가져온 참조 세트)로 실제 엔진 생성이 이 PC에서 돈다.

## Environment
- 이 PC(Windows, RTX 3090 24 GB + RTX 4080 16 GB). 설정 `allowed_gpus` 는 3090 하나. 모델 `S:\models`(NAS).
- 서버: `npm run speech:deploy` → `http://127.0.0.1:8770`.
- 브라우저: Playwright headless Chromium.

## Preconditions
- `scripts/import_data.py data/_import_4080` 로 4080x2 데이터를 합쳤다(참조 세트 `20261102-163649-51a4cc` 포함).
- 엔진 환경 qwen · omni · zonos3 설치(zonos3 은 이 PC에서 새로 설치).

## Steps
1. `uv run --frozen pytest -q server/tests`(모의 엔진). 경로 · 형식 · 오류 · 목소리 · API 키, 진짜 uvicorn 위에서 첫 조각 · 연결 끊김 · 취소.
2. `scripts/speech_probe.py` 로 본인 목소리 + 같은 7문장 대본을 qwen · zonos3 · omnivoice 로 생성(mp3). 각 엔진 두 번(두 번째는 모델 상주 상태).
3. `npx playwright test tests/e2e/speech-player.spec.ts`(SPEECH_E2E_MODEL=omnivoice).

## Expected Results
- 1: 전부 통과.
- 2: 상태 `ok`, 첫 소리 시각 < 전체 시각, `meta.json` 에 문장별 시도 · 도착 시각이 남는다.
- 3: 일시 정지 동안 `currentTime` 이 멈추고 재개하면 늘어난다. 중지 뒤 서버 기록 `status=stopped`, `parts` < `pieces`.

## Logs To Capture
`tests/reports/speech-api/20261202_measure.json`(meta.json 에서 뽑은 엔진별 값), `20261202_e2e-results.json`(Playwright), `data/logs/speech-api.log`.

## Locator Contract
`voice-select` · `model-select` · `mode-select` · `input-text` · `play` · `pause` · `resume` · `stop` · `audio` · `status` · `body[data-state]` · `window.speechPlayer.ctx`. 정의는 `docs/ui-contract.md` 「음성 합성 재생기」.
