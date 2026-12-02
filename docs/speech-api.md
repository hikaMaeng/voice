# 음성 합성 API(speech-api)

voice 서비스에서 「샘플 목소리로 대본 읽기」만 떼어 낸 HTTP API다. 형식은 OpenAI Audio API를 따르고 소리는 문장 단위로 스트리밍한다.

* 실행: 이 PC(2026-12-02 사용자 지시 「이 서비스는 이 pc에 구현한다」). 주소 `http://127.0.0.1:8770`
* 코드: `server/voice_server/speech.py`(경로·스트리밍), `speech_app.py`(단독 서버), `static/speech_player.html`(재생기)
* 엔진 작업자, GPU 스케줄러, 참조 세트 저장소는 voice 서버 코드를 그대로 쓴다. voice 서버도 같은 `/v1` 경로를 연다.
* 평소 운영(`npm run deploy`)에서는 speech-api 를 따로 띄우지 않는다. voice 서버(8765, 네이티브)가 `/v1` 과 `/player` 를 열고,
  Docker 대시보드 `http://127.0.0.1:8780` 이 그 경로를 버퍼링 없이 넘긴다(`docker/dashboard/default.conf.template`).
  재생기는 `http://127.0.0.1:8780/player`. 단독 서버(8770)는 웹 화면 없이 API 만 쓸 때다.

## 실행

```bash
npm run speech:deploy
```

`uv sync` → 이전 speech-api 종료(PID 트리) → 백그라운드 기동 → `/api/health` 확인 순서로 돈다. 기록은 `data/logs/speech-api.log`.
끝은 `npm run speech:stop`, 상태는 `npm run speech:status`.

| 환경 변수 | 기본값 | 뜻 |
|---|---|---|
| `SPEECH_HOST` · `SPEECH_PORT` | `127.0.0.1` · `8770` | 다른 기기에서 부르려면 `SPEECH_HOST=0.0.0.0` |
| `SPEECH_PRELOAD` | `1` | 시작할 때 기본 모델을 미리 싣는다. `0`이면 첫 요청 때 싣는다 |
| `SPEECH_CORS_ORIGINS` | `*` | 다른 출처의 브라우저가 부를 수 있는 출처(쉼표) |
| `VOICE_DATA_DIR` | `data` | voice 서버와 같은 데이터 폴더. 참조 세트가 곧 목소리 목록이다 |

같은 데이터 폴더로 voice-server와 speech-api를 함께 띄우지 않는다. GPU 스케줄러가 둘이 되어 카드 락이 갈린다.

설정(`data/settings.json`)에 두 키를 더했다.

* `speech_default_voice`: `voice`를 비우거나 OpenAI 고정 이름(`alloy` 등)을 줄 때 쓸 참조 세트 id
* `speech_api_key`: 비우면 인증 없음. 넣으면 모든 `/v1` 요청에 `Authorization: Bearer <키>`가 필요하다

## 경로

OpenAI와 같은 경로는 그대로 따랐다. 「확장」은 이 서비스에만 있다.

| 메서드 · 경로 | 하는 일 |
|---|---|
| `POST /v1/audio/speech` | 대본을 읽어 소리를 스트리밍한다 |
| `GET /v1/audio/voices` | 목소리(참조 세트) 목록 |
| `POST /v1/audio/voices` | 샘플 파일로 목소리를 만든다(multipart) |
| `GET /v1/audio/voices/{id}` · `DELETE …` | 목소리 하나 보기 · 지우기. `{id}` 자리에 이름도 받는다 |
| `GET /v1/models` | TTS 모델 목록(엔진 환경 설치 여부, 가중치 확인 결과 포함) |
| `POST /v1/audio/speech/{id}/cancel` | 확장. 연결을 끊지 않고 서버 쪽에서 멈춘다 |
| `GET /v1/audio/speech/{id}` | 확장. 끝난 요청의 재현 기록(`meta.json`) 또는 진행 상태 |
| `POST /v1/audio/warmup` | 확장. 모델을 미리 싣는다 `{"model": "…"}` |
| `GET /player` | 브라우저 재생기 |

### POST /v1/audio/speech

```json
{"model": "omnivoice", "input": "읽을 대본", "voice": "20261102-163649-51a4cc", "response_format": "mp3"}
```

