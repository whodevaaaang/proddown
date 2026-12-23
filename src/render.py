"""Turn a post (dict) into 1080x1350 JPEG slides using an HTML template + headless Chromium."""
import html
import os
import re
from pathlib import Path

from jinja2 import Environment, FileSystemLoader
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
TEMPLATES = ROOT / "templates"
FONT_DIR = (ROOT / "assets" / "fonts").as_uri()


def _bold(text: str) -> str:
    """Escape HTML, then turn **word** into <b>word</b>."""
    safe = html.escape(text)
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", safe)


def _hook_html(hook: str) -> str:
    if "**" in hook:
        return re.sub(r"\*\*(.+?)\*\*", r"<em>\1</em>", html.escape(hook))
    words = html.escape(hook).split()
    if len(words) < 3:
        return " ".join(words)
    return " ".join(words[:-2]) + f" <em>{' '.join(words[-2:])}</em>"


# Feed posts are 4:5. Reels are 9:16 and keep text clear of Instagram's own
# buttons (right edge) and caption area (bottom).
LAYOUTS = {
    "post": {"height": 1350, "inset": "90px 90px 150px 90px"},
    "reel": {"height": 1920, "inset": "220px 170px 460px 90px"},
}


def slide_contexts(post: dict, cfg: dict, layout: str = "post") -> list[dict]:
    total = len(post["slides"]) + 2
    pillar = cfg.get("pillars", {}).get(post.get("pillar", ""), {})
    theme = {**cfg["theme"], **{k: pillar[k] for k in ("accent", "accent2") if k in pillar}}
    base = {"t": theme, "handle": cfg["handle"], "page_name": cfg["page_name"],
            "series": pillar.get("label", cfg["page_name"]),
            "font_dir": FONT_DIR, "total": total, "layout": layout, **LAYOUTS[layout]}
    out = [{**base, "kind": "cover", "index": 1,
            "hook_html": _hook_html(post["hook"]), "subhook": post.get("subhook", "")}]
    for i, s in enumerate(post["slides"], start=1):
        out.append({**base, "kind": "content", "index": i + 1, "number": i,
                    "heading": s["heading"], "body_html": _bold(s["body"]),
                    "code": (s.get("code") or "").strip()})
    out.append({**base, "kind": "cta", "index": total, "cta": post.get("cta", "")})
    return out


def render_post(post: dict, cfg: dict, out_dir: Path, layout: str = "post") -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=True)
    tpl = env.get_template("slide.html")

    launch = {"args": ["--font-render-hinting=none"]}
    if os.environ.get("CHROME_PATH"):
        launch["executable_path"] = os.environ["CHROME_PATH"]

    paths = []
    with sync_playwright() as p:
        browser = p.chromium.launch(**launch)
        page = browser.new_page(viewport={"width": 1080, "height": LAYOUTS[layout]["height"]},
                                device_scale_factor=1)
        for ctx in slide_contexts(post, cfg, layout):
            html_file = out_dir / f"_slide{ctx['index']}.html"
            html_file.write_text(tpl.render(**ctx), encoding="utf-8")
            page.goto(html_file.as_uri())
            page.wait_for_selector("body[data-ready='1']", timeout=15000)
            img = out_dir / f"{ctx['index']:02d}.jpg"
            page.screenshot(path=str(img), type="jpeg", quality=92)
            html_file.unlink()
            paths.append(img)
        browser.close()
    return paths
