# Warplay Scenario File Format

Two versions coexist. **v1** (below) is self-contained and remains fully
supported — hand-authored scenarios can stay on it. **v2** adds what
multi-source, chronicle-scale data needs; see the Version 2 section at the
end. The engine accepts both.

# Version 1

A scenario file is a single self-contained JSON document describing one
campaign: the sides, the units and how they move over time, and the notable
events (battles, defections, decisions). The engine (backend + map frontend)
knows nothing about any specific war — everything it renders comes from these
files. Drop a new valid file into `data/scenarios/` and it appears in the app.

This document is the authoring contract, written so that an AI given good
historical sources can produce a valid file without reading the engine code.

## Top level

```jsonc
{
  "format": "warplay-scenario",     // required, literal
  "version": 1,                     // required, schema version
  "id": "huaihai-1948",             // required, unique slug = filename stem
  "title": "淮海战役",               // required
  "titleEn": "Huaihai Campaign",    // optional
  "period": { "start": "1948-11-06", "end": "1949-01-10" },  // required, ISO dates, inclusive
  "map": { "center": [33.9, 117.2], "zoom": 8 },             // required initial view, [lat, lng]
  "summary": "一段话的战役概述……",    // required, 1-3 sentences
  "sources": ["《中国人民解放军全国解放战争史》卷四", "…"],   // required, the literature the data was derived from
  "symbology": "app6-simplified",   // optional, default "app6-simplified" (see Symbology)
  "sides": [ … ],                   // required, see Sides
  "units": [ … ],                   // required, see Units
  "events": [ … ],                  // required (may be empty), see Events
  "phases": [ … ]                   // optional, see Phases
}
```

Time resolution is the **day**. All dates are `YYYY-MM-DD` strings within
`period`. Coordinates are `[lat, lng]` decimal degrees (WGS84), suitable for
modern base maps. Theaters crossing the antimeridian store longitudes
dateline-continuously (western hemisphere as `lng + 360`, e.g. Midway at
182.63) so tracks render unbroken — historical positions are placed at the modern location of
the named place.

## Sides

Belligerents. Usually two, but any number is allowed.

```jsonc
{
  "id": "pla",                // slug referenced by units
  "name": "中国人民解放军",
  "color": "#C8102E"          // marker/trail color for the whole side
}
```

## Units

The moving pieces: field armies, army groups (兵团), columns (纵队), corps —
whatever granularity the sources support. Prefer 10–25 aggregate units over
hundreds of small ones; the goal is a readable operational picture.

```jsonc
{
  "id": "kmt-7bt",            // unique slug
  "side": "roc",              // must match a side id
  "name": "第7兵团",           // full name
  "shortName": "黄百韬7兵团",   // shown on the map symbol, keep ≤ 8 chars ideally
  "echelon": "army-group",    // "front" | "army-group" | "corps" | "division" | "other"
                              //  front=野战军/剿总 XXXXX, army-group=兵团 XXXX, corps=军/纵队 XXX
  "kind": "infantry",         // "infantry" | "armor" | "artillery" | "hq" | "militia" | "other"
  "commander": "黄百韬",       // optional
  "strength": 100000,         // optional, personnel at start
  "track": [ … ],             // required, see Track
  "fate": {                   // optional; how the unit left the board
    "date": "1948-11-22",
    "type": "destroyed",      // "destroyed" | "surrendered" | "defected" | "withdrawn" | "merged"
    "note": "碾庄圩被全歼，黄百韬阵亡"
  }
}
```

### Track

Ordered keyframes of a unit's position and posture. Between keyframes the
frontend interpolates linearly; a unit holds its last position after its final
keyframe (until `fate.date`, after which it renders as eliminated).

```jsonc
{
  "date": "1948-11-08",
  "pos": [34.32, 117.90],
  "status": "encircled",      // "idle" | "moving" | "attacking" | "defending" | "encircled" | "routed"
  "note": "渡过京杭运河，集结于碾庄圩地区"   // optional, shown in the unit popup at this time
}
```

Rules:

- Dates strictly increasing within a track; first keyframe should be at or
  near `period.start` (a later first keyframe means the unit enters the board
  on that date — used for reinforcements).
- Give a keyframe wherever the unit's movement changes direction or its
  status changes; day-by-day keyframes are unnecessary.
- Positions should be real, checkable place locations (towns, river
  crossings), accurate to ~5 km. Name the place in `note` when it matters.

## Events

Searchable, clickable happenings: battles, defections, command decisions.

```jsonc
{
  "id": "nianzhuang",
  "name": "碾庄圩围歼战",
  "type": "battle",           // "battle" | "defection" | "movement" | "decision" | "other"
  "start": "1948-11-11",
  "end": "1948-11-22",        // omit for a single-day event
  "pos": [34.31, 117.90],
  "importance": 1,            // 1 = campaign-defining, 2 = major, 3 = minor
  "units": ["kmt-7bt", "pla-hy-main"],   // optional, ids of units involved
  "description": "华野主力对被围的黄百韬兵团发起围歼……",
  "result": "全歼国民党军第7兵团约10万人，黄百韬阵亡"   // optional
}
```

Active events (start ≤ current date ≤ end) render as pulsing battle markers;
past events remain as small muted markers.

## Phases

Optional named stages shown on the timeline.

```jsonc
{ "name": "第一阶段：围歼黄百韬兵团", "start": "1948-11-06", "end": "1948-11-22" }
```

## Symbology

