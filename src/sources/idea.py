"""Your own ideas. Grounded in the links you give, else the best-matching Wikipedia article."""
import hashlib
import re

from . import Source, page_text, wikipedia_extract, wikipedia_search

URL = re.compile(r"https?://\S+")


def from_idea(idea: str, links: str = "") -> Source:
    urls = URL.findall(links or "") + URL.findall(idea)
    idea_clean = URL.sub("", idea).strip()
    sid = "idea:" + hashlib.sha1(idea_clean.lower().encode()).hexdigest()[:12]

    parts, used_urls = [], []
    for u in dict.fromkeys(urls):           # keep order, drop duplicates
        try:
            parts.append(f"SOURCE ({u}):\n{page_text(u)}")
            used_urls.append(u)
        except Exception as e:
            print(f"  could not read {u}: {e}")

    if not parts:
        try:
            hit = wikipedia_search(idea_clean)
            if hit:
                title, url, text = wikipedia_extract(hit)
                parts.append(f"SOURCE (Wikipedia: {title}):\n{text}")
                used_urls.append(url)
        except Exception as e:
            print(f"  Wikipedia lookup failed: {e}")

    grounded = bool(parts)
    text = f"CREATOR'S IDEA / ANGLE: {idea_clean}\n\n" + ("\n\n".join(parts) if parts else
           "NO SOURCE FOUND. Use only widely established, verifiable facts. Avoid specific numbers "
           "unless you are certain.")
    return Source(id=sid, title=idea_clean[:80], url=used_urls[0] if used_urls else "",
                  text=text, extra={"grounded": grounded, "all_urls": used_urls})
