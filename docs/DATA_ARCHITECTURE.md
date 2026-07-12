# Warplay Data Architecture (v2)

Three layers, strictly separated. Raw sources never reach the renderer;
scenarios never invent facts.

```
┌─ 来源层 sources ─────────────────────────────────────────────┐
│ reference/*.pdf (git-ignored) → OCR text → per-book extracts │
│ tools/chronicle-pipeline/                                    │
└──────────────────────────┬───────────────────────────────────┘
                           ▼
┌─ 事实层 facts + registry ────────────────────────────────────┐
│ data/registry/units.json   部队权威名录（谱系/改称/易帜/指挥员）│
│ data/registry/places.json  地名辞典（变体→坐标）              │
│ data/facts/<doc>/records.jsonl  单源记录（含页码溯源）        │
│ data/facts/facts.jsonl     跨源核对后的事实（含冲突裁决）      │
└──────────────────────────┬───────────────────────────────────┘
                           ▼
┌─ 表现层 scenarios ───────────────────────────────────────────┐
│ data/scenarios/*.json  战役文件（v1/v2），从事实层选取、成文   │
└──────────────────────────────────────────────────────────────┘
```

## 事实层

### 单源记录 `data/facts/<doc-slug>/records.jsonl`

One JSON object per line, straight from the extraction agent for one book.
**Every record must carry its page number** — this is the provenance unit.

```jsonc
{
  "type": "movement",          // movement | battle | formation | dissolution
                               // | strength | command | control
  "date": { "earliest": "1946-04-10", "latest": "1946-04-20" },
                               // 精确日 → earliest == latest；"中旬" → 10..20，
                               // "上旬" → 01..10，"下旬" → 21..月末，仅月份 → 全月。
                               // 上下文可收窄时收窄（如"四平失守后三日内"）。
  "unit": "东北民主联军第3纵队",  // 原文番号；归并到 registry 由合并器做
  "side": "pla",
  "action": "进至",
  "place": "四平以南",
  "claim": "≤60字的事实陈述",
  "numbers": { "strength": 40000 },   // 可选：兵力/歼敌/俘虏等数字
  "source": { "doc": "jfzs3", "page": 217 },
  "confidence": "high"         // high | medium(OCR存疑/上下文推断) | low
}
```

### 合并事实 `data/facts/facts.jsonl`

The merger groups single-source records that describe the same happening
(same registry unit + overlapping date window + compatible type/place) and
emits one fact:

```jsonc
{
  "fid": "f-004217",
  "type": "movement",
  "date": { "earliest": "1946-04-14", "latest": "1946-04-18" },  // 各源交集；不相交则见 conflict
  "unitId": "pla-nena-3z",           // registry id
  "place": { "name": "四平", "pos": [43.17, 124.35] },
  "claim": "第3纵队进至四平以南参加保卫战",
  "sources": [ { "doc": "jfzs3", "page": 217 }, { "doc": "dashiji", "page": 52 } ],
  "status": "corroborated",          // single-source | corroborated | conflicted | resolved
  "conflict": null                   // conflicted/resolved 时记录各源主张与裁决理由
}
```

### 冲突裁决规则

1. 各源一致（日期窗相交、地点/数字兼容）→ `corroborated`，日期取交集。
2. 冲突时，**《全国解放战争史》（军事科学出版社，五卷，doc: jfzs1..jfzs5）为最终信源**——
   除非 ≥2 个相互独立的其他信源一致地与它相悖，此时标 `resolved`
   并在 `conflict.note` 里写明裁决理由；任何裁决都不删除落选主张。
3. 数字类（兵力、歼敌数）不同源常有出入：保留全部主张于 `conflict.claims`，
   `numbers` 取权威源值。
4. 孤证（`single-source`）可用，但表现层渲染时应继承其 confidence。

## 部队权威名录 `data/registry/units.json`

Cross-source identity. Scenario units and facts reference these ids; a unit's
whole life (创建、改称、合并、易帜、覆灭) lives here, once.

```jsonc
{
  "id": "pla-nena-3z",
  "names": ["东北民主联军第3纵队", "东北人民解放军第3纵队", "东北野战军第3纵队", "3纵"],
  "side": "pla",                     // 记录初始阵营；易帜见 lifecycle
  "echelon": "corps",
  "lifecycle": [
    { "date": "1946-01-15", "event": "created", "from": ["山东军区第3师", "冀热辽第16军分区曾克林部"], "note": "于辽阳合编" },
    { "date": "1948-01-01", "event": "renamed", "note": "东北民主联军改称东北人民解放军" },
    { "date": "1948-11-01", "event": "renamed", "to": "中国人民解放军第40军" }
  ],
  "commanders": [
    { "name": "程世才", "from": "1946-01", "to": "1946-08" },
    { "name": "韩先楚", "from": "1947-09", "to": "1948-11" }
  ]
}
```

`lifecycle.event` ∈ `created | renamed | merged-into | split | side-changed |
destroyed | disbanded`。易帜（起义部队改编）用 `side-changed` + 新旧番号，
解决"60军→50军"这类 v1 无法表达的情况。指挥员任期供将领视角检索
（同一将领先后指挥多支部队，绝不能按人名做静态映射——万毅教训）。

### 编制隶属（管理关系，带时间区间）

名录不设层级上限：师、团一级同样是独立条目（如 `pla-nena-3z-7s` 第7师），
用 `subordination` 挂到带时间区间的上级——隶属关系会变（师在纵队间调动、
纵队改隶兵团），所以是关系列表而非静态 parent 字段：