The default `app6-simplified` renders each unit as a NATO-APP6-inspired
rectangle: side color fill, a kind glyph (infantry ⨯-field, HQ flag), and
`shortName` below. Echelon is shown as a plain Chinese tag above the frame
(野战军 / 兵团 / 军·纵队 / 师; `hq` units show 指挥部) instead of APP-6 X-marks:
1940s Chinese orders of battle stop at these levels, and NATO's finer
echelon granularity (brigades, motorized battalions…) is meaningless for
them, while Chinese tags read instantly for lay users. The frame-and-color
language is kept from APP-6; the classic mainland 战史图 red/blue arrow style
is a candidate for a future frontline/offensive overlay renderer. Files may
set `symbology` to reserve future renderers; unknown values fall back to the
default.

# Version 2 (additive)

Set `"version": 2`. Everything in v1 stays valid; v2 adds:

## Imprecise dates

Anywhere v1 takes a `"YYYY-MM-DD"` string, v2 also accepts
`{ "earliest": "1946-04-10", "latest": "1946-04-20" }` (中旬 etc.). The
engine renders the midpoint and treats the span as uncertainty (shown in
popups as "约"). Narrow the window whenever context allows — a bounded event
(如"四平失守后三日内") beats a calendar decade.

## Unit origin — no more units out of thin air

```jsonc
"origin": {
  "date": "1946-01-15",
  "type": "created",        // created | renamed-from | merged-from |
                            // split-from | entered-theater | defected-from
  "from": ["山东军区第3师", "冀热辽第16军分区曾克林部"],   // 番号或单位id
  "note": "于辽阳合编成立"
}
```

Rendered as a birth marker/animation at the first keyframe. `fate` (v1) is
the matching end-of-life; v2 adds fate type `"disbanded"`. Together they
cover 创建、改称、合并、分解、易帜、投降、覆灭。

## Inferred positions

Keyframes may carry `"inferred": true` — the position is our interpolation
or editorial guess, not a sourced location. The engine renders the unit
translucent with a dashed trail there, and the popup says 位置为推测.
Additionally the engine stops interpolating across gaps > 30 days regardless
of flag: the unit holds its last sourced position with a 史料空白 hint.

## Control areas and frontlines

```jsonc
"areas": [
  { "date": "1946-05-01", "side": "pla",
    "polygon": [[lat,lng], ...], "label": "北满根据地", "inferred": true }
],
"frontlines": [
  { "date": "1946-06-07", "points": [[lat,lng], ...], "note": "停战线" }
]
```

Coarse polygons are fine — 控制区 is impressionistic by nature; mark them
`inferred` unless a source draws the line. Attack/defense roles inside
events stay **text-only for now** (description/result); we deliberately
defer structured 攻防角色 until the corpus shows what shapes exist.

## Unit hierarchy

Units may declare a parent within the scenario:

```jsonc
{ "id": "3z-7s", "parent": "3z", "echelon": "division", ... }
```

Divisions/regiments are first-class units with their own tracks — the same
rendering machinery applies. The engine may later use `parent` for
expand/collapse and echelon-level filtering; files should carry the
relation now so the data outlives the current renderer. Time-varying
subordination (师调隶) lives in the registry (`subordination` list), not in
scenario files — a scenario spans a period short enough to pin one parent;
when it doesn't, split the unit entry at the transfer date.

## Places — control-change markers (占领点)

Cities/towns whose change of hands the sources explicitly record. Sparse by
design: a place appears only from its first recorded capture — no capture
fact, no marker (absent beats invented).

```jsonc
"places": [
  { "name": "四平", "pos": [43.17, 124.35],
    "control": [                       // chronological; renders as a dot
      { "date": "1946-03-17", "side": "pla", "note": "一战四平攻克", "factRefs": ["f-000812"] },
      { "date": "1946-05-19", "side": "roc", "note": "四平保卫战后失守" },
      { "date": "1948-03-13", "side": "pla", "note": "四平攻坚战收复" }
    ] }
]
```

The engine draws a small dot in the controlling side's color, switching at
each control date; the popup lists the full hand-over history. This is the
lightweight precursor to control-area polygons (`areas`).

## Commands — the motivation layer

Scenario-level array attaching decision documents to units:

```jsonc
"commands": [
  { "date": "1948-11-07",                  // or {earliest, latest}
    "issuer": "中央军委",
    "recipients": ["hy", "zy"],            // scenario unit ids (or free text)
    "title": "《关于淮海战役的作战方针》",
    "claim": "第一阶段集中兵力歼灭黄百韬兵团，完成中间突破",
    "source": { "doc": "jfzs4", "page": 312 } }
]
```

The engine shows a unit's received/issued commands near the current date in
its popup — the "why it moves" beside the "how it moves". Optional in both
versions; generated scenarios fill it from `type: "command"` facts.

## Registry linkage (pipeline-generated scenarios)

```jsonc
"units": [ { "id": "3z", "registryId": "pla-nena-3z", ... } ],
"track": [ { "date": ..., "factRefs": ["f-004217"], ... } ]
```

Optional for hand-authored files, required for scenarios generated from the
fact layer (`docs/DATA_ARCHITECTURE.md`). `registryId` is what lets two
scenarios (or two books) agree they are talking about the same 部队.

## Authoring guidance (for humans and AI)

1. Work from at least two independent published sources; list them in
   `sources`. Prefer mainland Chinese academic/official military histories
   for PLA-era campaigns (战史, 军史, 党史 series), cross-checked where possible.
2. Model the operational level: army groups / columns, not regiments.
3. Every unit that appears in an `events[].units` list must exist in `units`.
4. Prefer fewer, well-sourced keyframes over dense guessed ones.
5. Uncertainty is fine — say so in `note` ("位置约在…一带").
6. Validate: `python -m pytest tests/` checks every file in `data/scenarios/`
   against these rules (referential integrity, date ordering, bounds).
