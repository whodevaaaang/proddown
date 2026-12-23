"""Human-sounding voiceover with word timings, synthesized scene by scene.

Providers (config: voice.provider)
  kokoro      DEFAULT. Kokoro-82M open neural voice, runs offline on the CPU. Free, no key, no
              limits. The model (~350 MB) downloads automatically on first use.
  elevenlabs  The most human option (paid, ELEVENLABS_API_KEY). Gives exact word timings.
  edge        Microsoft Edge neural voices via edge-tts (free, unofficial client). Gives exact
              word timings.
  gemini      Gemini text-to-speech (GEMINI_API_KEY).

Every provider returns audio per scene. Scenes are joined with small pauses, so scene start
and end times are exact. Word timings come from the provider when it gives them; otherwise
they're estimated sentence by sentence from the trimmed speech span.
"""
from __future__ import annotations

import asyncio
import base64
import os
import re
import subprocess
import urllib.request
from pathlib import Path

import numpy as np
import requests

SR = 44100
ROOT = Path(__file__).resolve().parent.parent
MODEL_DIR = Path(os.environ.get("KOKORO_DIR", ROOT / "models"))
KOKORO_FILES = {
    "kokoro-v1.0.onnx": "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.onnx",
    "voices-v1.0.bin": "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin",
}
SCENE_GAP = 0.22      # pause between scenes
SENTENCE_GAP = 0.10   # pause between sentences inside a scene


# ── audio helpers ──────────────────────────────────────────
def decode(data: bytes | Path, fmt: str | None = None) -> np.ndarray:
    """Any audio (bytes or file) → float32 mono at 44.1 kHz."""
    cmd = ["ffmpeg", "-loglevel", "error"]
    if fmt:
        cmd += ["-f", fmt]
    cmd += ["-i", "-" if isinstance(data, bytes) else str(data), "-ac", "1", "-ar", str(SR),
            "-f", "f32le", "-"]
    out = subprocess.run(cmd, input=data if isinstance(data, bytes) else None,
                         capture_output=True, check=True).stdout
    return np.frombuffer(out, np.float32).copy()


def resample(x: np.ndarray, sr: int) -> np.ndarray:
    if sr == SR:
        return x.astype(np.float32)
    out = subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "f32le", "-ar", str(sr), "-ac", "1",
                          "-i", "-", "-ar", str(SR), "-f", "f32le", "-"],
                         input=x.astype(np.float32).tobytes(), capture_output=True, check=True).stdout
    return np.frombuffer(out, np.float32).copy()


def speech_span(x: np.ndarray, thresh: float = 0.02) -> tuple[float, float]:
    idx = np.nonzero(np.abs(x) > thresh * max(1e-6, np.abs(x).max()))[0]
    if len(idx) == 0:
        return 0.0, len(x) / SR
    return idx[0] / SR, idx[-1] / SR


def estimate_words(text: str, t0: float, t1: float) -> list[dict]:
    toks = text.split()
    weights = [len(t) + 1.5 + (2.5 if re.search(r"[.!?]$", t) else 1.2 if re.search(r"[,;:]$", t) else 0)
               for t in toks]
    total, span = sum(weights) or 1, max(0.2, t1 - t0)
    out, t = [], t0
    for tok, w in zip(toks, weights):
        d = span * w / total
        out.append({"text": tok, "start": t, "end": t + d * 0.9})
        t += d
    return out


def sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    return [p for p in parts if p.strip()]


# ── providers: each returns (audio_44k, words_or_None) for one chunk of text ──
_kokoro = None


def _kokoro_model():
    global _kokoro
    if _kokoro is None:
        from kokoro_onnx import Kokoro
        MODEL_DIR.mkdir(parents=True, exist_ok=True)
        for name, url in KOKORO_FILES.items():
            p = MODEL_DIR / name
            if not p.exists():
                print(f"  downloading voice model {name}…")
                urllib.request.urlretrieve(url, p)
        _kokoro = Kokoro(str(MODEL_DIR / "kokoro-v1.0.onnx"), str(MODEL_DIR / "voices-v1.0.bin"))
    return _kokoro


def _speakable(text: str) -> str:
    """Small fixes so TTS reads tech text naturally."""
    t = text.replace("₹", " rupees ").replace("%", " percent").replace("&", " and ")
    t = re.sub(r"\be\.g\.", "for example", t)
    return re.sub(r"\s+", " ", t).strip()


def tts_kokoro(text: str, vcfg: dict) -> tuple[np.ndarray, None]:
    k = _kokoro_model()
    pieces = []
    for s in sentences(text):
        audio, sr = k.create(_speakable(s), voice=vcfg.get("kokoro_voice", "am_michael"),
                             speed=float(vcfg.get("speed", 1.08)), lang=vcfg.get("kokoro_lang", "en-us"))
        pieces.append((s, resample(np.asarray(audio, np.float32), sr)))
    return pieces, None


