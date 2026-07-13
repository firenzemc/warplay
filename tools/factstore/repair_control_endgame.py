"""Repair inverted / tail-missing control chains (蓝点终局修复).

Two systematic defects in control_timelines.jsonl:
  1. batchB chains encoded loss events with the LOSER's side ("1948-10-15→roc"
     on 锦州's liberation day) — same-date opposite pairs and final flips
     inverted at known liberation dates.
  2. Towns whose liberation simply was never recorded stay roc forever.

Repairs, evidence-first (宁缺勿错):
  - drop no-op flips (same side as the previous state);
  - a final roc flip backed by a pla capture fact for the SAME town within
    ±45d is the inverted record of that liberation -> flip it to pla;
  - a final roc state with a LATER pla capture fact -> append the pla flip;
  - anything else is printed for manual review, untouched.

Capture evidence = fact claim matching 解放/攻克/收复<town> (pla side) with
place or claim naming the town.
"""
import json
import re
import sys
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
FACTS = REPO / "data" / "facts"


def days(a, b):
    return abs((date.fromisoformat(a) - date.fromisoformat(b)).days)


def main():
    apply = "--fix" in sys.argv

    # town -> [(day, claim)] pla capture evidence from the fact table
    capture = {}
    pat_cache = {}
    towns = set()
    for line in (FACTS / "control_timelines.jsonl").read_text(encoding="utf-8").splitlines():
        towns.add(json.loads(line)["name"])
    for t in towns:
        pat_cache[t] = re.compile(rf"(解放|攻克|收复|和平解放|进占|占领)[^，。]{{0,4}}{re.escape(t)}|{re.escape(t)}[^，。]{{0,4}}(解放|和平解放|起义)")
    for line in (FACTS / "facts.jsonl").read_text(encoding="utf-8").splitlines():
        f = json.loads(line)
        if f.get("side") != "pla":
            continue
        claim = f.get("claim") or ""
        pl = (f.get("place") or {}).get("name") or ""
        for t in towns:
            if t in pl or t in claim:
                if pat_cache[t].search(claim):
                    capture.setdefault(t, []).append((f["date"]["earliest"], claim[:70]))

    out, n_noop, n_invert, n_append, review = [], 0, 0, 0, []
    for line in (FACTS / "control_timelines.jsonl").read_text(encoding="utf-8").splitlines():
        rec = json.loads(line)
        chain = sorted(rec["control"], key=lambda c: c["date"])
        cleaned, prev = [], None
        for c in chain:
            if prev is not None and c["side"] == prev:
                n_noop += 1  # same-date inverted twins land here after sorting
                continue
            cleaned.append(c)
            prev = c["side"]
        # same-date opposite pair: sort put pla first, roc "flip" was the no-op
        # relative to prior roc state — handled above only when prev matches;
        # the remaining case is pla,roc at one date with prior pla: drop both? no
        # (never observed; leave to review below)
        if cleaned and cleaned[-1]["side"] == "roc":
            last = cleaned[-1]
            ev = capture.get(rec["name"], [])
            near = [e for e in ev if days(e[0], last["date"]) <= 45]
            later = sorted(e for e in ev if e[0] > last["date"])
            if near:
                cleaned[-1] = {"date": last["date"], "side": "pla"}
                n_invert += 1
                print(f"  [invert] {rec['name']} {last['date']}: roc→pla — {near[0][1][:50]}")
            elif later:
                cleaned.append({"date": later[0][0], "side": "pla"})
                n_append += 1
                print(f"  [append] {rec['name']}: +{later[0][0]} pla — {later[0][1][:50]}")
            else:
                review.append((rec["name"], last["date"]))
        rec["control"] = cleaned
        out.append(rec)

    print(f"\nno-op flips dropped: {n_noop}, inverted finals fixed: {n_invert}, "
          f"liberation tails appended: {n_append}")
    if review:
        print(f"still ending roc, no evidence found ({len(review)}):")
        for name, d in sorted(review, key=lambda x: x[1]):
            print(f"  {name}  last flip {d}")
    if apply:
        with open(FACTS / "control_timelines.jsonl", "w", encoding="utf-8") as fh:
            for rec in out:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        print("written.")
    else:
        print("(dry run — pass --fix to write)")


if __name__ == "__main__":
    main()
