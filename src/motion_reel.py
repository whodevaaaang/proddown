"""Motion-graphics reel: voice-timed animated scenes rendered in headless Chromium.

Python plans everything (scene timing from the voice, animation cue times, sound effects,
camera shakes, flashes), then the HTML runtime in templates/reel.html draws each frame
deterministically from that plan. Frames are captured as JPEGs and piped to ffmpeg.

Scene types the script can use:
  hook      big kinetic headline slamming in word by word over an AI image
  image     AI image with cinematic motion, a kicker label and an optional headline
  stat      a number counting up inside a drawing ring, with a typed label
  terminal  a terminal window typing a real command/output; can end in a red error
  flow      boxes connected by arrows; one can fail (turns red, X, shake, cascade)
  timeline  a line drawing down with timestamped events popping in
  compare   "expected vs actual" cards slamming in
  list      numbered steps popping in
  lesson    the takeaway, highlighted word by word
"""
from __future__ import annotations

import base64
import json
import random
import re
import subprocess
from pathlib import Path

from src import images, sfx, voice

ROOT = Path(__file__).resolve().parent.parent
FPS = 30
LEAD = 0.35
OUTRO = 2.7
TRANS = ["whip", "zoom", "up"]
MAX_IMAGES = 5


def _cue_times(sc: dict, s: float, e: float, ev: dict, events: list, impulses: list, flashes: list,
               theme: dict) -> None:
    d = e - s
    t = sc["type"]
    if t == "hook":
        n = max(1, len(re.findall(r"\S+", sc["headline"].replace("**", ""))))
        spread = min(1.1, 0.55 * d)
        ev["words"] = [s + 0.05 + spread * i / n for i in range(n)]
        events += [(ev["words"][0] - 0.02, "impact", 0.9)]
        impulses.append([ev["words"][0], 16])
        flashes.append([ev["words"][0], "#ffffff", 0.55])
        hi_idx = _hi_indices(sc["headline"])
        for i, wt in enumerate(ev["words"][1:], start=1):
            events.append((wt, "pop_hi" if i in hi_idx else "pop", 0.5 if i in hi_idx else 0.3))
            if i in hi_idx:
                impulses.append([wt, 8])
    elif t == "image":
        ev["kicker"], ev["headline"] = s + 0.25, s + 0.4
        if sc.get("kicker"):
            events.append((ev["kicker"], "pop", 0.4))
    elif t == "stat":
        ev["count0"] = s + 0.25
        ev["count1"] = ev["count0"] + min(1.4, max(0.6, 0.45 * d))
        ev["label"] = ev["count1"] + 0.1
        events += [(ev["count0"], "riser", 0.5), (ev["count1"], "ding", 0.9), (ev["count1"], "pop_hi", 0.5)]
        impulses.append([ev["count1"], 7])
        flashes.append([ev["count1"], theme["accent"], 0.18])
    elif t == "terminal":
        lines, cur = [], s + 0.45
        raw = sc["lines"]
        cmd_chars = sum(len(re.sub(r"^\s*[$>]\s?", "", l)) for l in raw if re.match(r"^\s*[$>]", l))
        cps = max(24.0, cmd_chars / max(0.4, 0.55 * d)) if cmd_chars else 24.0
        for i, l in enumerate(raw):
            is_cmd = bool(re.match(r"^\s*[$>]", l))
            text = re.sub(r"^\s*[$>]\s?", "", l) if is_cmd else l
            err = bool(sc.get("error")) and i == len(raw) - 1
            if is_cmd:
                t0, t1 = cur, cur + len(text) / cps
                k, last = 0, -1.0
                while k < len(text):                       # typing clicks
                    ct = t0 + k / cps
                    if ct - last >= 0.045:
                        events.append((ct, "click", 1.0))
                        last = ct
                    k += 1
                cur = t1 + 0.28
            else:
                t0 = t1 = cur
                cur += 0.32
            lines.append({"text": text, "cmd": is_cmd, "err": err, "t0": t0, "t1": t1})
            if err:
                ev["error"] = t0
        ev["lines"] = lines
        ev.setdefault("error", None)
        if ev["error"]:
            events += [(ev["error"], "impact", 0.8), (ev["error"], "glitch", 0.8)]
            impulses.append([ev["error"], 18])
            flashes.append([ev["error"], "#ff2d2d", 0.42])
    elif t == "flow":
        n = len(sc["nodes"])
        step = min(0.55, 0.5 * d / max(n, 1))
        ev["nodes"] = [s + 0.3 + i * step for i in range(n)]
        ev["arrows"] = [ev["nodes"][i + 1] - 0.18 for i in range(n - 1)]
        for nt in ev["nodes"]:
            events.append((nt, "pop", 0.4))
        fail = sc.get("fail")
        ev["fail"] = min(ev["nodes"][-1] + 0.45, e - 0.45) if isinstance(fail, int) and 0 <= fail < n else None
        if ev["fail"]:
            events += [(ev["fail"], "impact", 0.85), (ev["fail"], "glitch", 0.7)]
            impulses.append([ev["fail"], 18])
            flashes.append([ev["fail"], "#ff2d2d", 0.38])
        ev["note"] = (ev["fail"] or ev["nodes"][-1]) + 0.5
    elif t == "timeline":
        n = len(sc["events"])
        ev["events"] = [s + 0.35 + i * min(0.9, 0.65 * d / max(n, 1)) for i in range(n)]
        for et in ev["events"]:
            events.append((et, "pop", 0.45))
    elif t == "compare":
        ev["a"], ev["b"] = s + 0.2, s + max(0.9, 0.45 * d)
        events += [(ev["a"], "whoosh_soft", 0.7), (ev["b"], "impact", 0.7)]
        impulses.append([ev["b"] + 0.2, 12])
    elif t == "list":
        n = len(sc["items"])
        ev["items"] = [s + 0.5 + i * min(0.7, 0.6 * d / max(n, 1)) for i in range(n)]
        for it in ev["items"]:
            events.append((it, "pop_hi", 0.4))
    elif t == "shot":
        if sc.get("kicker"):
            events.append((s + 0.2, "pop", 0.35))
        evn, act = sc.get("event", "none"), sc.get("action", "idle")
        if evn == "fail_wave":
            events += [(s + 0.1, "powerdown", 0.9), (s + 0.4, "alarm", 0.7)]
            impulses.append([s + 0.3, 10])
            flashes.append([s + 0.25, "#ff2d2d", 0.3])
        elif evn == "alarm":
            events.append((s + 0.1, "alarm", 0.6))
        elif evn == "overshoot":
            events += [(s + 1.0, "glitch", 0.5), (s + 1.1, "alarm", 0.45)]
            impulses.append([s + 1.1, 6])
        elif evn == "screens_down":
            events += [(s + 0.45, "glitch", 0.7), (s + 0.5, "powerdown", 0.6)]
        elif evn == "recover":
            events += [(s + 0.2, "riser", 0.5), (s + 0.9, "ding", 0.8)]
            flashes.append([s + 0.9, theme["accent2"], 0.2])
        if act == "fall":
            events.append((s + 0.6, "impact", 0.6))
            impulses.append([s + 0.7, 8])
        elif act in ("jump", "shocked"):
            events.append((s + 0.15, "pop_hi", 0.4))
    elif t == "lesson":
        ev["text0"], ev["textEnd"] = s + 0.3, max(s + 0.9, e - 0.3)
        events.append((s + 0.05, "impact", 0.45))


