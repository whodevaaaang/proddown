"""Prod Down: source-grounded Instagram + YouTube Shorts automation.

Local commands
  python main.py preview --sample                 make the sample AI reel (needs internet for voice/images)
  python main.py preview --sample --format both   ...plus the carousel
  python main.py preview --pillar cve             fetch a real source + write + render, no publishing
  python main.py preview --idea "Why IRCTC crashes at 10 AM" [--links URL]
  python main.py youtube-auth client_secret.json  one-time YouTube login, prints secrets
  python main.py refresh-token                    extend the Instagram token by 60 days

Used by GitHub Actions
  python main.py ci-build                         decide what to make from the event, build it
  python main.py publish <post_dir> --base-url U  post to Instagram / YouTube, record results
  python main.py ci-report <post_dir> --base-url U  reply on the idea issue
"""
import argparse
import datetime as dt
import json
import os
import re
import shutil
import sys
from pathlib import Path

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
load_dotenv(ROOT / ".env")

from src.content import Unusable, generate_post  # noqa: E402
from src.render import render_post  # noqa: E402
from src.sources import bug, cve, india, outage  # noqa: E402
from src.sources.idea import from_idea  # noqa: E402
from src.motion_reel import render as render_reel  # noqa: E402

HISTORY = ROOT / "data" / "history.json"
PILLAR_SOURCES = {"outage": outage, "india": india, "cve": cve, "bug": bug}
FORMAT_SETS = {"reel": ["reel"], "carousel": ["carousel"], "both": ["carousel", "reel"]}


# ── helpers ────────────────────────────────────────────────
def load_cfg() -> dict:
    return yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))


def load_history() -> list[dict]:
    return json.loads(HISTORY.read_text()) if HISTORY.exists() else []


def save_history(h: list[dict]) -> None:
    HISTORY.write_text(json.dumps(h, indent=2, ensure_ascii=False) + "\n")


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:48] or "post"


def full_caption(post: dict) -> str:
    cap = post["caption"].strip()
    if post.get("source_url"):
        cap += f"\n\nSource: {post['source_url']}"
    cap += "\n\n" + " ".join(post["hashtags"])
    return cap[:2200]


def set_output(name: str, value: str) -> None:
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as f:
            f.write(f"{name}={value}\n")


def step_summary(md: str) -> None:
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
            f.write(md + "\n")


# ── making a post ──────────────────────────────────────────
def post_from_pillar(cfg: dict, pillar: str, history: list[dict], max_tries: int = 6) -> dict:
    used = {h.get("source_id") for h in history}
    tries = 0
    for src in PILLAR_SOURCES[pillar].candidates(cfg, used):
        tries += 1
        print(f"→ trying source: {src.title} ({src.url})")
        try:
            return generate_post(cfg, pillar, src)
        except Unusable:
            print("  LLM judged this source not good enough, trying the next one")
        if tries >= max_tries:
            break
    raise RuntimeError(f"No usable source found for pillar '{pillar}' after {tries} tries")


def post_from_idea(cfg: dict, idea: str, links: str = "", pillar: str = "idea") -> dict:
    src = from_idea(idea, links)
    print(f"→ idea source: {src.url or 'none found'} (grounded={src.extra.get('grounded')})")
    return generate_post(cfg, pillar if pillar in cfg["pillars"] else "idea", src)


def build_media(post: dict, cfg: dict, out: Path, formats: list[str], keep_work: bool = False) -> None:
    """Render carousel slides and/or a reel for `post` into `out`."""
    out.mkdir(parents=True, exist_ok=True)
    for old in list(out.glob("*.jpg")) + list(out.glob("*.mp4")):
        old.unlink()
    if "carousel" in formats:
        render_post(post, cfg, out, layout="post")
    if "reel" in formats:
        render_reel(post, cfg, out / "reel.mp4", out / "_work")
        if not keep_work:
            shutil.rmtree(out / "_work", ignore_errors=True)
    post["formats"] = formats
    (out / "post.json").write_text(json.dumps(post, indent=2, ensure_ascii=False))
    (out / "caption.txt").write_text(full_caption(post))
    if "reel" in formats:
        from src.youtube import shorts_metadata
        m = shorts_metadata(post)
        (out / "youtube.txt").write_text(f"TITLE:\n{m['title']}\n\nDESCRIPTION:\n{m['description']}\n\n"
                                         f"TAGS:\n{', '.join(m['tags'])}\n")


def new_post_dir(post: dict) -> tuple[Path, str]:
    folder = f"{dt.date.today().isoformat()}-{post['pillar']}-{slugify(post['topic'])}"
    return ROOT / "posts" / folder, folder


def record(history: list[dict], post: dict, folder: str, issue: str = "") -> None:
    history.append({"date": dt.date.today().isoformat(), "pillar": post["pillar"],
                    "source_id": post.get("source_id"), "topic": post["topic"],
                    "formats": post["formats"], "folder": f"posts/{folder}",
                    "issue": issue, "published": False, "results": {}})


