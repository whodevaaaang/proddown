"""AI visuals for each reel scene, with automatic fallback so a post never fails.

Providers are tried in the order given in config (visuals.providers):
  gemini        Gemini image model (GEMINI_API_KEY). Free quota is small or absent on
                some accounts; it's best if you enable billing (about $0.04 per image).
  pollinations  Pollinations FLUX. Works with no key (slow: about 1 image per 15 s, may
                watermark). A free key from enter.pollinations.ai (POLLINATIONS_KEY) removes both.
  (built-in)    If every provider fails, a procedural abstract background is drawn.
"""
from __future__ import annotations

import base64
import os
import random
import time
import urllib.parse
from pathlib import Path

import cv2
import numpy as np
import requests

_last_anon_call = 0.0


def _gemini(prompt: str, out: Path, vcfg: dict) -> None:
    r = requests.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{vcfg.get('gemini_model', 'gemini-2.5-flash-image')}:generateContent",
        params={"key": os.environ["GEMINI_API_KEY"]},
        json={"contents": [{"parts": [{"text": prompt}]}],
              "generationConfig": {"responseModalities": ["IMAGE"],
                                   "imageConfig": {"aspectRatio": "9:16"}}},
        timeout=180)
    r.raise_for_status()
    for part in r.json()["candidates"][0]["content"]["parts"]:
        if "inlineData" in part:
            out.write_bytes(base64.b64decode(part["inlineData"]["data"]))
            return
    raise RuntimeError("Gemini returned no image")


def _pollinations(prompt: str, out: Path, vcfg: dict, seed: int) -> None:
    global _last_anon_call
    params = {"width": 864, "height": 1536, "model": vcfg.get("pollinations_model", "flux"),
              "seed": seed, "nologo": "true", "enhance": "false"}
    key = os.environ.get("POLLINATIONS_KEY")
    q = urllib.parse.quote(prompt[:900])
    if key:
        r = requests.get(f"https://gen.pollinations.ai/image/{q}", params=params,
                         headers={"Authorization": f"Bearer {key}"}, timeout=180)
    else:
        wait = 16 - (time.time() - _last_anon_call)     # anonymous tier: ~1 request / 15 s
        if wait > 0:
            time.sleep(wait)
        _last_anon_call = time.time()
        r = requests.get(f"https://image.pollinations.ai/prompt/{q}", params=params, timeout=180)
    r.raise_for_status()
    if not r.headers.get("content-type", "").startswith("image/"):
        raise RuntimeError(f"Pollinations returned {r.headers.get('content-type')}")
    out.write_bytes(r.content)


def procedural(out: Path, accent: str, accent2: str, seed: int) -> None:
    """Abstract dark background with glows and a grid, used when AI image generation fails."""
    rng = random.Random(seed)
    w, h = 864, 1536

    def rgb(hexs):
        hexs = hexs.lstrip("#")
        return np.array([int(hexs[i:i + 2], 16) for i in (0, 2, 4)], np.float32)

    small = np.zeros((h // 4, w // 4, 3), np.float32) + rgb("#0B0F1A")
    yy, xx = np.mgrid[0:h // 4, 0:w // 4]
    for col in (accent, accent2, accent):
        cx, cy, rad = rng.uniform(0, w / 4), rng.uniform(0, h / 4), rng.uniform(60, 160)
        g = np.exp(-((xx - cx) ** 2 + (yy - cy) ** 2) / (2 * rad ** 2))[..., None]
        small += g * rgb(col) * rng.uniform(0.16, 0.30)
    img = cv2.resize(np.clip(small, 0, 255).astype(np.uint8), (w, h), interpolation=cv2.INTER_CUBIC)
    grid = img.copy()
    for x in range(0, w, 48):
        cv2.line(grid, (x, 0), (x, h), (255, 255, 255), 1, cv2.LINE_AA)
    for y in range(0, h, 48):
        cv2.line(grid, (0, y), (w, y), (255, 255, 255), 1, cv2.LINE_AA)
    img = cv2.addWeighted(img, 0.94, grid, 0.06, 0)
    cv2.imwrite(str(out), cv2.cvtColor(img, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 92])


def generate(prompt: str, out: Path, vcfg: dict, accent: str, accent2: str, seed: int) -> str:
    """Write an image for `prompt` to `out`. Returns the provider that produced it."""
    full = f"{prompt.strip().rstrip('.')}. {vcfg.get('style', '')}".strip()
    for provider in vcfg.get("providers", ["pollinations"]):
        if provider == "gemini" and not os.environ.get("GEMINI_API_KEY"):
            continue
        for attempt in range(2):
            try:
                if provider == "gemini":
                    _gemini(full, out, vcfg)
                else:
                    _pollinations(full, out, vcfg, seed + attempt)
                if cv2.imread(str(out)) is not None:
                    return provider
            except Exception as e:
                print(f"    {provider} image failed ({e.__class__.__name__}: {str(e)[:120]})")
    procedural(out, accent, accent2, seed)
    return "procedural"
