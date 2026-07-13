"""Adjudicate review-queue position puzzles with a cheap LLM + full context.

Each dropped keyframe (data/facts/review_queue.jsonl) is presented with the
unit's surrounding accepted track, the claim text, geocode candidates and the
home anchor. The model may pick a candidate, supply a known-correct position
(e.g. 马牧集 is a Longhai-line station near Shangqiu), or answer unknown.
Confident verdicts land in data/facts/position_overrides.jsonl, which the
scenario generator consults before the gazetteer. Unknowns go to the user
checklist (review_digest.md).
"""

import asyncio
import json
from pathlib import Path

import httpx

REPO = Path(__file__).resolve().parent.parent.parent
KEY = [l.split("=", 1)[1].strip() for l in Path("~/.warplay-llm.env").expanduser().read_text().splitlines()
       if l.startswith("DEEPSEEK_API_KEY=")][0]
API = "https://api.deepseek.com/chat/completions"


def load_context():
    scenarios = {}
    for sf in (REPO / "data" / "scenarios").glob("*.json"):
        s = json.loads(sf.read_text(encoding="utf-8"))
        for u in s["units"]:
            scenarios[(s["id"], u["name"])] = u["track"]
    return scenarios


def neighbors(track, date):
    prev = next_ = None
    for k in track:
        d = k["date"] if isinstance(k["date"], str) else k["date"]["earliest"]
        if d <= date:
            prev = (d, k["pos"])
        elif next_ is None:
            next_ = (d, k["pos"])
    return prev, next_


async def adjudicate(client, batch):
    lines = []
    for i, item in enumerate(batch):
        lines.append(json.dumps({
            "n": i, "unit": item["unit"], "date": item["date"],
            "place": item.get("place"), "claim": item.get("claim"),
            "candidates": item.get("cands"), "prev_keyframe": item.get("_prev"),
            "next_keyframe": item.get("_next"), "home_anchor": item.get("anchor"),
        }, ensure_ascii=False))
    prompt = f"""你是军事史地理裁决员。下面每行是一个"部队某日位置存疑"案件：该位置因违反行军物理（>120km/日）被丢弃。
结合部队前后已知位置(prev/next_keyframe)、驻地锚点、你对中国历史地名的知识，裁决每个案件的正确坐标。

规则：
- 若某候选(candidates)与上下文相容，选它
- 若你确知该地名的正确位置（如"马牧集"是陇海路商丘虞城附近车站，约[34.40,115.84]），直接给坐标——这是最有价值的裁决
- 地名指代不明/无法判断时 verdict=unknown，禁止猜测
- pos 必须与 prev/next 位置在时间间隔内物理可达

只输出 JSON：{{"verdicts": [{{"n": 0, "verdict": "pos"|"unknown", "pos": [34.40, 115.84], "confidence": "high"|"medium", "reason": "≤20字"}}]}}

案件：
{chr(10).join(lines)}"""
    for mt in (8000, 16000):
        try:
            r = await client.post(API, json={
            "model": "deepseek-v4-flash",
            "messages": [{"role": "user", "content": prompt}],
                "response_format": {"type": "json_object"}, "max_tokens": mt, "temperature": 0.1}, timeout=900)
        except httpx.HTTPError:
            await asyncio.sleep(8)
            continue
        if r.status_code == 429:
            await asyncio.sleep(15)
            continue
        r.raise_for_status()
        content = r.json()["choices"][0]["message"].get("content") or ""
        if content.strip():
            try:
                return json.loads(content).get("verdicts", [])
            except json.JSONDecodeError:
                continue
    return []


async def main():
    items = [json.loads(l) for l in (REPO / "data" / "facts" / "review_queue.jsonl")
             .read_text(encoding="utf-8").splitlines() if l.strip()]
    # dedupe by factRef (same fact may drop in several scenarios)
    seen, uniq = set(), []
    for it in items:
        fid = (it.get("factRefs") or [None])[0]
        if fid and fid not in seen:
            seen.add(fid)
            uniq.append(it)
    tracks = load_context()
    for it in uniq:
        tr = tracks.get((it["scenario"], it["unit"])) or []
        it["_prev"], it["_next"] = neighbors(tr, it["date"])
    print(f"{len(uniq)} unique cases")

    overrides, unknowns = [], []
    sem = asyncio.Semaphore(6)

    async def run_batch(batch):
        async with sem:
            for attempt in range(3):
                try:
                    return batch, await adjudicate(client, batch)
                except Exception:
                    await asyncio.sleep(10)
            return batch, []

    async with httpx.AsyncClient(headers={"Authorization": f"Bearer {KEY}"}) as client:
        batches = [uniq[i:i + 15] for i in range(0, len(uniq), 15)]
        for batch, verdicts in await asyncio.gather(*(run_batch(b) for b in batches)):
            vmap = {v["n"]: v for v in verdicts if isinstance(v.get("n"), int)}
            for i, item in enumerate(batch):
                v = vmap.get(i)
                fid = (item.get("factRefs") or [None])[0]
                if v and v.get("verdict") == "pos" and v.get("pos") and v.get("confidence") == "high":
                    overrides.append({"fid": fid, "pos": v["pos"], "by": "deepseek-adjudication",
                                      "reason": v.get("reason", ""), "place": item.get("place"),
                                      "unit": item["unit"], "date": item["date"]})
                else:
                    unknowns.append({**item, "llm": v})

    with open(REPO / "data" / "facts" / "position_overrides.jsonl", "w", encoding="utf-8") as f:
        for o in overrides:
            f.write(json.dumps(o, ensure_ascii=False) + "\n")
    with open(REPO / "data" / "facts" / "review_unknowns.jsonl", "w", encoding="utf-8") as f:
        for u in unknowns:
            u.pop("_prev", None), u.pop("_next", None)
            f.write(json.dumps(u, ensure_ascii=False) + "\n")
    print(f"overrides: {len(overrides)}, unknowns for user: {len(unknowns)}")


if __name__ == "__main__":
    asyncio.run(main())
