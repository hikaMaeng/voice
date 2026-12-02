# Test Plan: codex-theme

## Created
2026-12-03

## Goal
사용자 지시 「디자인 시스템을 코덱스 다크 모드와 완전일치 시킨다」(Codex 데스크톱 앱 스크린샷 첨부).

확인할 것:
1. 웹 화면 6개와 재생기(`/player`)의 바탕 · 사이드바 · 경계선 · 선택 항목 · 입력창 · 주 버튼 색이 스크린샷에서 읽은 픽셀 값과 같다.
2. 배치가 Codex 와 같다: 왼쪽 사이드바(현재 화면 항목이 `#2e2e2e` 둥근 띠) | 본문.
3. 셸을 바꾼 뒤에도 화면 계약(`nav-<route>`, `aria-current`, `page-<route>`, `h1#page-title`, `active-job-count`)이 그대로다.
4. 폭 390px 에서 사이드바가 위 띠로 접히고 가로 스크롤이 생기지 않는다.

기준값의 출처는 사용자 스크린샷(1452×1119)이다. 좌표와 값은 `docs/ui-contract.md` 「디자인 토큰」 표에 있다.
시험 코드의 기대값은 그 표에서 옮겼고, 단계 3에서 렌더된 화면 픽셀을 스크린샷 픽셀과 한 번 더 직접 대조한다.

## Environment
- 이 PC(Windows). 웹 서버 `VOICE_PORT=8775 npm run deploy` → `http://127.0.0.1:8775`, 재생기 `npm run speech:deploy` → `http://127.0.0.1:8770`.
- 8765 는 다른 사본(`G:\voice`)의 서버가 쓰고 있어 피했다.
- 브라우저: Playwright headless Chromium, 창 1452×1000(스크린샷과 같은 폭).

## Steps
1. `VOICE_E2E_BASE=http://127.0.0.1:8775 npx playwright test tests/e2e/codex-theme.spec.ts`
2. `uv run --frozen pytest -q server/tests`(재생기 HTML 을 고쳤으므로)
3. 단계 1이 남긴 `tests/e2e/.artifacts/theme/tts.png` 의 픽셀을 사용자 스크린샷의 같은 요소 픽셀과 PIL 로 비교

## Expected Results
- 1: 11개 전부 통과
- 2: 전부 통과
- 3: 사이드바 · 본문 · 경계선 · 선택 항목 · 입력창 바탕 · 입력창 테두리가 같은 16진 값

## Logs To Capture
`tests/reports/codex-theme/20261203_e2e-results.json`(Playwright JSON), 단계 3 비교 출력(보고서에 옮김).