```jsonc
{
  "id": "pla-nena-3z-7s",
  "names": ["东北民主联军第3纵队第7师", "3纵7师", "第7师"],
  "side": "pla", "echelon": "division",
  "subordination": [
    { "parent": "pla-nena-3z", "from": "1946-01-15", "to": "1948-11-13" }
  ],
  "lifecycle": [ ... ]
}
```

抽取规则相应放宽：史料点名到师/团时**按原级别记录**（不得悄悄聚合到
纵队），能从上下文判定隶属就带上 parent。表现层拿到层级数据后可以做
展开/折叠、按级别过滤的渲染——数据先行，渲染跟进。

## 位置解析层（2026-07 实装）

单条记录的"最优地理编码"不可信——同名地害死冀南军区（跑到上海郊外）、
华野3纵（越南边境）。位置必须在**上下文**中解析（用户方法论）：

1. **多候选**：涉及轨迹违例的地名存 Nominatim 前5候选
   （`places.json` 的 `candidates` 字段，`geocode_candidates.py`）。
2. **物理约束择优**（scenario_gen 轨迹构建）：下一帧只能取
   `Δ天数 × 120km`（海军 1400km，铁运/海运豁免 ×5）可达的候选，取最近者；
   无可达候选**丢弃该帧**——宁缺勿错。
3. **驻地先验**：军区/地域命名的单位（冀南军区、苏北兵团），首帧候选
   按单位名内含的区域锚点择近；600km 外一律不认。

**层级跟随（规划）**：下级单位无自身位置期间，可按 registry
`subordination` 继承上级位置（渲染为 inferred）；反向约束——下级不得在
数日内跳到上级数百公里外。待隶属关系数据充实后实装；同理，上级地理
控制状态变化是否传导到下级占领点，由地理实体注册表的隶属关系决定。

## 地理实体注册表（规划：地名辞典的下一形态）

控制区问题的前提（用户判断，2026-07-10）：需要一套**中国时序地理位置
关系信息**——地点像部队一样要有注册身份。规划中的 places registry v2：

```jsonc
{
  "id": "pl-siping",
  "names": ["四平", "四平街", "四平市"],
  "type": "city",                    // city | county | town | feature | region
  "pos": [43.17, 124.35],
  "admin": [                         // 带时间区间的行政隶属（1945县名≠今名）
    { "parent": "pl-liaobei-prov", "from": "1945-08", "to": "1949-04" }
  ]
}
```

控制区由此**推导而非手绘**：控制点事实挂到注册地点 → 县级地点的控制状态
着色其行政区多边形（现代县界 GeoJSON 公开可得）→ 同侧相邻县面合并即为
控制区，随时间演化，全程可溯源到占领事实。战线同理可从控制区边界导出
（国共战场穿插强、战线概念弱，此推导天然容忍犬牙交错）。实施排在太平洋
架构讨论之后——海战场景（岛屿+海域）同样受益于该模型。

**时序区域实体**（用户方向，2026-07-12）：史料中的大区名（陕北、川西、
苏北、豫皖苏边区）是有时代边界的 `type: "region"` 实体——"陕北"在
1947 年指哪些县，需要注册而非临时猜测。区域实体带 `members`（时间区间
的下辖地点列表），支撑两类物理校验：① 部队"进入陕北"可落到区域质心并
按成员县约束后续位置；② **控制一致性**——某方控制一片区域时，区域内部
或紧邻的对方孤立控制点默认存疑，进核查队列（`audit_lifecycle.py` 的
孤点审计是无区域数据时的近似：≥3 个对方邻点包围 + 无己方邻点 = 疑点；
济南、长春这类历史上真实的孤立据点会被标出，由考证确认后放行）。

## 地名辞典的范围说明

地理编码用 OSM Nominatim（countrycodes + 战区 viewbox 双重约束，结果
缓存于 `data/registry/places.json`，人工补丁标 `source: "manual"`）。
坐标为 WGS84，架构无国别绑定——跨出中国只需换查询参数。**已知改造点**：
辞典目前是扁平 name→坐标映射，跨国语料出现同名异地时需升级为区域限定
键（或一名多候选、按战区消歧）；大规模导入可自建 Nominatim 实例绕开
公共 API 限速。

## 决策文件与动机层

语料中的作战电报、战役指示（毛泽东军事文电、各野战军文选编等）是
**动机数据**：它们解释部队为什么这样运动。事实层用 `type: "command"`
记录，并加发令/受令关系：

```jsonc
{
  "type": "command",
  "date": { "earliest": "1948-10-10", "latest": "1948-10-10" },
  "issuer": "中央军委",                  // 发令者（registry id 或机构名）
  "recipients": ["pla-nena-2bt"],       // 受令单位
  "claim": "电令塔山方向'必须死守，不许后退'",
  "source": { "doc": "mao-junshi-c05", "page": 123 },
  "docTitle": "《关于塔山防御的部署》"    // 可选：原文电题名
}
```

表现层：单位弹窗可列出当前日期附近它收到/发出的命令，把"动"和
"为什么动"放在一起——这构成叙事的动机链。生成场景时 command 事实
可回填到 keyframe note 或 event description。

- 战役文件 v2 的 `units[].registryId`、事实引用是**可选**的：手工场景仍可
  自包含；管线生成的场景必须回链。
- 从 facts 生成场景 = 选择（时间窗、战区、单位集）+ 成文（summary、事件
  description）。生成器输出的每个 keyframe 应携带 `factRefs`（fid 列表），
  渲染层不用它，校验和回溯用它。

## 版权与入库边界

`reference/` 与 OCR 全文永不入库。入库的只有：结构化事实（事实不受版权
保护）、页码引用、以及我们自己撰写的摘要文本。
