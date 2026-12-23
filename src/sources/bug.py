"""Pillar 4 — Bugs That Cost Crores. Famous software failures, sourced from Wikipedia."""
import random
from collections.abc import Iterator

from . import Source, wikipedia_extract


def candidates(cfg: dict, used: set[str]) -> Iterator[Source]:
    topics = [t for t in cfg["sources"]["bug_topics"] if f"bug:{t['wiki']}" not in used]
    random.shuffle(topics)
    for t in topics:
        try:
            title, url, text = wikipedia_extract(t["wiki"])
        except Exception as e:
            print(f"  skip {t['wiki']}: {e}")
            continue
        focus = f"FOCUS ON: {t['focus']}\n\n" if t.get("focus") else ""
        yield Source(id=f"bug:{t['wiki']}", title=title, url=url, text=focus + text)