| 칸 | OpenAI | 이 서비스 |
|---|---|---|
| `input` | 필수, 4096자까지 | 같다 |
| `model` | `tts-1` 등 | `GET /v1/models`의 id. 비우거나 OpenAI 이름이면 설정 `default_tts_model` |
| `voice` | 고정 이름 또는 `{"id": …}` | 참조 세트 id나 이름, 또는 `{"id": …}`. 고정 이름은 `speech_default_voice`로 보낸다 |
| `response_format` | `mp3` `opus` `aac` `flac` `wav` `pcm` | 같다. `pcm`은 24 kHz 16 bit 단일 채널, 헤더 없음 |
| `speed` | 0.25~4.0 | 같다. 음높이를 지키는 속도 변경(ffmpeg `atempo`) |
| `stream_format` | `audio` · `sse` | 같다. `sse` 이벤트는 아래 |
| `instructions` | 말투 지시 | 받기만 하고 쓰지 않는다. 복제 모델이 지시를 받지 않는다 |
| `language` | 없음 | 확장. 비우면 글자로 짐작한다(한글 → `ko`, 가나 → `ja`, 한자 → `zh`, 나머지 `en`) |
| `seed` · `pause_s` · `normalize_numbers` · `params` | 없음 | 확장. 시드, 문장 사이 쉼(기본 0.25 s), 한국어 숫자 읽기(3도 → 삼도), 엔진 파라미터 |

응답은 청크 전송 인코딩으로 흘러나온다. 헤더 `X-Speech-Id`에 요청 id가 실린다.

`stream_format: "sse"`면 `text/event-stream`으로 아래 두 이벤트를 보낸다. OpenAI 문서 페이지에서는 이벤트 형식을 확인하지 못해 openai-python의 이벤트 타입 이름을 따랐다.

```text
data: {"type": "speech.audio.delta", "audio": "<base64 조각>"}
data: {"type": "speech.audio.done", "usage": {"input_tokens": 글자 수, "output_tokens": 0, "total_tokens": 글자 수}}
```

### POST /v1/audio/voices

multipart로 `name`, `audio_sample`(음성·영상 파일), `consent`를 받는다.
OpenAI는 `consent`에 동의 녹음 id를 받는다. 이 서비스는 근거를 받는다: `self`(본인) · `other_consent`(당사자 동의) · `licensed`(사용 허락) · `synthetic`(합성 음성).

`text`를 비우면 ASR(설정 `default_asr_model`)로 받아 적고 8~15 s 구간을 고른다. `text`와 `language`를 주면 그대로 쓴다. `start`·`end`(초)로 구간을 정할 수 있다.
`wait_s`(기본 600) 안에 못 끝나면 `202`와 `job_id`를 돌려준다. 진행은 `GET /api/jobs/{job_id}`로 본다.
응답은 OpenAI의 `audio.voice` 객체에 `language`·`text`·`duration`·`consent` 칸이 더 붙는다.

## 스트리밍 방식

대본을 문장으로 나눠(10자 미만 조각은 이웃과 합친다) 상주 작업자에 넘긴다. 문장이 나오는 대로 인코딩해 보낸다.

1. 첫 묶음은 한 문장으로 해서 첫 소리를 당긴다.
2. 그다음 묶음은 2 → 4 → 엔진 `batch_size`(기본 6)로 키운다. 묶음 생성이 되는 엔진은 Qwen과 모의 엔진뿐이다. 나머지는 문장 하나씩 만든다.
3. 인코딩은 요청 하나에 ffmpeg 하나를 끝까지 이어 쓴다. 조각마다 따로 인코딩하면 mp3 프레임 사이에 틈이 난다. `pcm`·`wav`(속도 1)는 ffmpeg 없이 바로 보낸다.
4. 무음이나 글자당 길이 이상이 나오면 그 문장만 시드를 바꿔 한 번 더 만든다.

토큰 단위 스트리밍은 하지 않는다. 설치된 qwen-tts 0.1.1의 `generate_voice_clone`은 `non_streaming_mode` 설명에 스트리밍 입력을 흉내만 낼 뿐 스트리밍 생성을 켜지 않는다고 적혀 있다.

ffmpeg의 입력 짐작(probe)을 끄지 않으면 짧은 첫 문장이 다음 문장이 올 때까지 나가지 않는다. 0.3 s 분량을 넣고 2 s 기다려 보니 짐작을 켠 상태에서는 0 B, 끈 상태에서는 1,964 B가 나왔다.

## 브라우저 재생

`<audio src>`로는 POST 본문을 보낼 수 없다. 그래서 `fetch`로 받아 두 방법 중 하나로 재생한다. `/player`가 두 방법을 다 구현해 두었다.

| | MP3 + MediaSource(기본) | PCM + Web Audio |
|---|---|---|
| 요청 | `response_format: "mp3"` | `response_format: "pcm"` |
| 받기 | `res.body.getReader()` 조각을 `SourceBuffer("audio/mpeg").appendBuffer` | 조각을 Int16 → Float32로 바꿔 `AudioBufferSourceNode`를 이어 예약 |
| 재생 | `<audio>`가 버퍼가 차는 대로 재생, 모자라면 기다렸다 이어 감 | `src.start(next)`, `next += buffer.duration` |
| 일시 정지 · 재개 | `audio.pause()` · `audio.play()` | `ctx.suspend()` · `ctx.resume()` |
| 중지 | `AbortController.abort()` + `audio.removeAttribute("src")` | `abort()` + `ctx.close()` |
| 쓸 곳 | 보통 재생. 탐색 막대가 있고 코드가 짧다 | 지연을 더 줄여야 할 때. MediaSource가 없는 브라우저 |

