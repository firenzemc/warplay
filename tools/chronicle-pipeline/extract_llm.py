"""Extraction driver for cheap OpenAI-compatible models (DeepSeek etc.).

Same record schema as the Claude workflow prompts; quality is backstopped by
a separate 10% Claude audit. Resumable: existing valid outputs are skipped.

Usage:
  python3 extract_llm.py --kind zh --desc "书名（说明）" --outdir <dir> <chunk.txt ...>
Env: DEEPSEEK_API_KEY (or --env-file with KEY=VALUE), --model deepseek-v4-flash
"""

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

import httpx

API = "https://api.deepseek.com/chat/completions"

ZH_PROMPT = """你是军事史料结构化抽取器。下面是{desc}的一个分片（"=== PAGE n ===" 是 PDF 页码，OCR 件可能含错字，按上下文纠正）。

只输出一个 JSON 对象（不要任何其他文字）：
{{
 "records": [
  {{"type": "movement|battle|formation|dissolution|strength|command|control",
   "date": {{"earliest": "1948-11-06", "latest": "1948-11-06"}},
   "unit": "原文番号（点名到师/团级就按师/团记，不要聚合）", "side": "pla|roc",
   "action": "进至|攻占|防御|围歼|阻击|追击|渡海|撤退|组建|改称|被歼|起义|整训",
   "place": "现代县市级地名", "claim": "≤60字", "numbers": {{"strength": 0}},
   "parent": "文中明确的隶属上级(可选)", "source": {{"page": 123}}, "confidence": "high|medium|low"}}
 ],
 "battles": [ {{"name": "…", "start": "…", "end": "…", "place": "…", "units": ["…"], "result": "≤60字", "importance": 2, "source": {{"page": 1}}}} ],
 "oob": [ {{"text": "编制序列要点≤60字", "page": 1}} ]
}}
日期规则：上旬→01..10、中旬→10..20、下旬→21..月末、仅月→全月，能收窄就收窄。每条必须带 source.page。军/纵队/整编师及以上所有有地名的调动都要记。无法辨认就跳过。

正文：
{text}"""

TG_PROMPT = """你是作战文电结构化抽取器。下面是{desc}的一个分片（"=== PAGE n ===" 是页码标记）。这是电报/指示/讲话原文——重点是决策动机。

只输出一个 JSON 对象（不要任何其他文字）：
{{
 "records": [
  {{"type": "command",
   "date": {{"earliest": "1948-11-06", "latest": "1948-11-06"}},
   "issuer": "发令者（如 中央军委/毛泽东/东北野战军总部）",
   "recipients": ["受令单位或个人，保持原文称谓"],
   "unit": "主要受令部队番号", "side": "pla|roc",
   "docTitle": "原文题名（有则填）",
   "claim": "≤80字的命令/决策要旨（部署什么、意图是什么）",
   "place": "涉及的主要地点(可选)",
   "source": {{"page": 55}}, "confidence": "high|medium|low"}}
 ],
 "battles": [], "oob": []
}}
每份文电一条 command 记录，长文拆要点也可（同一 page）。文电中转述的部队动态用 movement/battle 类型记录（字段同一般抽取）。韵目代日要换算为日期。
任职/编制命令（如任命某人为某军司令员）、战役总结与发言人谈话中的军事内容同样要抽，不要跳过。issuer/unit 只写原文可证的，不做推断。

正文：
{text}"""


async def one(client, sem, args, chunk: Path, outdir: Path):
    out = outdir / (chunk.stem + ".json")
    if out.exists():
        try:
            json.loads(out.read_text(encoding="utf-8"))
            return "skip"
        except Exception:
            pass
    tpl = TG_PROMPT if args.kind == "telegram" else ZH_PROMPT
    prompt = tpl.format(desc=args.desc, text=chunk.read_text(encoding="utf-8")[:120000])
    async with sem:
        for attempt in range(4):
            try:
                r = await client.post(API, json={
                    "model": args.model,
                    "messages": [{"role": "user", "content": prompt}],
                    "response_format": {"type": "json_object"},
                    "max_tokens": 8000,
                    "temperature": 0.1,
                }, timeout=600)
                if r.status_code == 429 or r.status_code >= 500:
                    await asyncio.sleep(10 * (attempt + 1))
                    continue
                r.raise_for_status()
                content = r.json()["choices"][0]["message"]["content"]
                data = json.loads(content)
                assert isinstance(data.get("records"), list)
                out.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
                return f"ok records={len(data['records'])}"
            except Exception as e:
                if attempt == 3:
                    return f"FAIL {e}"
                await asyncio.sleep(5)


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--kind", choices=["zh", "telegram"], default="zh")
    ap.add_argument("--desc", required=True)
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--model", default="deepseek-v4-flash")
    ap.add_argument("--env-file", default=os.path.expanduser("~/.warplay-llm.env"))
    ap.add_argument("--concurrency", type=int, default=8)
    ap.add_argument("chunks", nargs="+")
    args = ap.parse_args()

    key = os.environ.get("DEEPSEEK_API_KEY")
    if not key and Path(args.env_file).exists():
        for line in Path(args.env_file).read_text().splitlines():
            if line.startswith("DEEPSEEK_API_KEY="):
                key = line.split("=", 1)[1].strip()
    if not key:
        sys.exit("no DEEPSEEK_API_KEY")

    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    sem = asyncio.Semaphore(args.concurrency)
    async with httpx.AsyncClient(headers={"Authorization": f"Bearer {key}"}) as client:
        tasks = [one(client, sem, args, Path(c), outdir) for c in args.chunks]
        for c, res in zip(args.chunks, await asyncio.gather(*tasks)):
            print(f"{Path(c).name}: {res}", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