def _hi_indices(headline: str) -> set[int]:
    out, hi, i = set(), False, 0
    for part in headline.split("**"):
        for _ in part.split():
            if hi:
                out.add(i)
            i += 1
        hi = not hi
    return out


def _caption_groups(words: list[dict], max_words: int = 3, gap: float = 0.3) -> list[dict]:
    groups, cur = [], []
    for w in words:
        if cur and (len(cur) >= max_words or w["scene"] != cur[-1]["scene"]
                    or w["start"] - cur[-1]["end"] > gap or re.search(r"[.!?,;:]$", cur[-1]["text"])):
            groups.append(cur)
            cur = []
        cur.append(w)
    if cur:
        groups.append(cur)
    out = []
    for i, g in enumerate(groups):
        end = g[-1]["end"] + 0.15
        if i + 1 < len(groups):
            end = min(end, groups[i + 1][0]["start"] - 0.01)
        clean = [{"text": re.sub(r"[.,;:]+$", "", re.sub(r"[^\w'%₹$.?!-]", "", w["text"])) or w["text"],
                  "start": w["start"], "end": w["end"]} for w in g]
        out.append({"start": g[0]["start"], "end": end, "words": clean})
    return out


def plan(post: dict, cfg: dict, work: Path) -> tuple[dict, list, "voice.np.ndarray"]:
    scenes = post["reel_script"]["scenes"]
    pillar = cfg["pillars"].get(post.get("pillar", "idea"), {})
    theme = {"bg": cfg["theme"]["background"], "surface": cfg["theme"]["surface"],
             "text": cfg["theme"]["text"], "muted": cfg["theme"]["muted"],
             "accent": pillar.get("accent", cfg["theme"]["accent"]),
             "accent2": pillar.get("accent2", cfg["theme"]["accent2"])}

    # voice → exact scene spans
    audio, words, spans = voice.synthesize_scenes([s["narration"] for s in scenes], cfg.get("voice", {}))
    for w in words:
        w["start"] += LEAD
        w["end"] += LEAD
    starts = [0.0] + [LEAD + spans[i][0] - 0.12 for i in range(1, len(scenes))]
    ends = starts[1:] + [LEAD + spans[-1][1] + 0.1]
    speech_end = ends[-1]
    total = speech_end + OUTRO

    # visuals: hook + image scenes first, then backgrounds for others while budget lasts
    vcfg = {**cfg.get("visuals", {})}
    vcfg["style"] = (vcfg.get("style", "") + " " + pillar.get("mood", "")).strip()
    want = [i for i, s in enumerate(scenes) if s["type"] in ("hook", "image") and s.get("visual") and not s.get("set")]
    want += [i for i, s in enumerate(scenes) if i not in want and s.get("visual") and not s.get("set")]
    want = sorted(want[:MAX_IMAGES])
    img_uri, used = {}, []
    for i in want:
        p = work / f"scene{i + 1:02d}.jpg"
        if not p.exists():
            used.append(images.generate(scenes[i]["visual"], p, vcfg, theme["accent"], theme["accent2"], 1000 + i))
        img_uri[i] = f"__BASE__/work/{p.name}"
    print(f"  visuals: {used or 'cached'}")

    rng = random.Random(post.get("topic", ""))
    trans = ["none"]
    for i in range(1, len(scenes)):
        if scenes[i].get("set") and scenes[i - 1].get("set"):
            trans.append("cut")
        else:
            trans.append(TRANS[(i - 1) % len(TRANS)])
    events = [(0.0, "whoosh_soft", 0.3)]
    impulses, flashes, out_scenes = [], [], []
    for i, sc in enumerate(scenes):
        s, e = starts[i], ends[i]
        ev = {}
        _cue_times(sc, s, e, ev, events, impulses, flashes, theme)
        if i > 0:
            events.append((s - 0.05, "whoosh_soft", 0.45) if trans[i] == "cut" else (s - 0.12, "whoosh", 0.65))
        out_scenes.append({**{k: v for k, v in sc.items() if k not in ("narration", "visual")},
                           "index": i, "start": s, "end": e, "ev": ev,
                           "trans": trans[i], "nextTrans": trans[i + 1] if i + 1 < len(scenes) else "zoom",
                           "img": img_uri.get(i), "pan": [rng.uniform(-1, 1), rng.uniform(-1, 1)]})
    events += [(speech_end - 0.1, "whoosh", 0.7), (speech_end + 0.3, "impact", 0.55)]

    data = {"theme": theme, "series": pillar.get("label", cfg["page_name"]), "handle": cfg["handle"],
            "outroLine": cfg.get("outro_line", "Real engineering stories, every day."),
            "total": total, "speechEnd": speech_end, "scenes": out_scenes,
            "groups": _caption_groups(words), "impulses": impulses, "flashes": flashes,
            "preload": list(img_uri.values()), "has3d": any(s.get("set") for s in scenes),
            "robotUrl": "__BASE__/assets/3d/RobotExpressive.glb"}
    return data, events, audio


