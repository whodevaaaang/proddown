"""Write one post from a real source document using an LLM."""
import json
import os
import re
import time

import requests

from src.sources import Source

SCHEMA = """Return ONLY valid JSON (no markdown fences) in exactly this shape:
{
  "usable": true,
  "topic": "short topic name, e.g. 'Cloudflare regex outage 2019'",
  "hook": "cover headline, max 9 words, creates curiosity; wrap the 1-3 most striking words in **double asterisks**",
  "subhook": "one line under the hook, max 14 words",
  "slides": [
    {"heading": "max 7 words", "body": "max 45 words; wrap 1-3 key terms in **double asterisks**", "code": "optional: a real command/config/code line from the source, max 5 lines, else empty string"}
  ],
  "cta": "closing line for the last slide, max 14 words",
  "caption": "Instagram caption: 2-4 short paragraphs telling the story, ending with a question that invites comments. No hashtags here.",
  "hashtags": ["#tag", "..."],
  "yt_title": "YouTube Shorts title, max 80 characters, curiosity-driven, no hashtags",
  "yt_description": "2-3 sentence YouTube description",
  "yt_tags": ["tag", "..."],
  "reel_script": {
    "scenes": [
      {"type": "hook", "narration": "...", "headline": "3-7 punchy words with 1-2 **highlighted**", "visual": "image prompt"},
      {"type": "image", "narration": "...", "kicker": "2-4 WORD LABEL", "headline": "optional 2-6 words", "visual": "image prompt"},
      {"type": "stat", "narration": "...", "value": "440", "prefix": "$", "suffix": "M", "label": "max 6 words"},
      {"type": "terminal", "narration": "...", "lines": ["$ a real command from the source", "a real output line"], "error": true},
      {"type": "flow", "narration": "...", "nodes": ["Step A", "Step B", "Step C"], "fail": 1, "note": "max 8 words"},
      {"type": "timeline", "narration": "...", "events": [{"time": "9:37 AM", "text": "max 6 words"}]},
      {"type": "compare", "narration": "...", "a_title": "EXPECTED", "a_text": "max 7 words", "b_title": "ACTUAL", "b_text": "max 7 words"},
      {"type": "list", "narration": "...", "title": "max 5 words", "items": ["max 6 words", "..."]},
      {"type": "lesson", "narration": "...", "text": "max 9 words with 1-2 **highlighted**", "visual": "optional image prompt"},
      {"type": "shot", "narration": "...", "set": "datacenter|desk|monitor|controlroom", "action": "idle|walk|run|sit|type|no|yes|wave|thumbsup|fall|jump|shocked|sad|stand", "event": "none|fail_wave|alarm|overshoot|screens_down|recover", "camera": "push|dolly|orbit|low|top|handheld", "kicker": "optional 2-4 WORD LABEL", "headline": "optional 2-6 words", "screen_title": "desk/monitor only: window title", "screen_lines": ["desk/monitor only: up to 4 short lines shown typing on the screen"]}
    ]
  }
}"""


