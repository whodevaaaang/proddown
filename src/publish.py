"""Publish a carousel through the official Instagram API (Instagram Login, graph.instagram.com).

Images must be reachable at public HTTPS URLs and must be JPEG.
"""
import os
import time

import requests


class IGError(RuntimeError):
    pass


def _base() -> str:
    return f"https://graph.instagram.com/{os.environ.get('GRAPH_API_VERSION', 'v25.0')}"


def _post(path: str, data: dict) -> dict:
    data = {**data, "access_token": os.environ["IG_ACCESS_TOKEN"]}
    r = requests.post(f"{_base()}/{path}", data=data, timeout=60)
    body = r.json() if r.content else {}
    if r.status_code >= 400 or "error" in body:
        raise IGError(f"POST {path} failed ({r.status_code}): {body}")
    return body


def _wait_until_ready(container_id: str, timeout_s: int = 180) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        r = requests.get(f"{_base()}/{container_id}",
                         params={"fields": "status_code",
                                 "access_token": os.environ["IG_ACCESS_TOKEN"]},
                         timeout=30).json()
        status = r.get("status_code")
        if status == "FINISHED":
            return
        if status in ("ERROR", "EXPIRED"):
            raise IGError(f"Container {container_id} failed: {r}")
        time.sleep(5)
    raise IGError(f"Container {container_id} not ready after {timeout_s}s")


def publish_carousel(image_urls: list[str], caption: str, ai_label: bool = True) -> str:
    if not 2 <= len(image_urls) <= 10:
        raise IGError("A carousel needs 2-10 images")
    ig_id = os.environ["IG_USER_ID"]

    children = []
    for url in image_urls:
        c = _post(f"{ig_id}/media", {"image_url": url, "is_carousel_item": "true"})
        children.append(c["id"])
    for cid in children:
        _wait_until_ready(cid)

    carousel = _create_with_ai_label(
        ig_id, {"media_type": "CAROUSEL", "children": ",".join(children), "caption": caption},
        ai_label)
    _wait_until_ready(carousel["id"])

    result = _post(f"{ig_id}/media_publish", {"creation_id": carousel["id"]})
    return result["id"]


def _create_with_ai_label(ig_id: str, data: dict, ai_label: bool) -> dict:
    if ai_label:
        data = {**data, "is_ai_generated": "true"}
    try:
        return _post(f"{ig_id}/media", data)
    except IGError as e:
        if ai_label and "is_ai_generated" in str(e):
            print("Note: API rejected is_ai_generated; publishing without the label.")
            data.pop("is_ai_generated")
            return _post(f"{ig_id}/media", data)
        raise


def publish_reel(video_url: str, caption: str, ai_label: bool = True) -> str:
    ig_id = os.environ["IG_USER_ID"]
    container = _create_with_ai_label(
        ig_id, {"media_type": "REELS", "video_url": video_url, "caption": caption}, ai_label)
    _wait_until_ready(container["id"], timeout_s=900)   # video processing takes a while
    result = _post(f"{ig_id}/media_publish", {"creation_id": container["id"]})
    return result["id"]


def refresh_token() -> dict:
    """Extend a long-lived Instagram token by another 60 days (token must be >24h old)."""
    r = requests.get("https://graph.instagram.com/refresh_access_token",
                     params={"grant_type": "ig_refresh_token",
                             "access_token": os.environ["IG_ACCESS_TOKEN"]},
                     timeout=30)
    return r.json()


def permalink(media_id: str) -> str:
    try:
        r = requests.get(f"{_base()}/{media_id}",
                         params={"fields": "permalink", "access_token": os.environ["IG_ACCESS_TOKEN"]},
                         timeout=30).json()
        return r.get("permalink", "")
    except Exception:
        return ""
