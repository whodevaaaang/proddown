"""Pillar 3 — CVE in 60 Seconds. CISA's Known Exploited Vulnerabilities feed + NVD details."""
from collections.abc import Iterator

from . import Source, http_get


def _nvd(cve_id: str) -> dict:
    try:
        r = http_get("https://services.nvd.nist.gov/rest/json/cves/2.0",
                     params={"cveId": cve_id}, timeout=30).json()
        cve = r["vulnerabilities"][0]["cve"]
        desc = next((d["value"] for d in cve.get("descriptions", []) if d["lang"] == "en"), "")
        metrics = cve.get("metrics", {})
        cvss = None
        for key in ("cvssMetricV40", "cvssMetricV31", "cvssMetricV30"):
            if metrics.get(key):
                d = metrics[key][0]["cvssData"]
                cvss = f"{d.get('baseScore')} ({d.get('baseSeverity')}, {key[10:]})"
                break
        weaknesses = [w["description"][0]["value"] for w in cve.get("weaknesses", []) if w.get("description")]
        return {"description": desc, "cvss": cvss, "cwe": ", ".join(weaknesses)}
    except Exception as e:
        print(f"  NVD lookup failed for {cve_id}: {e}")
        return {}


def candidates(cfg: dict, used: set[str]) -> Iterator[Source]:
    data = http_get(cfg["sources"]["cve_feed"]).json()
    vulns = sorted(data["vulnerabilities"], key=lambda v: v.get("dateAdded", ""), reverse=True)
    for v in vulns[:40]:
        cid = v["cveID"]
        if f"cve:{cid}" in used:
            continue
        nvd = _nvd(cid)
        text = "\n".join([
            f"CVE ID: {cid}",
            f"Vendor / product: {v.get('vendorProject')} {v.get('product')}",
            f"Name: {v.get('vulnerabilityName')}",
            f"Added to CISA Known Exploited Vulnerabilities on: {v.get('dateAdded')}",
            "Status: CONFIRMED EXPLOITED IN THE WILD (that's why it is on this list)",
            f"Used in ransomware campaigns: {v.get('knownRansomwareCampaignUse')}",
            f"CISA summary: {v.get('shortDescription')}",
            f"Required action (CISA): {v.get('requiredAction')}",
            f"Federal patch deadline: {v.get('dueDate')}",
            f"NVD description: {nvd.get('description', 'n/a')}",
            f"CVSS: {nvd.get('cvss') or 'not yet scored'}",
            f"Weakness type (CWE): {nvd.get('cwe') or v.get('cwes') or 'n/a'}",
            f"Notes / vendor links: {v.get('notes', '')}",
        ])
        yield Source(id=f"cve:{cid}", title=f"{cid} — {v.get('vulnerabilityName')}",
                     url=f"https://nvd.nist.gov/vuln/detail/{cid}", text=text,
                     extra={"cve": cid, "product": f"{v.get('vendorProject')} {v.get('product')}"})