def build_prompt(cfg: dict, pillar: str, src: Source) -> str:
    p = cfg["pillars"][pillar]
    return f"""You write posts for "{cfg['page_name']}", an Instagram + YouTube Shorts page.
Series: {p['label']}
Audience: {cfg['audience']}
Tone: {cfg['tone']}
Language: {cfg['language']}

WHAT TO MAKE:
{p['style'].strip()}

HARD RULES:
- Use ONLY facts found in the SOURCE below. Do not add numbers, dates, names or causes that are
  not in the source. If the source is unclear about something, leave it out.
- No generic filler ("In today's digital world...", "Let's dive in"). Every slide must teach
  something specific.
- {cfg['slides_min']} to {cfg['slides_max']} content slides. Each slide readable in about 5 seconds.
- Exactly {cfg['hashtag_count']} hashtags, mixing broad and niche.
- If the source does not support a good, accurate post, return {{"usable": false}} and nothing else.

REEL SCRIPT RULES (this becomes an animated, voiced video; the example above lists every scene type):
- 7 to 9 scenes, total narration 110-150 words (about 50 seconds spoken). Each scene's
  narration is 1-2 short spoken sentences; the animation on screen must MATCH what is being said.
- Scene 1 is ALWAYS "hook": narration max 14 words that creates tension or surprise; the headline
  is the on-screen version of it. Last scene is ALWAYS "lesson".
- "shot" scenes are 3D story moments acted by the page's robot engineer (our recurring character):
  datacenter = server aisle (fail_wave: racks die in a wave; recover: lights come back),
  desk = robot at a desk with a monitor, monitor = close-up of that screen (overshoot: a progress
  bar blows past the "intended" mark), controlroom = wall of dashboards (screens_down: they die).
  Use shots for the STORY beats (what people did, what broke, the reaction), about 3-5 per reel.
  The hook may also carry "set" to play over a 3D shot. Consecutive shots hard-cut like a film.
- In between, use at least 4 DIFFERENT scene types, picking the one that best SHOWS that beat:
  numbers → stat (value must be a plain number from the source, e.g. "4.3" with suffix "HRS");
  a command/config/code from the source → terminal (CVE posts: never show exploit commands or
  payloads; only patch/upgrade or detection commands, or skip terminal);
  how parts connect or a chain of failure → flow (fail = index of the node that broke, or null);
  sequence of events with times/dates → timeline; intention vs reality → compare;
  actions to take → list (max 4 items); a dramatic moment → image.
- Write for the ear: natural spoken sentences, no lists, brackets or emojis in narration.
  Write numbers, dates and times as digits ("2017", "9:37 AM", "$440 million"); the voice reads them correctly.
- Only facts from the source, including numbers, times and commands. If the source has no command,
  don't invent one.
- "visual" prompts (hook, image and optionally lesson): cinematic symbolic scenes; vary framing.
  Never ask for text, letters, readable screens, logos, real people or real company names.

SOURCE TITLE: {src.title}
SOURCE URL: {src.url or 'n/a'}
--- SOURCE START ---
{src.text}
--- SOURCE END ---

{SCHEMA}"""


def _extract_json(text: str) -> dict:
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError(f"LLM did not return JSON:\n{text[:400]}")
    return json.loads(text[start:end + 1])


GEMINI = "https://generativelanguage.googleapis.com/v1beta"
_SKIP = re.compile(r"image|tts|audio|live|embed|transcribe|omni|computer|robotics|vision|aqa|learnlm|gemma|banana|translate|exp")
_working_model = None


def gemini_text_models() -> list[str]:
    """Ask the API which Flash text models this key can use, best first.

    Google retires model names regularly, so we never rely on a hard-coded one alone."""
    r = requests.get(f"{GEMINI}/models", params={"key": os.environ["GEMINI_API_KEY"], "pageSize": 1000}, timeout=60)
    r.raise_for_status()
    names = [m["name"].split("/", 1)[-1] for m in r.json().get("models", [])
             if "generateContent" in m.get("supportedGenerationMethods", [])]
    flash = [n for n in names if "flash" in n and not _SKIP.search(n)]

    def rank(n):
        v = re.search(r"gemini-(\d+(?:\.\d+)?)", n)
        return ("-lite" not in n, "preview" not in n, float(v.group(1)) if v else 0.0)
    return sorted(flash, key=rank, reverse=True)


def _call_gemini(prompt: str, model: str) -> str:
    global _working_model
    tried, candidates = [], []
    if _working_model:
        candidates.append(_working_model)
    if model and model != "auto":
        candidates.append(model)
    candidates.append("__discover__")
    last = None
    for m in candidates:
        if m == "__discover__":
            extra = [x for x in gemini_text_models() if x not in tried]
            print(f"  available Gemini models: {extra[:6]}")
            candidates.extend(extra[:6])
            continue
        if m in tried:
            continue
        tried.append(m)
        r = None
        for attempt in range(3):                       # overloaded (503/500) or rate-limited → wait, retry
            try:
                r = requests.post(
                    f"{GEMINI}/models/{m}:generateContent",
                    params={"key": os.environ["GEMINI_API_KEY"]},
                    json={"contents": [{"parts": [{"text": prompt}]}],
                          "generationConfig": {"responseMimeType": "application/json", "temperature": 0.7}},
                    timeout=240,
                )
            except requests.RequestException as e:
                print(f"  model {m}: network error {e.__class__.__name__}, retrying")
                time.sleep(5 * (attempt + 1))
                continue
            if r.status_code in (500, 502, 503, 504) or (r.status_code == 429 and attempt == 0):
                print(f"  model {m} busy ({r.status_code}), retrying in {10 * (attempt + 1)}s")
                time.sleep(10 * (attempt + 1))
                continue
            break
        if r is None or r.status_code >= 400:
            print(f"  model {m} unavailable ({r.status_code if r is not None else 'network'}), trying another")
            last = r
            continue
        if _working_model != m:
            print(f"  using Gemini model: {m}")
        _working_model = m
        parts = r.json()["candidates"][0]["content"]["parts"]
        return "".join(p.get("text", "") for p in parts if not p.get("thought"))
    raise RuntimeError(f"No usable Gemini model for this key (last: {last.status_code if last is not None else '?'} "
                       f"{last.text[:300] if last is not None else ''})")


