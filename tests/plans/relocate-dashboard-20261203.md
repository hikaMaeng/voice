# Test Plan: relocate-dashboard

## Created
2026-12-03

## Goal
사용자 지시 세 가지를 함께 확인한다.

- 「나는 모든게 프로젝트 폴더 안에 있길 원한다」
- 「기존 도커의 컨테이너에서 대쉬보드나 설정을 운영하고 싶어」 · 「서버 자체는 네이티브로 운영하는거 찬성」
- 「프로젝트 전체를 G:\voice로 이동하고 f드라이브의 모든 관련내용을 삭제하라 … 이후 g드라이브의 프로젝트 폴더외엔 어디에도 관련 파일이 존재해서는 안된다」

확인할 것:
1. F:\dev\voice 의 `envs` · `.venv` · `data` · `engines/vendor` 를 쓸 수 없게 해 둔 상태(이름을 `_moved_*` 로 바꿈)에서 G:\voice 만으로 단위 시험 · 배포 · 실생성이 돈다.
2. 엔진 환경 15개의 기반 인터프리터가 저장소 안 `.uv/python` 이고 설치 확인(`env.json` 의 `check`)을 통과한다.
3. `npm run deploy` 가 네이티브 서버(127.0.0.1:8765)를 띄우고, 대시보드 컨테이너 `voice-dashboard`(127.0.0.1:8780)를 지우고 다시 띄운다.
4. 대시보드를 거친 웹 화면 · `/api` · `/v1` · `/player` 가 동작하고, `/v1/audio/speech` 스트리밍이 nginx 에서 모이지 않는다.
5. 헤드리스 브라우저 시험이 대시보드 주소(8780)에서 통과한다.

## Environment
- 이 PC(Windows, RTX 3090). 저장소 `G:\voice`, 모델 `S:\models`(NAS).
- Docker Desktop, 이미지 `nginx:1.27-alpine`, `network_mode: bridge`.
- 브라우저: Playwright headless Chromium(`.cache/ms-playwright`).

## Steps
1. `node scripts/voice.mjs unit`
2. `node scripts/voice.mjs uv -- run --frozen python scripts/relink_envs.py`
3. `npm run deploy` 뒤 `docker ps --filter name=voice-dashboard`, `curl http://127.0.0.1:8780/{,api/health,v1/audio/voices,player}`
4. 대시보드 주소로 OmniVoice · Qwen 실생성(`POST /v1/audio/speech`, 본인 목소리 ref `20261102-163649-51a4cc`), 첫 바이트 시각과 서버 `meta.json` 의 `first_audio_s` 비교
5. `VOICE_E2E_BASE=http://127.0.0.1:8780 SPEECH_E2E_BASE=http://127.0.0.1:8780 node scripts/voice.mjs e2e`

## Expected Results
- 1: 전부 통과
- 2: 실패 없음, 15개 모두 「저장소 안」
- 3: 서버 health 200, 컨테이너 Up, 네 주소 모두 200
- 4: 두 생성 모두 `ok`, 클라이언트 첫 바이트와 서버 첫 소리의 차가 1 s 안
- 5: 모든 spec 통과

## Logs To Capture
`tests/reports/relocate-dashboard/20261203_e2e-results.json`(Playwright JSON), 단계 1~4 출력은 보고서에 옮긴다.
