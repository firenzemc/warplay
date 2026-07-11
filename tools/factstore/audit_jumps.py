"""Large-displacement audit: consecutive keyframes > JUMP_KM apart are
verification priorities regardless of elapsed time — PLA-era formations did
not casually displace hundreds of km between two mentions.
Exports prioritized cases (sorted by distance) for the research swarm.
"""
import json, math
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
JUMP_KM = 200

def geo_km(a, b):
    dlat = (a[0]-b[0])*111
    dlng = (a[1]-b[1])*111*math.cos(math.radians((a[0]+b[0])/2))
    return math.hypot(dlat, dlng)

def kday(k):
    d = k["date"]
    return d if isinstance(d, str) else d["earliest"]

facts = {json.loads(l)['fid']: json.loads(l) for l in open(REPO/'data/facts/facts.jsonl')}
DOCNAMES = {"jfzs1":"全国解放战争史·卷1","jfzs2":"全国解放战争史·卷2","jfzs3":"全国解放战争史·卷3",
  "jfzs4":"全国解放战争史·卷4","jfzs5":"全国解放战争史·卷5","dashiji":"东北解放战争大事记",
  "juezhan-huadong":"刘统《决战：华东解放战争》","erye-zhanshi-1":"二野战史(一)","erye-zhanshi-2":"二野战史(二)","junshi-4":"解放军军史·卷4"}
cases, seen = [], set()
for sf in (REPO/'data/scenarios').glob('*.json'):
    s = json.loads(sf.read_text())
    if s['id'].startswith('midway'): continue
    for u in s['units']:
        if u.get('kind') == 'hq' or u.get('echelon') == 'front': continue
        tr = u['track']
        for i in range(1, len(tr)):
            dist = geo_km(tr[i-1]['pos'], tr[i]['pos'])
            if dist < JUMP_KM: continue
            fid = (tr[i].get('factRefs') or [None])[0]
            if not fid or fid in seen: continue
            seen.add(fid)
            f0 = facts.get((tr[i-1].get('factRefs') or [None])[0], {})
            f1 = facts.get(fid, {})
            days = max(1, date.fromisoformat(kday(tr[i])).toordinal() - date.fromisoformat(kday(tr[i-1])).toordinal())
            cases.append({
                "case_id": fid, "priority": round(dist),
                "研究问题": f"{u['name']} 从 {kday(tr[i-1])} 至 {kday(tr[i])} 间是否真实移动了约{dist:.0f}公里？两条记录的地点是否有误？",
                "前一记录": {"日期": kday(tr[i-1]), "地点坐标": tr[i-1]['pos'], "陈述": f0.get('claim'),
                             "出处": [f"{DOCNAMES.get(x['doc'],x['doc'])} 第{x.get('page','?')}页" for x in (f0.get('sources') or [])]},
                "后一记录": {"日期": kday(tr[i]), "地点原文": f1.get('place',{}).get('name'), "地点坐标": tr[i]['pos'], "陈述": f1.get('claim'),
                             "出处": [f"{DOCNAMES.get(x['doc'],x['doc'])} 第{x.get('page','?')}页" for x in (f1.get('sources') or [])]},
                "间隔天数": days, "位移公里": round(dist),
                "期望输出": "两条记录各自的正确今属行政区划+经纬度；若确系战略机动请注明",
            })
cases.sort(key=lambda c: -c['priority'])
with open(REPO/'data/facts/review_jumps.jsonl', 'w') as f:
    for c in cases: f.write(json.dumps(c, ensure_ascii=False)+'\n')
print(f"large-jump audit: {len(cases)} cases (>{JUMP_KM}km) -> data/facts/review_jumps.jsonl")
print("top:", [(c['位移公里'], c['研究问题'][:28]) for c in cases[:5]])
