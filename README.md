로컬 설치형 TTS·ASR 웹 서비스 — 제로샷 목소리 복제 TTS 10종·ASR 5종을 모델 관리·참조 세트·재현 가능한 결과·자막 출력과 함께 웹으로 쓴다.
서버와 엔진은 node + uv 로 네이티브 실행하고, 웹 화면은 Docker 컨테이너(nginx)가 서빙한다.

| Goal                | File                |
|---------------------|---------------------|
| Understand purpose  | README.md           |
| API reference       | docs/api.md         |
| Constraints         | docs/constraints.md |
| Testing             | docs/testing.md     |

| 더 보기 | 파일 |
|---|---|
| 무엇을 하나 · 화면 | [docs/overview.md](docs/overview.md) |
| 구조(서버 · 작업자 · 큐) | [docs/architecture.md](docs/architecture.md) |
| 설치 · 실행 · 폴더 구조 · 다른 PC 이식 | [docs/usage.md](docs/usage.md) |
| 엔진 · 모델 · 라이선스 · 설치 정의 | [docs/internals.md](docs/internals.md) |
| OpenAI 호환 음성 합성 API(스트리밍) · 브라우저 재생 | [docs/speech-api.md](docs/speech-api.md) |
| 화면 계약(선택자) · 디자인 토큰(Codex 다크) | [docs/ui-contract.md](docs/ui-contract.md) |

## 빠른 시작

```bash
npm run deploy
```

`http://127.0.0.1:8780` 을 연다(Docker 가 없으면 서버 주소 `http://127.0.0.1:8765`). 필요: Node 20+, [uv](https://docs.astral.sh/uv/), Git, Docker(웹 화면용).
NVIDIA GPU 가 있으면 쓰고 없으면 CPU 로 도는 엔진만 쓴다. 파이썬 · 캐시 · 임시 파일은 모두 저장소 안(`.uv/` · `.cache/` · `.tmp/`)에 둔다.
엔진 환경과 모델은 웹의 **모델 관리** 화면에서 설치·받기·위치 지정한다.
