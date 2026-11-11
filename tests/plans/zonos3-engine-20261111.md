# Test Plan: zonos3-engine

## Created
2026-11-11

## Goal
사용자 지시 「편입시켜」(ZONOS3-Mini 를 voice 서비스 엔진으로). 확인할 것:
(1) 서비스의 설치 정의(`engines/envs/zonos3/env.json`)만으로 원격 4080x2 에 엔진 환경이 처음부터 서고,
(2) 모델 관리가 NAS 의 `Zyphra/ZONOS3-Mini` 를 인식하고,
(3) 웹 화면에서 zonos3-mini 를 골라 엔진 고유 옵션(화자 방식 등)이 보이고, 실제 GPU 로 생성이 끝나 기록이 남는지,
(4) 서비스 경로로 만든 결과가 시험 스크립트 결과와 같은 품질(받아쓰기)인지 — 출력 크기 변환(int16 크기 float → -1~1)이 맞는지.

## Environment
- 원격 4080x2(m42-server2, Windows) — RTX 4080 16 GB × 2. 모델 `N:\models\Zyphra\ZONOS3-Mini`(14.05 GB).
- 서버: 원격 `npm run deploy`(VOICE_HOST=0.0.0.0, 8765), 커밋 `6cf24e8` 이후.
- 브라우저: 이 PC 의 Playwright(headless Chromium) → `http://192.168.0.29:8765`.

## Preconditions
- `POST /api/envs/zonos3/install` 완료(`GET /api/envs` zonos3.installed=true). Rust(cargo) 가 원격 PATH 에 있다.
- 참조 세트 `20261102-163649-51a4cc`(본인 나레이션 shorts5, 동의 근거 `self`, ko).

## Steps
1. 환경 설치 작업 로그·결과(`voice-env.json`) 확인.
2. `GET /api/models/zonos3-mini` → check.ok.
3. `uv run python tests/integration/engine_matrix.py --base http://192.168.0.29:8765 --ref 20261102-163649-51a4cc --upload 20261102-163056-10f2ae --tts zonos3-mini --asr - --verify`
4. 같은 참조·대본·시드로 기존 시험(파이프라인 병렬 5문단, 시드 7)과 같은 조건 생성 1회 — 서비스 결과의 받아쓰기를 시험 스크립트 판(0.972)과 비교.
5. `VOICE_E2E_BASE=http://192.168.0.29:8765 VOICE_E2E_GPU=1 npx playwright test` — 전 항목(모의 엔진 흐름 + Qwen + ZONOS3 실제 생성).

## Expected Results
- 환경: installed=true, torch 2.9.1, repos 커밋 `1a487241…`.
- 생성: 작업 done, engine=zonos3, sr 44100, 출력 길이 > 0, 결과 기록 params 에 speaker_mode 등 엔진 옵션이 남는다.
- 출력 파형이 사각파가 아니다(값 종류 수천 이상, ±32767 비율 ≈ 0).
- 브라우저: `param-speaker_mode` 기본값 `reference`, 모델 관리에 `engine-section[data-engine=zonos3]`.

## Logs To Capture
환경 설치 작업 로그 꼬리, `tests/reports/engine-matrix/<시각>.json`, Playwright 결과(`tests/e2e/.artifacts/results.json`)와 `GPU_GEN_ZONOS3` 줄, 작업자 로그.

## Locator Contract
`engine-section[data-engine]` · `tts-form` · `tts-model`(레이블 `TTS 모델`) · `param-speaker_mode` · `param-seed` · `param-verify` · `tts-params-advanced` · `tts-job[data-status]` · `tts-result[data-gen-id]` — `docs/ui-contract.md`.