# ── commands ───────────────────────────────────────────────
def cmd_preview(args) -> None:
    cfg = load_cfg()
    if args.sample:
        post = json.loads((ROOT / "examples" / "sample_post.json").read_text())
    elif args.idea:
        post = post_from_idea(cfg, args.idea, args.links or "")
    else:
        post = post_from_pillar(cfg, args.pillar, load_history())
    out = ROOT / "posts" / "_preview"
    shutil.rmtree(out, ignore_errors=True)
    build_media(post, cfg, out, FORMAT_SETS[args.format], keep_work=True)
    print(f"Preview ready in {out}")


def _issue_fields(body: str) -> dict:
    """Parse a GitHub issue-form body ('### Label\\n\\nvalue')."""
    fields = {}
    for block in re.split(r"^###\s+", body or "", flags=re.M)[1:]:
        label, _, value = block.partition("\n")
        value = value.strip()
        fields[label.strip().lower()] = "" if value == "_No response_" else value
    return fields


def cmd_ci_build(args) -> None:
    cfg = load_cfg()
    history = load_history()
    event_name = os.environ.get("GITHUB_EVENT_NAME", "workflow_dispatch")
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text()) \
        if os.environ.get("GITHUB_EVENT_PATH") else {}

    if event_name == "issue_comment":                     # "/publish" on a previewed idea
        num = str(event["issue"]["number"])
        entry = next((h for h in reversed(history) if h.get("issue") == num and not h["published"]), None)
        if not entry:
            raise SystemExit(f"No unpublished post found for issue #{num}")
        out = ROOT / entry["folder"]
        post = json.loads((out / "post.json").read_text())
        build_media(post, cfg, out, post["formats"])       # media isn't stored in git, so re-render
        folder, publish, issue = out.name, True, num

    elif event_name == "issues":                          # a new idea
        issue = str(event["issue"]["number"])
        f = _issue_fields(event["issue"].get("body", ""))
        idea = f.get("idea") or event["issue"]["title"]
        series = (f.get("series") or "auto").split()[0].lower()
        pillar = {"outage": "outage", "how": "india", "cve": "cve", "bugs": "bug"}.get(series, "idea")
        fmt_label = (f.get("format") or "both").lower()
        formats = FORMAT_SETS["reel"] if fmt_label.startswith("reel") else \
            FORMAT_SETS["carousel"] if fmt_label.startswith("carousel") else FORMAT_SETS["both"]
        publish = not (f.get("when") or "").lower().startswith("preview")
        post = post_from_idea(cfg, f"{event['issue']['title']}. {idea}", f.get("source links (optional)", ""), pillar)
        out, folder = new_post_dir(post)
        build_media(post, cfg, out, formats)
        record(history, post, folder, issue)

    else:                                                 # schedule or manual run
        auto = [h for h in history if h["pillar"] != "idea" and not h.get("issue")]
        pillar = os.environ.get("INPUT_PILLAR") or "auto"
        if pillar == "auto":
            pillar = cfg["rotation"][len(auto) % len(cfg["rotation"])]
        fmt = os.environ.get("INPUT_FORMAT") or "auto"
        if fmt == "auto":
            fmt = cfg["formats"][(len(auto) // len(cfg["rotation"])) % len(cfg["formats"])]
        post = post_from_pillar(cfg, pillar, history)
        out, folder = new_post_dir(post)
        build_media(post, cfg, out, FORMAT_SETS[fmt])
        record(history, post, folder)
        publish = event_name == "schedule" or os.environ.get("INPUT_PUBLISH", "true") == "true"
        issue = ""

    save_history(history)
    print(f"Built {folder} (publish={publish})")
    set_output("post_dir", f"posts/{folder}")
    set_output("folder", folder)
    set_output("publish", "true" if publish else "false")
    set_output("issue", issue)


def cmd_publish(args) -> None:
    cfg = load_cfg()
    out = (ROOT / args.post_dir).resolve()
    post = json.loads((out / "post.json").read_text())
    base = args.base_url.rstrip("/")
    caption = full_caption(post)
    ai = cfg.get("mark_as_ai_generated", True)
    results, errors = {}, []

    if cfg["instagram"].get("enabled", True):
        from src.publish import permalink, publish_carousel, publish_reel
        if "carousel" in post["formats"]:
            try:
                imgs = sorted(out.glob("[0-9][0-9].jpg"))
                mid = publish_carousel([f"{base}/{p.name}" for p in imgs], caption, ai)
                results["instagram_carousel"] = permalink(mid) or mid
            except Exception as e:
                errors.append(f"Instagram carousel: {e}")
        if "reel" in post["formats"]:
            try:
                mid = publish_reel(f"{base}/reel.mp4", caption, ai)
                results["instagram_reel"] = permalink(mid) or mid
            except Exception as e:
                errors.append(f"Instagram reel: {e}")

    yt = cfg.get("youtube", {})
    if yt.get("enabled") and "reel" in post["formats"]:
        if yt.get("mode") == "auto":
            try:
                from src.youtube import upload_short
                vid = upload_short(out / "reel.mp4", post, cfg)
                results["youtube"] = f"https://youtube.com/shorts/{vid}"
            except Exception as e:
                errors.append(f"YouTube: {e}")
        else:
            results["youtube"] = "manual"

    history = load_history()
    rel = str(out.relative_to(ROOT))
    for h in history:
        if h["folder"] == rel:
            h["results"] = results
            h["published"] = bool(results) and not errors
            h["errors"] = errors
    save_history(history)
    (out / "result.json").write_text(json.dumps({"results": results, "errors": errors}, indent=2))
    md = report_md(post, results, errors, base, published=True)
    step_summary(md)
    print(md)
    if errors:
        sys.exit(1)


def report_md(post: dict, results: dict, errors: list, base: str, published: bool) -> str:
    label = load_cfg()["pillars"].get(post["pillar"], {}).get("label", post["pillar"])
    lines = [f"## {label}: {post['topic']}", ""]
    if post.get("source_url"):
        lines.append(f"**Source:** {post['source_url']}")
    if post.get("grounded") is False:
        lines.append("⚠️ **No source found.** This was written from general knowledge, so fact-check it.")
    lines.append("")
    if published:
        for k, v in results.items():
            if v != "manual":
                lines.append(f"- ✅ **{k.replace('_', ' ').title()}**: {v}")
        if results.get("youtube") == "manual":
            lines += ["- 📤 **YouTube Short (manual upload)**:",
                      f"  1. Download the video: {base}/reel.mp4 (or from this run's Artifacts)",
                      "  2. Upload it at studio.youtube.com and paste the title and description from `youtube.txt` below"]
        for e in errors:
            lines.append(f"- ❌ {e}")
    else:
        lines.append("**Preview** (the links work until the next run; the run's Artifacts keep a copy):")
        if "carousel" in post["formats"]:
            lines.append(f"- Carousel cover: {base}/01.jpg")
        if "reel" in post["formats"]:
            lines.append(f"- Reel: {base}/reel.mp4")
        lines += ["", "Comment **`/publish`** on this issue to post it."]
    if "reel" in post["formats"]:
        from src.youtube import shorts_metadata
        m = shorts_metadata(post)
        lines += ["", "<details><summary>youtube.txt</summary>", "", "```",
                  f"{m['title']}\n\n{m['description']}", "```", "</details>"]
    return "\n".join(lines)


def cmd_ci_report(args) -> None:
    """Comment on the idea issue with the result (or the preview) and close it when published."""
    import requests

    issue = args.issue
    if not issue:
        return
    out = (ROOT / args.post_dir).resolve()
    post = json.loads((out / "post.json").read_text())
    res_file = out / "result.json"
    published = res_file.exists()
    res = json.loads(res_file.read_text()) if published else {"results": {}, "errors": []}
    if args.failed and not published:
        body = "❌ The build failed before publishing. Open the Actions run log to see why."
    else:
        body = report_md(post, res["results"], res["errors"], args.base_url.rstrip("/"), published)
    api = f"https://api.github.com/repos/{os.environ['GITHUB_REPOSITORY']}/issues/{issue}"
    hdr = {"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}", "Accept": "application/vnd.github+json"}
    requests.post(f"{api}/comments", headers=hdr, json={"body": body}, timeout=30).raise_for_status()
    if published and not res["errors"]:
        requests.patch(api, headers=hdr, json={"state": "closed", "state_reason": "completed"}, timeout=30)


def cmd_youtube_auth(args) -> None:
    from src.youtube import auth_flow
    auth_flow(args.client_secret)


def cmd_refresh(args) -> None:
    from src.publish import refresh_token
    res = refresh_token()
    if "access_token" in res:
        print(f"New token valid for ~{res.get('expires_in', 0) // 86400} days. Update IG_ACCESS_TOKEN:")
        print(res["access_token"])
    else:
        print(f"Refresh failed: {res}")
        sys.exit(1)


def main() -> None:
    ap = argparse.ArgumentParser(description="Prod Down automation")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("preview")
    p.add_argument("--sample", action="store_true")
    p.add_argument("--pillar", choices=list(PILLAR_SOURCES), default="outage")
    p.add_argument("--idea")
    p.add_argument("--links")
    p.add_argument("--format", choices=list(FORMAT_SETS), default="reel")
    p.set_defaults(fn=cmd_preview)

    sub.add_parser("ci-build").set_defaults(fn=cmd_ci_build)

    p = sub.add_parser("publish")
    p.add_argument("post_dir")
    p.add_argument("--base-url", required=True)
    p.set_defaults(fn=cmd_publish)

    p = sub.add_parser("ci-report")
    p.add_argument("post_dir")
    p.add_argument("--base-url", required=True)
    p.add_argument("--issue", default="")
    p.add_argument("--failed", action="store_true")
    p.set_defaults(fn=cmd_ci_report)

    p = sub.add_parser("youtube-auth")
    p.add_argument("client_secret")
    p.set_defaults(fn=cmd_youtube_auth)

    sub.add_parser("refresh-token").set_defaults(fn=cmd_refresh)
    args = ap.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