일시 정지 중에도 서버는 계속 만들어 보내고 브라우저가 쌓아 둔다. 재개하면 쌓인 데서부터 이어 간다.

중지는 연결을 끊는 것이다. 서버는 연결이 끊긴 것을 보고 남은 문장을 만들지 않는다. 지금 만드는 문장(또는 묶음)은 끝까지 간다. 작업자를 죽이면 상주 모델이 내려가 다음 요청이 수십 초 늦어지기 때문이다.
연결을 유지한 채 서버만 멈추려면 `POST /v1/audio/speech/{X-Speech-Id}/cancel`을 쓴다.

```js
const ctrl = new AbortController();
const ms = new MediaSource();
audio.src = URL.createObjectURL(ms);
await new Promise(r => ms.addEventListener("sourceopen", r, { once: true }));
const sb = ms.addSourceBuffer("audio/mpeg");
const res = await fetch("/v1/audio/speech", { method: "POST", signal: ctrl.signal,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ model: "omnivoice", input, voice, response_format: "mp3" }) });
// 조각을 큐에 넣고 sb.updating 이 false 일 때 appendBuffer, 첫 append 뒤 audio.play()
// 일시 정지: audio.pause() · 재개: audio.play() · 중지: ctrl.abort()
```

OpenAI SDK도 `base_url`만 바꾸면 쓸 수 있다(`client.audio.speech.with_streaming_response.create(...)`).

## 엔진별 실측(2026-12-02, 이 PC RTX 3090)

목소리는 「본인 나레이션 shorts5 3.5-14.4s」, 대본은 7문장(음성 22~29 s), 형식은 mp3다. 끊김 합계는 다음 문장이 앞 문장 재생이 끝난 뒤에 도착한 시간을 더한 값이다.
수치는 `tests/reports/speech-api/20261202_measure.json`에서 옮겼다.

| 모델 | 모델 싣기 대기 | 첫 소리 | 음성 길이 | 끊김 합계 | 받아쓰기(카탈로그 기존 실측) |
|---|---|---|---|---|---|
| `qwen3-tts-1.7b-base` | 56.35 s | 63.301 s(싣기 뒤 약 7 s) | 22.37 s | 30.39 s | 0.975~0.977, 사용자 청취 최상 |
| `zonos3-mini`(상주) | 0.08 s | 4.896 s | 28.76 s | 15.55 s | 0.982 |
| `omnivoice`(상주) | 0.08 s | 2.342 s | 22.16 s | 0.23 s | 0.909~0.929 |

기본 엔진은 Qwen으로 둔다(2026-12-02 사용자 결정 「Qwen 유지」). 끊김 없는 재생이 필요한 요청은 `model: "omnivoice"`를 준다.

끊김 없이 들리는 것은 OmniVoice뿐이었다. Qwen은 묶음 4개 호출이 12.8 s 분량에 17.61 s를 썼다. 실시간보다 느리다.
ZONOS3는 실은 뒤 첫 생성에 커널 준비로 171 s가 더 걸렸다(그 실행의 첫 문장 `call_s` 171.26).

## 기록과 정리

요청마다 `data/speech/<id>/`에 다음을 남긴다.

* `parts/pNNN.wav`: 문장별 생성본
* `ref/`: 쓴 참고 음성 사본
* `meta.json`: 모델, 엔진 파라미터, 시드, 문장 목록, 묶음, 문장별 시도와 검사, 대기 · 첫 소리 · 전체 시간, 장치

최근 200개만 남긴다(`SPEECH_KEEP`). 넘으면 요청이 들어올 때 오래된 폴더부터 지운다.
진행 중 스트림 표(`STREAMS`)는 키가 요청 id다. 프로세스 안에서만 살며 스트림이 끝나거나 끊기면 `_finish()`가 지운다.

## 4080x2에서 가져온 것(2026-12-02)

* 데이터: 참조 세트 12, 업로드 60, 생성 51, 전사 82. `scripts/import_data.py`가 DB에 적힌 sha256으로 대조한 뒤 합쳤다. 어긋난 파일은 0건이었다.
* 본인 목소리: 참조 세트 `20261102-163649-51a4cc`, 원본 `shorts3`~`shorts19.mp4` 16개, 그 목소리로 만든 생성 결과 18건.
* ZONOS3: `engines/vendor/zonos3`(커밋 `1a487241…`)를 복사하고 `envs/zonos3`를 이 PC에서 설치 정의대로 새로 만들었다(torch 2.9.1+cu128, cuda True).
* 모델 가중치는 두 기계가 같은 NAS(`S:\models` = 원격 `N:\models`)를 써서 옮길 것이 없었다.
