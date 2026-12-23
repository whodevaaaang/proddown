"""Source fetchers. Every post starts from a real document, never from the LLM's memory.

Each pillar module exposes `candidates(cfg, used_ids)`, a generator of Source objects,
newest/best first, skipping anything already posted.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import requests

UA = "ProdDownBot/1.0 (educational Instagram/YouTube page; contact via GitHub)"
MAX_CHARS = 15000


@dataclass
class Source:
    id: str                 # stable id used to avoid repeats, e.g. "cve:CVE-2024-3400"
    title: str
    url: str
    text: str               # the material the LLM must write from
    extra: dict = field(default_factory=dict)


def http_get(url: str, **kw) -> requests.Response:
    headers = {"User-Agent": UA, **kw.pop("headers", {})}
    r = requests.get(url, headers=headers, timeout=kw.pop("timeout", 30), **kw)
    r.raise_for_status()
    return r


def page_text(url: str) -> str:
    """Download a web page and keep only the main article text."""
    import trafilatura

    html = http_get(url).text
    text = trafilatura.extract(html, include_comments=False, include_tables=True) or ""
    return text[:MAX_CHARS]


def wikipedia_extract(title: str) -> tuple[str, str, str]:
    """Return (resolved_title, url, plain_text) for a Wikipedia article."""
    r = http_get("https://en.wikipedia.org/w/api.php", params={
        "action": "query", "prop": "extracts", "explaintext": 1, "redirects": 1,
        "format": "json", "titles": title})
    pages = r.json()["query"]["pages"]
    page = next(iter(pages.values()))
    if "missing" in page or not page.get("extract"):
        raise LookupError(f"No Wikipedia article for {title!r}")
    t = page["title"]
    return t, f"https://en.wikipedia.org/wiki/{t.replace(' ', '_')}", page["extract"][:MAX_CHARS]


def wikipedia_search(query: str) -> str | None:
    r = http_get("https://en.wikipedia.org/w/api.php", params={
        "action": "query", "list": "search", "srsearch": query, "srlimit": 1, "format": "json"})
    hits = r.json()["query"]["search"]
    return hits[0]["title"] if hits else None