def tts_edge(text: str, vcfg: dict):
    import edge_tts

    async def run():
        comm = edge_tts.Communicate(_speakable(text), vcfg.get("edge_voice", "en-US-AndrewMultilingualNeural"),
                                    rate=vcfg.get("rate", "+5%"), boundary="WordBoundary")
        buf, words = bytearray(), []
        async for ch in comm.stream():
            if ch["type"] == "audio":
                buf += ch["data"]
            elif ch["type"] == "WordBoundary":
                st = ch["offset"] / 1e7
                words.append({"text": ch["text"], "start": st, "end": st + ch["duration"] / 1e7})
        return bytes(buf), words
    data, words = asyncio.run(run())
    return [(text, decode(data, "mp3"))], words


def tts_elevenlabs(text: str, vcfg: dict):
    vid = vcfg.get("elevenlabs_voice_id", "pNInz6obpgDQGcFmaJgB")
    r = requests.post(
        f"https://api.elevenlabs.io/v1/text-to-speech/{vid}/with-timestamps",
        params={"output_format": "mp3_44100_128"},
        headers={"xi-api-key": os.environ["ELEVENLABS_API_KEY"]},
        json={"text": _speakable(text), "model_id": vcfg.get("elevenlabs_model", "eleven_multilingual_v2"),
              "voice_settings": {"stability": 0.45, "similarity_boost": 0.8, "style": 0.35}},
        timeout=300)
    r.raise_for_status()
    j = r.json()
    audio = decode(base64.b64decode(j["audio_base64"]), "mp3")
    al = j.get("alignment") or {}
    words, cur, st = [], "", None
    for ch, s, e in zip(al.get("characters", []), al.get("character_start_times_seconds", []),
                        al.get("character_end_times_seconds", [])):
        if ch.isspace():
            if cur:
                words.append({"text": cur, "start": st, "end": prev_e})
            cur, st = "", None
        else:
            if not cur:
                st = s
            cur += ch
            prev_e = e
    if cur:
        words.append({"text": cur, "start": st, "end": prev_e})
    return [(text, audio)], words


def tts_gemini(text: str, vcfg: dict):
    r = requests.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{vcfg.get('gemini_model', 'gemini-2.5-flash-preview-tts')}:generateContent",
        params={"key": os.environ["GEMINI_API_KEY"]},
        json={"contents": [{"parts": [{"text": "Say this like a confident, warm tech storyteller, "
                                                f"natural conversational pace: {_speakable(text)}"}]}],
              "generationConfig": {"responseModalities": ["AUDIO"], "speechConfig": {"voiceConfig": {
                  "prebuiltVoiceConfig": {"voiceName": vcfg.get("gemini_voice", "Charon")}}}}},
        timeout=300)
    r.raise_for_status()
    part = r.json()["candidates"][0]["content"]["parts"][0]["inlineData"]
    pcm = np.frombuffer(base64.b64decode(part["data"]), np.int16).astype(np.float32) / 32768
    return [(text, resample(pcm, 24000))], None


PROVIDERS = {"kokoro": tts_kokoro, "edge": tts_edge, "elevenlabs": tts_elevenlabs, "gemini": tts_gemini}


# ── main entry ─────────────────────────────────────────────
def synthesize_scenes(texts: list[str], vcfg: dict) -> tuple[np.ndarray, list[dict], list[tuple[float, float]]]:
    """Voice every scene. Returns (audio, words[{text,start,end,scene}], scene_spans)."""
    provider = vcfg.get("provider", "kokoro")
    fn = PROVIDERS[provider]
    chunks, words, spans, t = [], [], [], 0.0
    for si, text in enumerate(texts):
        pieces, exact = fn(text, vcfg)
        scene_start = t
        for pi, (ptext, audio) in enumerate(pieces):
            a0, a1 = speech_span(audio)
            if exact:
                for w in exact:
                    words.append({**w, "start": w["start"] + t, "end": w["end"] + t, "scene": si})
            else:
                for w in estimate_words(ptext, t + a0, t + a1):
                    words.append({**w, "scene": si})
            chunks.append(audio)
            t += len(audio) / SR
            gap = SENTENCE_GAP if pi < len(pieces) - 1 else 0
            if gap:
                chunks.append(np.zeros(int(gap * SR), np.float32))
                t += gap
        spans.append((scene_start, t))
        chunks.append(np.zeros(int(SCENE_GAP * SR), np.float32))
        t += SCENE_GAP
    audio = np.concatenate(chunks) if chunks else np.zeros(SR, np.float32)
    peak = np.abs(audio).max() or 1.0
    return (audio / peak * 0.9).astype(np.float32), words, spans