def _call_anthropic(prompt: str, model: str) -> str:
    r = requests.post(
        "https://api.anthropic.com/v1/messages",
        headers={"x-api-key": os.environ["ANTHROPIC_API_KEY"], "anthropic-version": "2023-06-01",
                 "content-type": "application/json"},
        json={"model": model, "max_tokens": 4500, "messages": [{"role": "user", "content": prompt}]},
        timeout=180,
    )
    r.raise_for_status()
    return "".join(b.get("text", "") for b in r.json()["content"])


def call_llm(cfg: dict, prompt: str) -> str:
    llm = cfg["llm"]
    if llm["provider"] == "anthropic":
        return _call_anthropic(prompt, llm["anthropic_model"])
    return _call_gemini(prompt, llm["gemini_model"])


class Unusable(Exception):
    """The LLM judged the source not good enough for a post."""


def validate(post: dict, cfg: dict) -> dict:
    if post.get("usable") is False:
        raise Unusable()
    for key in ("hook", "slides", "caption", "hashtags"):
        if not post.get(key):
            raise ValueError(f"Generated post is missing '{key}'")
    if len(post["slides"]) < cfg["slides_min"]:
        raise ValueError("Generated post has too few slides")
    post["slides"] = post["slides"][: min(cfg["slides_max"], 8)]   # IG carousel max 10 incl. cover+CTA
    post["hashtags"] = [h if h.startswith("#") else f"#{h}" for h in post["hashtags"]][:30]
    post.setdefault("topic", post["hook"].replace("*", ""))
    post.setdefault("subhook", "")
    post.setdefault("cta", "Follow for real engineering stories.")
    post.setdefault("yt_title", post["topic"])
    post.setdefault("yt_description", "")
    post.setdefault("yt_tags", [h.lstrip("#") for h in post["hashtags"]])
    post["yt_title"] = post["yt_title"].replace("#", "").strip()[:90]
    for s in post["slides"]:
        s.setdefault("code", "")
    post["reel_script"] = {"scenes": normalize_scenes(post, (post.get("reel_script") or {}).get("scenes") or [])}
    return post


def _short(x, n):
    x = re.sub(r"\s+", " ", str(x or "")).strip()
    return x if len(x) <= n else x[: n - 1].rsplit(" ", 1)[0] + "…"


SETS = {"datacenter", "desk", "monitor", "controlroom"}
ACTIONS = {"idle", "walk", "run", "sit", "type", "no", "yes", "wave", "thumbsup", "fall", "jump", "shocked", "sad", "stand"}
EVENTS = {"none", "fail_wave", "alarm", "overshoot", "screens_down", "recover"}
CAMERAS = {"push", "dolly", "orbit", "low", "top", "handheld"}