def _serve(work: Path):
    """Serve the project root at / and the work folder at /work/ on a random local port."""
    import http.server
    import threading

    class H(http.server.SimpleHTTPRequestHandler):
        def translate_path(self, path):
            path = path.split("?", 1)[0]
            if path.startswith("/work/"):
                return str(work / path[len("/work/"):])
            return str(ROOT / path.lstrip("/"))

        def log_message(self, *a):
            pass

    H.extensions_map = {**H.extensions_map, ".js": "text/javascript", ".glb": "model/gltf-binary"}
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def render(post: dict, cfg: dict, out: Path, work: Path, stills: list[float] | None = None) -> Path:
    from playwright.sync_api import sync_playwright
    import os

    work.mkdir(parents=True, exist_ok=True)
    data, events, audio = plan(post, cfg, work)
    total = data["total"]
    print(f"  plan: {len(data['scenes'])} scenes, {total:.1f}s, {len(events)} sound cues")

    # audio
    track = None
    mdir = ROOT / "assets" / "music"
    tracks = [p for p in mdir.glob("*") if p.suffix.lower() in (".mp3", ".wav", ".m4a", ".aac")]
    if tracks:
        track = voice.decode(random.choice(tracks))
    wav = work / "mix.wav"
    sfx.mix(audio, LEAD, total, events, track, cfg.get("reel", {}).get("music_volume", 0.22), wav)

    # page, served over a local HTTP server (ES modules and 3D models can't load from file://)
    server, base = _serve(work)
    html = (ROOT / "templates" / "reel.html").read_text(encoding="utf-8")
    html = html.replace("__FONTS__", f"{base}/assets/fonts")
    html = html.replace('<script type="importmap">',
                        f"<script>window.REEL = {json.dumps(data)};</script>\n<script type=\"importmap\">", 1)
    html = html.replace("__BASE__", base)
    (work / "reel.html").write_text(html, encoding="utf-8")
    page_url = f"{base}/work/reel.html"

    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", str(FPS),
           "-c:v", "mjpeg", "-i", "-", "-i", str(wav),
           "-map", "0:v", "-map", "1:a", "-t", f"{total:.3f}",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(out)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    launch = {"args": ["--font-render-hinting=none", "--disable-lcd-text", "--use-gl=angle",
                       "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"]}
    if os.environ.get("CHROME_PATH"):
        launch["executable_path"] = os.environ["CHROME_PATH"]
    with sync_playwright() as p:
        browser = p.chromium.launch(**launch)
        page = browser.new_page(viewport={"width": 1080, "height": 1920}, device_scale_factor=1)
        page.goto(page_url)
        page.wait_for_function("window.READY === true", timeout=120000)
        err = page.evaluate("window.WORLD_ERROR || null")
        if err:
            print(f"  3D world failed, falling back to 2D: {err[:300]}")
        cdp = page.context.new_cdp_session(page)
        if stills is not None:                       # debug: just grab a few frames
            for st in stills:
                page.evaluate(f"window.seek({st:.4f})")
                (work / f"still_{st:06.2f}.jpg").write_bytes(base64.b64decode(
                    cdp.send("Page.captureScreenshot", {"format": "jpeg", "quality": 85})["data"]))
            browser.close()
            server.shutdown()
            proc.stdin.close()
            proc.kill()
            return data
        n = int(total * FPS)
        cover_t = max(0.5, data["scenes"][0]["end"] - 0.25)
        for f in range(n):
            t = f / FPS
            page.evaluate(f"window.seek({t:.4f})")
            shot = cdp.send("Page.captureScreenshot", {"format": "jpeg", "quality": 88, "optimizeForSpeed": True})
            proc.stdin.write(base64.b64decode(shot["data"]))
            if f % (FPS * 10) == 0:
                print(f"    frame {f}/{n}")
        page.evaluate(f"window.seek({cover_t:.4f})")
        (out.parent / "reel_cover.jpg").write_bytes(
            base64.b64decode(cdp.send("Page.captureScreenshot", {"format": "jpeg", "quality": 92})["data"]))
        browser.close()
    server.shutdown()
    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError("ffmpeg failed while encoding the reel")
    return out
