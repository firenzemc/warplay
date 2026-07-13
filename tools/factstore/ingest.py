"""Ingest one book's extraction output into data/facts/<doc>/records.jsonl.

Extraction agents emit JSON files with {"records": [...]} where each record
follows docs/DATA_ARCHITECTURE.md (page-level provenance, date windows).
Legacy v1 extracts (dashiji, exact-date `d` field, chunk-level pages) are
upgraded on the fly: d -> {earliest, latest}, pageRange -> page=null.

Usage: python3 ingest.py <doc-slug> <extract.json ...>
"""

import calendar
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
LEGACY_ACTION_TYPE = {
    "组建": "formation", "改称": "formation", "起义": "dissolution",
    "被歼": "dissolution", "撤退": "movement", "进至": "movement",
    "渡海": "movement", "攻占": "battle", "作战": "battle",
    "防御": "movement", "整训": "movement",
}


def widen_legacy_date(d: str) -> dict:
    """v1 extracts snapped 上旬/中旬/下旬 to 05/15/25 — widen back honestly."""
    y, m, day = d[:4], d[5:7], d[8:10]
    last = calendar.monthrange(int(y), int(m))[1]
    if day == "05":
        return {"earliest": f"{y}-{m}-01", "latest": f"{y}-{m}-10"}
    if day == "15":
        return {"earliest": f"{y}-{m}-10", "latest": f"{y}-{m}-20"}
    if day == "25":
        return {"earliest": f"{y}-{m}-21", "latest": f"{y}-{m}-{last:02d}"}
    return {"earliest": d, "latest": d}


def normalize(rec: dict, doc: str) -> dict:
    if "d" in rec:  # legacy v1 shape
        return {
            "type": LEGACY_ACTION_TYPE.get(rec.get("action", ""), "movement"),
            "date": widen_legacy_date(rec["d"]),
            "unit": rec.get("unit", ""),
            "side": rec.get("side"),
            "action": rec.get("action", ""),
            "place": rec.get("place", ""),
            "claim": rec.get("note", ""),
            "source": {"doc": doc, "page": rec.get("page"),
                       "pageRange": rec.get("pageRange")},
            "confidence": rec.get("confidence", "medium"),
        }
    rec.setdefault("source", {})
    rec["source"]["doc"] = doc
    rec.setdefault("confidence", "high")
    if isinstance(rec.get("date"), str):
        rec["date"] = widen_legacy_date(rec["date"])
    return rec


def main():
    doc, files = sys.argv[1], sys.argv[2:]
    outdir = REPO / "data" / "facts" / doc
    outdir.mkdir(parents=True, exist_ok=True)
    out = outdir / "records.jsonl"
    n = 0
    with open(out, "w", encoding="utf-8") as f:
        for path in files:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            recs = data["records"] if isinstance(data, dict) else data
            for rec in recs:
                f.write(json.dumps(normalize(rec, doc), ensure_ascii=False) + "\n")
                n += 1
    print(f"{out}: {n} records")


if __name__ == "__main__":
    main()
