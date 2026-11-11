"""ZONOS3-Mini (Zyphra) — 공식 PyTorch 참조 구현(zonos3.reference)으로 돌린다.

공식 CUDA 서버(Mini-SGLang)는 리눅스 전용이라 Windows 원격 4080 에서는 참조 구현을 쓴다. 그 경로를 Windows 에서
돌리려고 세 가지를 우회한다(2026-11-11 원격 실측):
  - `fcntl`(리눅스 파일 잠금, 코덱 컴파일 캐시용) — 작업자 하나에 프로세스 하나라 빈 대체로 충분하다
  - `hf://Zyphra/ZONOS3-Mini/...` 를 HF 캐시(로컬 디스크)로 받으려 한다 — 모델 폴더(model_root)로 돌린다
  - 참고 음성을 ffmpeg 로 변환하려 한다(원격에 ffmpeg 없음) — 모노 PCM16 WAV 바이트를 직접 넘긴다
`synthesize().pcm` 은 **int16 크기의 float** 이다. 작업자의 write_wav 는 -1~1 을 기대하므로 여기서 32768 로 나눈다
(나누지 않고 ±1 로 자르면 사각파가 된다 — 시험 첫 판에서 그렇게 「노이즈 덩어리」가 나왔다).
"""
from __future__ import annotations

import base64
import io
import os
import sys
import types

from ._common import PromptCache

REPO = "Zyphra/ZONOS3-Mini"
# ZONOS3 의 텍스트 정규화 언어 코드(registries/languages.json 의 server 줄)
LANGS = {"ko": "ko", "ja": "ja", "en": "en_us", "zh": "cmn", "de": "de", "fr": "fr_fr", "es": "es", "it": "it", "pt": "pt_br"}


def _patch(root: str) -> None:
    if os.name == "nt" and "fcntl" not in sys.modules:
        sys.modules["fcntl"] = types.SimpleNamespace(LOCK_SH=1, LOCK_EX=2, LOCK_NB=4, LOCK_UN=8, flock=lambda *a, **k: None)
    import huggingface_hub as hh
    import huggingface_hub.file_download as fd
    dl, snap = hh.hf_hub_download, hh.snapshot_download

    def hf_hub_download(repo_id, filename, *a, subfolder=None, **k):
        if repo_id != REPO:
            return dl(repo_id, filename, *a, subfolder=subfolder, **k)
        # 정규화해야 한다 — 코덱 로더가 이 경로를 레지스트리 경로와 문자열로 대조한다
        p = os.path.normpath(os.path.join(root, subfolder or "", filename))
        if not os.path.exists(p):
            raise FileNotFoundError(f"ZONOS3 모델 폴더에 없다: {p} — 모델 관리에서 다시 받는다")
        return p

    def snapshot_download(repo_id, *a, **k):
        return os.path.normpath(root) if repo_id == REPO else snap(repo_id, *a, **k)

    hh.hf_hub_download, hh.snapshot_download, fd.hf_hub_download = hf_hub_download, snapshot_download, hf_hub_download


def _wav_bytes(path: str) -> bytes:
    import numpy as np
    import soundfile as sf
    y, sr = sf.read(path, dtype="float32", always_2d=True)
    buf = io.BytesIO()
    sf.write(buf, np.clip(y.mean(1), -1, 1), sr, format="WAV", subtype="PCM_16")
    return buf.getvalue()


class Adapter:
    def __init__(self, ctx):
        self.ctx = ctx

    def load(self):
        root = self.ctx.model["path"]
        _patch(root)
        import torch
        import zonos3.tts.audio as za
        from zonos3.generation import SAMPLE_RATE
        from zonos3.reference.lm import Zonos3LM
        from zonos3.reference.synth import ReferenceAssets, synthesize
        tc = za._transcode_audio_bytes_to_wav
        za._transcode_audio_bytes_to_wav = lambda b: b if b[:4] == b"RIFF" else tc(b)
        self.torch, self.synthesize, self.sr = torch, synthesize, SAMPLE_RATE
        self.device = torch.device(self.ctx.device)
        self.dtype = torch.float32   # 참조 구현의 기본(수치 기준) — bf16 은 시험하지 않았다
        self.ctx.progress(stage="ZONOS3 언어 모델")
        self.lm = Zonos3LM.load(os.path.join(root, "lm", "zonos3_mini"), device=self.device, dtype=self.dtype)
        self.assets = ReferenceAssets.load(steer_bundle=None, accent_adapters=None, laci_heads={})
        self.assets.grow(self.lm)
        self.refs = PromptCache(lambda r: base64.b64encode(_wav_bytes(r["audio"])).decode())

    def tts(self, text, ref, lang, p):
        import numpy as np
        req = {"text": text, "language": LANGS.get(lang, lang),
               # 작업자가 문단마다 torch.manual_seed(시드) 를 걸어 둔다 — 같은 값을 요청 시드로 넘겨야 재현된다
               "seed": int(self.torch.initial_seed()) % 2**32,
               "speaker_audio_base64": self.refs.get(ref), "speaker_mode": p.get("speaker_mode") or "reference",
               "temperature": float(p.get("temperature", 0.75)), "topk": int(p.get("topk", 80)),
               "top_p": float(p.get("top_p", 0.69)), "min_p": float(p.get("min_p", 0.0)),
               "speaker_cfg_scale": float(p.get("speaker_cfg_scale", 1.0))}
        if p.get("decoder"):
            req["decoder"] = p["decoder"]
        # 엔진 자체 정규화(zyphra-textnorm). 한국어는 「수 있는→수요일 있는」「일 번→일요일 번」으로 바꾼다(2026-11-11 실측) —
        # 숫자는 서버가 이미 한글로 풀어 넘기므로 auto 는 한국어에서 끈다
        tn = p.get("text_normalization") or "auto"
        req["text_normalization"] = (lang != "ko") if tn == "auto" else tn == "on"
        r = self.synthesize(self.lm, req, assets=self.assets, device=self.device, dtype=self.dtype)
        pcm = np.asarray(r.pcm, dtype=np.float32)
        if pcm.size and np.abs(pcm).max() > 1.0:   # int16 크기 → -1~1
            pcm = pcm / 32768.0
        return pcm, self.sr
