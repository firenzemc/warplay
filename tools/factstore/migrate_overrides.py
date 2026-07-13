"""One-time migration: re-key position_overrides.jsonl to content-addressed fids.

Sequential fids drifted on every re-merge; most override entries no longer
pointed at the fact they were written for. Re-match each entry to the new
fact table by its own metadata; entries that cannot be re-matched confidently
go to position_overrides_quarantine.jsonl (absent beats wrong).

Usage: python migrate_overrides.py <old_facts.jsonl>
  old_facts = the fact table the CURRENT override fids were written against.
"""
import json
import sys
from collections import defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
FACTS = REPO / "data" / "facts"


def norm_place(s):
    return (s or "").strip().rstrip("县市镇圩村庄")


def main():
    old_facts = {}
    for line in Path(sys.argv[1]).read_text(encoding="utf-8").splitlines():
        f = json.loads(line)
        old_facts[f["fid"]] = f

    new_facts = []
    for line in (FACTS / "facts.jsonl").read_text(encoding="utf-8").splitlines():
        new_facts.append(json.loads(line))
    by_udp = defaultdict(list)   # unit+place keyed; date matched with tolerance
    by_up = defaultdict(list)
    by_claim = defaultdict(list)  # claim fingerprint: survives cluster reshuffles
    for f in new_facts:
        pl = norm_place((f.get("place") or {}).get("name"))
        by_udp[(f.get("unitRaw") or "", pl)].append(f)
        by_up[(f.get("unitId") or "", pl)].append(f)
        if f.get("claim"):
            by_claim[(f.get("unitId") or "", f["claim"][:30])].append(f)

    def nearest(hits, day, tol=15):
        from datetime import date
        try:
            d0 = date.fromisoformat(day).toordinal()
        except ValueError:
            return None
        scored = sorted((abs(date.fromisoformat(h["date"]["earliest"]).toordinal() - d0), i, h)
                        for i, h in enumerate(hits))
        if scored and scored[0][0] <= tol and (len(scored) == 1 or scored[1][0] > scored[0][0]):
            return scored[0][2]
        return None

    quarantined, merged = [], {}
    for line in (FACTS / "position_overrides.jsonl").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        o = json.loads(line)
        old = old_facts.get(o["fid"])
        cand = None
        # trust chain: the entry's own metadata must agree with the fact it
        # gets attached to — place first, unit+date when available
        # 1. an entry that states its own unit+date+place re-matches on its
        #    own words — no fid archaeology needed
        if o.get("unit") and o.get("date"):
            hits = by_udp.get((o["unit"], norm_place(o.get("place"))), [])
            cand = nearest(hits, o["date"])
        # 2. claim fingerprint via the snapshot — ONLY for rounds whose fids
        #    were written against that snapshot; older fids point at unrelated
        #    facts and would map confidently wrong
        if cand is None and o.get("by") == "kimi-v4" and old and old.get("claim"):
            hits = by_claim.get((old.get("unitId") or "", old["claim"][:30]), [])
            if len(hits) == 1:
                cand = hits[0]
            else:
                cand = nearest(hits, old["date"]["earliest"])
        if cand is None:
            quarantined.append(o)
            continue
        o["fid"] = cand["fid"]
        merged[cand["fid"]] = o  # file order = round order; later rulings win

    with open(FACTS / "position_overrides.jsonl", "w", encoding="utf-8") as fh:
        for o in merged.values():
            fh.write(json.dumps(o, ensure_ascii=False) + "\n")
    with open(FACTS / "position_overrides_quarantine.jsonl", "w", encoding="utf-8") as fh:
        for o in quarantined:
            fh.write(json.dumps(o, ensure_ascii=False) + "\n")
    print(f"overrides: {len(merged)} re-keyed, {len(quarantined)} quarantined "
          f"-> position_overrides_quarantine.jsonl")


if __name__ == "__main__":
    main()