def normalize_scenes(post: dict, scenes: list) -> list:
    """Coerce the LLM's scenes into shapes the animation runtime can always draw."""
    out = []
    for sc in scenes:
        nar = (sc.get("narration") or "").strip()
        if not nar:
            continue
        t = sc.get("type", "image")
        sc = {**sc, "narration": nar}
        if t == "stat" and not re.fullmatch(r"-?[\d,]+(\.\d+)?", str(sc.get("value", "")).strip()):
            t = "image"
            sc.setdefault("kicker", _short(f"{sc.get('prefix', '')}{sc.get('value', '')}{sc.get('suffix', '')}", 24))
        if t == "terminal" and not sc.get("lines"):
            t = "image"
        if t == "flow" and len(sc.get("nodes") or []) < 2:
            t = "image"
        if t == "timeline" and not sc.get("events"):
            t = "image"
        if t == "list" and not sc.get("items"):
            t = "image"
        if t == "compare" and not (sc.get("a_text") and sc.get("b_text")):
            t = "image"
        if t == "shot" and sc.get("set") not in SETS:
            t = "image"
        if t not in ("hook", "image", "stat", "terminal", "flow", "timeline", "compare", "list", "lesson", "shot"):
            t = "image"
        sc["type"] = t
        if t == "hook":
            sc["headline"] = _short(sc.get("headline") or post["hook"], 60)
        elif t == "image":
            sc["kicker"] = _short(sc.get("kicker", ""), 24).upper()
            sc["headline"] = _short(sc.get("headline", ""), 40)
            sc.setdefault("visual", post["topic"])
        elif t == "stat":
            sc["value"] = str(sc["value"]).strip()
            sc["prefix"], sc["suffix"] = _short(sc.get("prefix", ""), 3), _short(sc.get("suffix", ""), 5)
            sc["label"] = _short(sc.get("label", ""), 40)
        elif t == "terminal":
            sc["lines"] = [_short(l, 70) for l in sc["lines"][:5]]
        elif t == "flow":
            sc["nodes"] = [_short(n, 22) for n in sc["nodes"][:4]]
            f = sc.get("fail")
            sc["fail"] = f if isinstance(f, int) and 0 <= f < len(sc["nodes"]) else None
            sc["note"] = _short(sc.get("note", ""), 50)
        elif t == "timeline":
            sc["events"] = [{"time": _short(e.get("time", ""), 14), "text": _short(e.get("text", ""), 40)}
                            for e in sc["events"][:4] if isinstance(e, dict)]
        elif t == "compare":
            for k, n in (("a_title", 14), ("b_title", 14), ("a_text", 46), ("b_text", 46)):
                sc[k] = _short(sc.get(k, ""), n)
            sc["a_title"] = sc["a_title"] or "EXPECTED"
            sc["b_title"] = sc["b_title"] or "ACTUAL"
        elif t == "list":
            sc["title"] = _short(sc.get("title", ""), 34)
            sc["items"] = [_short(i, 40) for i in sc["items"][:4]]
        elif t == "lesson":
            sc["text"] = _short(sc.get("text") or nar, 70)
        elif t == "shot":
            sc["action"] = sc.get("action") if sc.get("action") in ACTIONS else "idle"
            sc["event"] = sc.get("event") if sc.get("event") in EVENTS else "none"
            sc["camera"] = sc.get("camera") if sc.get("camera") in CAMERAS else "push"
            sc["kicker"] = _short(sc.get("kicker", ""), 24).upper()
            sc["headline"] = _short(sc.get("headline", ""), 40)
            sc["screen_title"] = _short(sc.get("screen_title", ""), 30)
            sc["screen_lines"] = [_short(l, 34) for l in (sc.get("screen_lines") or [])[:4]]
        if t == "hook" and sc.get("set") not in SETS:
            sc.pop("set", None)
        out.append(sc)
    if len(out) < 4:
        raise ValueError("Generated reel script has too few usable scenes")
    if out[0]["type"] != "hook":
        out[0] = {**out[0], "type": "hook", "headline": _short(post["hook"], 60)}
        out[0].setdefault("visual", post["topic"])
    return out[:10]


def generate_post(cfg: dict, pillar: str, src: Source, attempts: int = 2) -> dict:
    prompt = build_prompt(cfg, pillar, src)
    last = None
    for _ in range(attempts):
        try:
            post = validate(_extract_json(call_llm(cfg, prompt)), cfg)
            post.update({"pillar": pillar, "source_id": src.id, "source_url": src.url,
                         "source_title": src.title, "grounded": src.extra.get("grounded", True)})
            return post
        except Unusable:
            raise
        except (ValueError, KeyError, json.JSONDecodeError) as e:
            last = e
    raise RuntimeError(f"Could not generate a valid post: {last}")
