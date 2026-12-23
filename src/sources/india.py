"""Pillar 2 — How India Runs. Engineering blogs of Indian tech companies (RSS)."""
import html
import re
from collections.abc import Iterator

from . import MAX_CHARS, Source, page_text


def _strip_html(s: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", " ", s or "")).strip()


def candidates(cfg: dict, used: set[str]) -> Iterator[Source]:
    import feedparser

    entries = []
    for feed in cfg["sources"]["india_feeds"]:
        try:
            parsed = feedparser.parse(feed["url"], agent="ProdDownBot/1.0")
            if not parsed.entries:
                print(f"  feed empty/unreachable: {feed['url']}")
            for e in parsed.entries[:15]:
                entries.append((feed["company"], e))
        except Exception as ex:
            print(f"  feed failed {feed['url']}: {ex}")

    # newest first
    entries.sort(key=lambda ce: tuple(ce[1].get("published_parsed") or ()), reverse=True)
    for company, e in entries:
        link = e.get("link", "")
        if not link or f"india:{link}" in used:
            continue
        body = ""
        if e.get("content"):
            body = _strip_html(e["content"][0].get("value", ""))
        if len(body) < 2000:
            try:
                body = page_text(link)
            except Exception as ex:
                print(f"  skip {link}: {ex}")
                continue
        if len(body) < 1500:
            continue
        yield Source(
            id=f"india:{link}",
            title=e.get("title", f"{company} engineering"),
            url=link,
            text=f"COMPANY: {company}\nARTICLE TITLE: {e.get('title', '')}\n\n{body[:MAX_CHARS]}",
            extra={"company": company},
        )
