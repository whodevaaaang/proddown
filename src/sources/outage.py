"""Pillar 1 — Outage Autopsies. Real public postmortems from Dan Luu's curated list."""
import random
import re
from collections.abc import Iterator

from . import Source, http_get, page_text

LINE = re.compile(r"^\[([^\]]+)\]\((https?://[^)\s]+)\)\.?\s*(.+)$")


def parse_list(markdown: str) -> list[dict]:
    items, section = [], ""
    for line in markdown.splitlines():
        line = line.strip()
        if line.startswith("## "):
            section = line[3:].strip()
            continue
        if section.lower().startswith(("other lists", "analysis", "contributors", "table of")):
            continue
        m = LINE.match(line)
        if m:
            company, url, summary = m.groups()
            items.append({"company": company, "url": url, "summary": summary, "category": section})
    return items


def candidates(cfg: dict, used: set[str]) -> Iterator[Source]:
    md = http_get(cfg["sources"]["outage_list_url"]).text
    items = [i for i in parse_list(md) if f"outage:{i['url']}" not in used]
    # newer, longer write-ups tend to make better stories; shuffle within that bias
    random.shuffle(items)
    items.sort(key=lambda i: len(i["summary"]), reverse=True)
    for it in items[:25]:
        try:
            body = page_text(it["url"])
        except Exception as e:  # dead links are common in old postmortems
            print(f"  skip {it['url']}: {e}")
            continue
        if len(body) < 1500:
            continue
        yield Source(
            id=f"outage:{it['url']}",
            title=f"{it['company']} outage",
            url=it["url"],
            text=f"LIST SUMMARY: {it['summary']}\n\nFULL POSTMORTEM:\n{body}",
            extra={"company": it["company"], "category": it["category"]},
        )
