/* Warplay frontend — scenario-agnostic campaign playback on a Leaflet map. */

const DAY_MS = 86400000;
const ECHELON_LABELS = { front: "野战军", "army-group": "兵团", corps: "军·纵队", division: "师", other: "" };
const STATUS_LABELS = {
  idle: "驻止", moving: "行进", attacking: "进攻",
  defending: "防御", encircled: "被围", routed: "溃退",
};
const FATE_LABELS = {
  destroyed: "被歼灭", surrendered: "投降", defected: "起义",
  withdrawn: "撤离战场", merged: "并入他部",
};
const EVENT_GLYPHS = { battle: "⚔", defection: "🏳", decision: "◎", movement: "➤", other: "•" };
const PHASE_COLORS = ["#5a8770", "#b08a4f", "#7a5f9e", "#4f7fa8"];

const ALL = "__all__";

const state = {
  scenario: null,
  t: 0,            // float days since period.start
  totalDays: 0,
  playing: false,
  timer: null,
  units: [],       // enriched units with day-indexed keyframes + leaflet layers
  events: [],      // enriched events with markers
  enabledSrcs: new Set(),  // global mode: visible source scenarios
};

const map = L.map("map", { zoomControl: true });
// Leaflet 1.9 ships a Ukrainian flag in its attribution prefix; a flag of any
// present-day war reads as commentary on the one being mapped here. Keep the
// credit, drop the flag.
map.attributionControl.setPrefix(
  '<a href="https://leafletjs.com" title="A JavaScript library for interactive maps">Leaflet</a>');
const cyclosm = L.tileLayer("https://{s}.tile-cyclosm.openstreetmap.fr/cyclosm/{z}/{x}/{y}.png", {
  maxZoom: 20,
  attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> 贡献者 | ' +
    '渲染 © <a href="https://www.cyclosm.org">CyclOSM</a>',
});
const osm = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
  maxZoom: 19,
  attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> 贡献者',
});
// 战史底图：纯地形晕渲，无边界/注记/道路（当年边界未定，也规避审图问题）；
// 大江大河为战史阅读刚需，用 Natural Earth 公版数据自托管叠加
const relief = L.tileLayer(
  "https://server.arcgisonline.com/ArcGIS/rest/services/World_Shaded_Relief/MapServer/tile/{z}/{y}/{x}", {
  maxZoom: 16, maxNativeZoom: 13, attribution: "地形 © Esri",
});
const hillshade = L.tileLayer(
  "https://server.arcgisonline.com/ArcGIS/rest/services/Elevation/World_Hillshade/MapServer/tile/{z}/{y}/{x}", {
  maxZoom: 16, maxNativeZoom: 16, opacity: 0.35, attribution: "山影 © Esri",
});
const hydro = L.layerGroup();  // rivers + lakes, filled async below
const warmap = L.layerGroup([relief, hillshade, hydro]);
warmap.addTo(map);
(async () => {
  try {
    const [rv, lk] = await Promise.all([
      fetch("static/geo/rivers.json").then((r) => r.json()),
      fetch("static/geo/lakes.json").then((r) => r.json()),
    ]);
    hydro.addLayer(L.geoJSON(rv, {
      interactive: false,
      style: (f) => ({ color: "#7fa8c9", weight: f.properties.name ? 1.2 : 0.8, opacity: 0.75 }),
    }));
    hydro.addLayer(L.geoJSON(lk, {
      interactive: false,
      style: { color: "#7fa8c9", weight: 0.7, fillColor: "#a9c6dd", fillOpacity: 0.55, opacity: 0.8 },
    }));
  } catch (e) { /* 水系加载失败不阻塞地图 */ }
})();
L.control.layers({ "战史底图（地形）": warmap, "简洁 (CyclOSM)": cyclosm, "标准 (OSM)": osm }).addTo(map);

const $ = (id) => document.getElementById(id);

/* 历史地名层：当年称呼的重镇（数据来自事实库，底图零注记） */
const labelLayer = L.layerGroup();
map.on("zoomend", () => renderPlaceLabels(state.scenario));
function eraName(l, dateStr) {
  // 窗口内改名的城市（北平→北京 1949-09-27）：标签随时间轴换字
  if (!l.eras || !dateStr) return l.name;
  for (const e of l.eras) {
    if ((!e.from || dateStr >= e.from) && (!e.until || dateStr < e.until)) return e.name;
  }
  return l.name;
}
let labelDateKey = "";
function renderPlaceLabels(sc) {
  labelLayer.clearLayers();
  if (!sc || !sc.labels) return;
  const z = map.getZoom();
  const dateStr = currentDateStr();
  labelDateKey = sc.labels.map((l) => (l.eras ? eraName(l, dateStr) : "")).join("|");
  for (const l of sc.labels) {
    if (l.tier > 1 && z < 7) continue;
    labelLayer.addLayer(L.marker(l.pos, {
      interactive: false, keyboard: false,
      icon: L.divIcon({ className: "place-label-wrap",
        html: `<span class="place-label t${l.tier}">${eraName(l, dateStr)}</span>`, iconSize: [0, 0] }),
    }));
  }
}
function currentDateStr() {
  if (!state.scenario) return "";
  const t0 = Date.parse(state.scenario.period.start + "T00:00:00Z");
  return new Date(t0 + Math.floor(state.t) * DAY_MS).toISOString().slice(0, 10);
}
function refreshEraLabels() {
  if (!state.scenario || !state.scenario.labels) return;
  const dateStr = currentDateStr();
  const key = state.scenario.labels.map((l) => (l.eras ? eraName(l, dateStr) : "")).join("|");
  if (key !== labelDateKey) renderPlaceLabels(state.scenario);
}


function parseDay(dateStr, t0) {
  return (Date.parse(dateStr + "T00:00:00Z") - t0) / DAY_MS;
}

/* v2 dates may be {earliest, latest} windows — render at the midpoint, flag as approximate */
function dayOf(d, t0) {
  if (typeof d === "string") return { d: parseDay(d, t0), approx: false };
  const lo = parseDay(d.earliest, t0), hi = parseDay(d.latest, t0);
  return { d: (lo + hi) / 2, approx: hi - lo >= 1 };
}

function fmtDate(t) {
  const d = new Date(Date.parse(state.scenario.period.start + "T00:00:00Z") + Math.floor(t) * DAY_MS);
  return `${d.getUTCFullYear()}年${d.getUTCMonth() + 1}月${d.getUTCDate()}日`;
}

/* ---------- scenario loading ---------- */

async function init() {
  const list = await (await fetch("api/scenarios")).json();
  const sel = $("scenario-select");
  sel.innerHTML = "";
  if (list.length > 1) {
    const opt = document.createElement("option");
    opt.value = ALL;
    opt.textContent = "🌍 全局时间线（全部史料）";
    sel.appendChild(opt);
  }
  for (const s of list) {
    const opt = document.createElement("option");
    opt.value = s.id;
    opt.textContent = s.title;
    sel.appendChild(opt);
  }
  sel.onchange = () => loadScenario(sel.value);
  state.scenarioList = list;
  const wanted = new URLSearchParams(location.search).get("scenario");
  // war view first: the nationwide scenario is the default lens on the war
  const first = wanted === ALL ? { id: ALL }
    : list.find((s) => s.id === wanted) || list.find((s) => s.id.startsWith("quanguo")) || list[0];
  if (!first) return;
  sel.value = first.id;
  await loadScenario(first.id);
}

function mergeScenarios(list) {
  const starts = list.map((s) => s.period.start).sort();
  const ends = list.map((s) => s.period.end).sort();
  const sides = [];
  for (const s of list)
    for (const side of s.sides)
      if (!sides.find((x) => x.id === side.id)) sides.push(side);
  return {
    id: ALL,
    title: "全局时间线",
    period: { start: starts[0], end: ends[ends.length - 1] },
    map: { center: [38.8, 119.5], zoom: 5 },
    summary: "全部已收录史料的部队行动与战斗，归一到同一张地图和时间轴。用下方图层开关聚焦某部史料，或全部打开做全景观察。",
    sources: [...new Set(list.flatMap((s) => s.sources || []))],
    sides,
    units: list.flatMap((s) =>
      s.units.map((u) => ({ ...u, id: `${s.id}:${u.id}`, src: s.id, srcTitle: s.title }))),
    events: list.flatMap((s) =>
      s.events.map((e) => ({ ...e, id: `${s.id}:${e.id}`, src: s.id, srcTitle: s.title }))),
    places: list.flatMap((s) =>
      (s.places || []).map((pl) => ({ ...pl, src: s.id }))),
    commands: list.flatMap((s) => s.commands || []),
    phases: [],
    subScenarios: list.map((s) => ({ id: s.id, title: s.title, period: s.period })),
  };
}

let loadSeq = 0;

async function loadScenario(id) {
  const seq = ++loadSeq;  // stale async loads must never clobber a newer one
  stopPlayback();
  for (const u of state.units) { u.marker?.remove(); u.trail?.remove(); }
  for (const e of state.events) e.marker?.remove();

  let sc;
  if (id === ALL) {
    const metas = await (await fetch("api/scenarios")).json();
    const full = await Promise.all(
      metas.map((m) => fetch(`api/scenarios/${m.id}`).then((r) => r.json())));
    sc = mergeScenarios(full);
    state.enabledSrcs = new Set(full.map((s) => s.id));
  }
  else {
    sc = await (await fetch(`api/scenarios/${id}`)).json();
  }
  if (seq !== loadSeq) return;  // a newer load superseded this one
  state.scenario = sc;
  labelLayer.addTo(map);
  renderPlaceLabels(sc);
  const t0 = Date.parse(sc.period.start + "T00:00:00Z");
  state.totalDays = parseDay(sc.period.end, t0);
  state.t = 0;

  state.units = sc.units.map((u) => {
    // files order keyframes by window start; rendering interpolates at window
    // midpoints, which can disorder (a month-wide Jan window's midpoint lands
    // after a precise late-Dec date) and make units bounce — sort by midpoint
    // and drop non-advancing frames
    const kfs = u.track.map((k) => ({ ...k, ...dayOf(k.date, t0) })).sort((a, b) => a.d - b.d);
    const mono = [];
    for (const k of kfs) if (!mono.length || k.d > mono[mono.length - 1].d + 0.01) mono.push(k);
    return {
      ...u,
      keyframes: mono,
      fateDay: u.fate ? dayOf(u.fate.date, t0).d : Infinity,
      sideColor: sc.sides.find((s) => s.id === u.side)?.color || "#666",
      marker: null, trail: null, iconKey: "",
    };
  });
  state.commands = (sc.commands || []).map((c) => ({ ...c, ...dayOf(c.date, t0) }));
  for (const pl of state.places || []) pl.marker?.remove();
  state.places = (sc.places || []).map((pl) => ({
    ...pl,
    control: pl.control.map((c) => ({ ...c, ...dayOf(c.date, t0) })).sort((a, b) => a.d - b.d),
    marker: null, curSide: null,
  }));
  state.events = sc.events.map((e) => ({
    ...e,
    startD: parseDay(e.start, t0),
    endD: parseDay(e.end || e.start, t0),
    marker: null, markerState: "",
  }));

  map.setView(sc.map.center, sc.map.zoom);
  $("scenario-title").textContent = sc.title + (sc.titleEn ? ` · ${sc.titleEn}` : "");
  $("scenario-summary").textContent = sc.summary;
  $("sources").innerHTML = "史料来源：" + sc.sources.map((s) => `<div>· ${s}</div>`).join("");
  renderLegend(sc);
  renderPhaseBand(sc);
  renderEventList();

  const slider = $("time-slider");
  slider.max = state.totalDays;
  slider.value = 0;
  const url = new URL(location);
  url.searchParams.set("scenario", id);
  history.replaceState(null, "", url);
  render();
}

function renderLegend(sc) {
  let html = sc.sides
    .map((side) => {
      const n = sc.units.filter((u) => u.side === side.id).length;
      return `<div class="legend-row">
        <span class="legend-swatch" style="border-color:${side.color};background:${side.color}33"></span>
        <span>${side.name.split("（")[0]}（${n} 个单位）</span></div>`;
    })
    .join("");
  // campaign lenses: campaigns are focus jumps inside the war's own data —
  // the scenario carries them; falling back to sibling scenarios is legacy
  const isWarView = sc.id === ALL || sc.id.startsWith("quanguo");
  const lenses = sc.campaigns || (state.scenarioList || []).filter(
    (s) => s.map && !s.id.startsWith("quanguo") && s.id !== sc.id);
  if ((sc.campaigns || isWarView) && lenses.length) {
    html += `<div class="legend-title">战役聚焦</div><div class="lens-row">` + lenses
      .map((s) => `<button class="lens-btn" data-lens="${s.id}">${s.title}</button>`)
      .join("") + `</div>`;
  }
  if (sc.subScenarios) {
    html += `<div class="legend-title">史料图层</div>` + sc.subScenarios
      .map((s) => `<label class="legend-row src-toggle">
        <input type="checkbox" data-src="${s.id}" checked>
        <span>${s.title}</span>
        <span class="src-period">${s.period.start.slice(0, 7)} ~ ${s.period.end.slice(0, 7)}</span>
      </label>`)
      .join("");
  }
  $("legend").innerHTML = html;
  for (const box of $("legend").querySelectorAll("input[data-src]")) {
    box.onchange = () => {
      box.checked ? state.enabledSrcs.add(box.dataset.src) : state.enabledSrcs.delete(box.dataset.src);
      renderEventList();
      render();
    };
  }
  for (const btn of $("legend").querySelectorAll(".lens-btn")) {
    btn.onclick = () => {
      const s = (sc.campaigns || []).find((x) => x.id === btn.dataset.lens) ||
        state.scenarioList.find((x) => x.id === btn.dataset.lens);
      if (!s) return;
      stopPlayback();
      const t0 = Date.parse(state.scenario.period.start + "T00:00:00Z");
      state.t = Math.max(0, Math.min(parseDay(s.period.start, t0), state.totalDays));
      map.setView(s.map.center, s.map.zoom);
      render();
    };
  }
}

function srcHidden(x) {
  return x.src && !state.enabledSrcs.has(x.src);
}

function renderPhaseBand(sc) {
  const band = $("phase-band");
  band.innerHTML = "";
  const t0 = Date.parse(sc.period.start + "T00:00:00Z");
  (sc.phases || []).forEach((p, i) => {
    const seg = document.createElement("div");
    seg.className = "phase-seg";
    const len = parseDay(p.end, t0) - parseDay(p.start, t0) + 1;
    seg.style.width = `${(len / (state.totalDays + 1)) * 100}%`;
    seg.style.background = PHASE_COLORS[i % PHASE_COLORS.length];
    seg.title = `${p.name}（${p.start} ~ ${p.end}）`;
    band.appendChild(seg);
  });
}

/* ---------- interpolation ---------- */

function unitAt(u, t) {
  const kf = u.keyframes;
  if (t < kf[0].d) return null;                        // not on the board yet
  const eliminated = t >= u.fateDay;
  if (eliminated && u.fate.type !== "destroyed" && u.fate.type !== "surrendered") return null;
  if (eliminated && t - u.fateDay > 120) return null; // wreck markers don't outlive the news

  let i = kf.length - 1;
  while (i > 0 && kf[i].d > t) i--;
  const GAP_DAYS = 30; // beyond this, interpolating fabricates a march that never happened
  const SILENCE_DAYS = 120; // no evidence and no fate this long -> off the board (宁缺勿错)
  let pos, stale = false;
  if (i === kf.length - 1 || eliminated) {
    if (!eliminated && !u.fateDay && t - kf[kf.length - 1].d > SILENCE_DAYS) return null;
    pos = kf[Math.min(i, kf.length - 1)].pos;
    if (eliminated) pos = kf[kf.length - 1].pos;
    stale = !eliminated && t - kf[kf.length - 1].d > GAP_DAYS / 2;
  } else {
    const a = kf[i], b = kf[i + 1];
    if (b.d - a.d > GAP_DAYS) {
      pos = a.pos;
      stale = t - a.d > GAP_DAYS / 2;
    } else {
      const f = (t - a.d) / (b.d - a.d);
      pos = [a.pos[0] + (b.pos[0] - a.pos[0]) * f, a.pos[1] + (b.pos[1] - a.pos[1]) * f];
    }
  }
  let note = "";
  for (let j = i; j >= 0; j--) if (kf[j].note) { note = kf[j].note; break; }
  return { pos, status: kf[i].status || "idle", note, eliminated, kfIndex: i,
           inferred: !!kf[i].inferred, approx: !!kf[i].approx, stale };
}

/* ---------- rendering ---------- */

function unitEra(u) {
  // era-correct designation (东北民主联军→东北野战军) for the current date
  if (!u.eras) return null;
  const d = currentDateStr();
  let cur = u.eras[0];
  for (const e of u.eras) { if (e.from <= d) cur = e; else break; }
  return cur;
}

function unitIconHtml(u, snap) {
  const cls = `unit-symbol status-${snap.status}${snap.eliminated ? " eliminated" : ""}` +
    (snap.inferred || snap.stale ? " inferred" : "");
  const tag = u.typeCode ? (u.hull || u.typeCode)
    : u.kind === "hq" ? "指挥部" : (ECHELON_LABELS[u.echelon] ?? "");
  return `<div class="${cls}">
    <div class="unit-echelon">${tag}</div>
    <div class="unit-frame kind-${u.kind}" style="border-color:${u.sideColor};color:${u.sideColor}">${u.kind === "naval" ? `<span class="ship-code">${u.typeCode || "•"}</span>` : ""}</div>
    <div class="unit-label">${(unitEra(u) || {}).short || u.shortName || u.name}</div>
  </div>`;
}

function tenureActive(c, t) {
  const t0 = Date.parse(state.scenario.period.start + "T00:00:00Z");
  const from = c.from ? parseDay(c.from.length === 7 ? c.from + "-01" : c.from, t0) : -Infinity;
  const to = c.to ? parseDay(c.to.length === 7 ? c.to + "-28" : c.to, t0) : Infinity;
  return from <= t && t <= to;
}

function unitPopupHtml(u, snap) {
  const rows = [];
  if (u.nameZh) rows.push(`中文：${u.nameZh}`);
  if (u.shipClass) rows.push(`舰级：${u.shipClass}${u.hull ? `（${u.hull}）` : ""}`);
  if (u.commanders && u.commanders.length) {
    // PLA-style multi-role command staff, tenure-filtered to the current date
    const now = u.commanders.filter((c) => tenureActive(c, state.t));
    const shown = now.length ? now : u.commanders;
    rows.push((now.length ? "指挥序列：" : "指挥序列（任期跨窗口）：") + shown.slice(0, 6)
      .map((c) => `${c.role || ""} ${c.name}${c.from ? `<span class="pop-tenure">（${c.from}${c.to ? "~" + c.to : "起"}）</span>` : ""}`)
      .join("；"));
  } else if (u.commander) rows.push(`指挥员：${u.commander}`);
  if (u.strength) rows.push(`兵力：约 ${(u.strength / 10000).toFixed(u.strength % 10000 ? 1 : 0)} 万人`);
  rows.push(`状态：${snap.eliminated ? FATE_LABELS[u.fate.type] : (STATUS_LABELS[snap.status] || snap.status)}`);
  if (snap.eliminated && u.fate.note) rows.push(`<span class="pop-fate">${u.fate.note}</span>`);
  else if (snap.note) rows.push(`<span class="pop-note">${snap.note}</span>`);
  if (snap.inferred) rows.push(`<span class="pop-note">⚠ 当前位置为推测</span>`);
  else if (snap.stale) rows.push(`<span class="pop-note">⚠ 史料空白期，驻止于最后已知位置</span>`);
  if (snap.approx) rows.push(`<span class="pop-note">（关键帧日期为约数）</span>`);
  const bare = u.id.split(":").pop();
  const all = (state.commands || []).filter((c) =>
    (c.recipients || []).includes(bare) || c.issuer === u.name);
  const near = all.filter((c) => Math.abs(c.d - state.t) <= 15)
    .sort((a, b) => Math.abs(a.d - state.t) - Math.abs(b.d - state.t)).slice(0, 4);
  if (near.length) {
    rows.push(`<span class="pop-cmd-head">相关命令 ±15天（共关联 ${all.length} 条）</span>`);
    for (const c of near.sort((a, b) => a.d - b.d)) {
      const dt = typeof c.date === "string" ? c.date : `约${c.date.earliest}`;
      const dir = c.issuer === u.name ? "发" : "收";
      rows.push(`<span class="pop-cmd"><b>${dt}</b> [${dir}] ${c.issuer}${c.title ? `《${c.title}》` : ""}：${c.claim}` +
        (c.source ? `<span class="pop-tenure">（${c.source.doc} p${c.source.page ?? "?"}）</span>` : "") + `</span>`);
    }
  } else if (all.length) {
    rows.push(`<span class="pop-cmd-head">相关命令：当前日期±15天无，全程共 ${all.length} 条</span>`);
  }
  if (u.srcTitle) rows.push(`<span class="pop-note">史料：${u.srcTitle}</span>`);
  const era = unitEra(u);
  const eraNote = era && era.name !== u.name ? `<span class="pop-tenure">（原 ${u.name}）</span>` : "";
  return `<h3>${(era || {}).name || u.name}${eraNote}</h3>${rows.join("<br>")}`;
}

function eventPopupHtml(e) {
  const span = e.end && e.end !== e.start ? `${e.start} ~ ${e.end}` : e.start;
  return `<h3>${EVENT_GLYPHS[e.type] || "•"} ${e.name}</h3>
    <div class="pop-note">${span}</div>
    <div style="margin-top:4px">${e.description || ""}</div>
    ${e.result ? `<div class="pop-fate" style="margin-top:4px">${e.result}</div>` : ""}`;
}

let lastRenderT = -Infinity;

function render() {
  refreshEraLabels();
  const t = state.t;
  if (state.playing && t < lastRenderT - 0.5) {
    console.warn(`[warplay] time regressed during playback: ${lastRenderT.toFixed(1)} -> ${t.toFixed(1)}`,
      new Error().stack);
  }
  lastRenderT = t;

  for (const u of state.units) {
    const snap = srcHidden(u) ? null : unitAt(u, t);
    if (!snap) {
      u.marker?.remove(); u.trail?.remove();
      u.marker = null; u.trail = null; u.iconKey = "";
      continue;
    }
    // trail: keyframe path up to t (recent window only), ending at the interpolated position
    const TRAIL_MAX_DAYS = 180;
    const pts = u.keyframes.filter((k) => k.d <= t && k.d >= t - TRAIL_MAX_DAYS).map((k) => k.pos);
    if (!snap.eliminated) pts.push(snap.pos);
    if (!u.trail) {
      u.trail = L.polyline(pts, { color: u.sideColor, weight: 2.5, opacity: 0.55, dashArray: "1 6" }).addTo(map);
    } else {
      u.trail.setLatLngs(pts);
    }

    const iconKey = `${snap.status}|${snap.eliminated}|${(unitEra(u) || {}).short || ""}`;
    if (!u.marker) {
      u.marker = L.marker(snap.pos, {
        icon: L.divIcon({ className: "unit-icon", html: unitIconHtml(u, snap), iconSize: [64, 40], iconAnchor: [32, 20] }),
        zIndexOffset: u.kind === "hq" ? 200 : 100,
      }).addTo(map).bindPopup(() => unitPopupHtml(u, unitAt(u, state.t)));
      u.iconKey = iconKey;
    } else {
      u.marker.setLatLng(snap.pos);
      if (u.iconKey !== iconKey) {
        u.marker.setIcon(L.divIcon({ className: "unit-icon", html: unitIconHtml(u, snap), iconSize: [64, 40], iconAnchor: [32, 20] }));
        u.iconKey = iconKey;
      }
    }
  }

  // command vectors: orders in effect (±3 days) draw as dashed arrows unit→target
  for (const l of state._vecLayers || []) l.remove();
  state._vecLayers = [];
  for (const c of state.commands || []) {
    if (!c.vector || Math.abs(c.d - t) > 3) continue;
    for (const rid of c.recipients || []) {
      const ru = state.units.find((x) => x.id === rid || x.id.endsWith(":" + rid));
      if (!ru || srcHidden(ru)) continue;
      const snap = unitAt(ru, t);
      if (!snap) continue;
      const line = L.polyline([snap.pos, c.vector.target], {
        color: "#7a5f9e", weight: 2, opacity: 0.8, dashArray: "6 6",
      }).addTo(map).bindTooltip(
        `⟶ ${c.issuer} 令 ${ru.shortName || ru.name} → ${c.vector.targetName}：${c.claim.slice(0, 40)}`);
      const tip = L.circleMarker(c.vector.target, {
        radius: 3.5, color: "#7a5f9e", weight: 2, fillColor: "#fff", fillOpacity: 1,
      }).addTo(map);
      state._vecLayers.push(line, tip);
    }
  }

  for (const pl of state.places || []) {
    let cur = null;
    if (!srcHidden(pl)) for (const c of pl.control) if (c.d <= t) cur = c;
    let side = cur ? cur.side : null;
    // 单侧记载偏差防线：一年无事实再确认的控制状态降级为"待考"
    const stale = cur && (t - cur.d > 365);
    if (stale) side = side + ":stale";
    if (side !== pl.curSide) {
      pl.marker?.remove(); pl.marker = null;
      if (side) {
        const baseSide = side.replace(":stale", "");
        const isStale = side.endsWith(":stale");
        const color = state.scenario.sides.find((s) => s.id === baseSide)?.color || "#666";
        pl.marker = L.circleMarker(pl.pos, {
          radius: 4.5, color: isStale ? color : "#fff", weight: 1.2,
          fillColor: color, fillOpacity: isStale ? 0.25 : 0.9, dashArray: isStale ? "2 3" : null,
        }).addTo(map).bindTooltip(pl.name).bindPopup(() => {
          const hist = pl.control.map((c) => {
            const d = typeof c.date === "string" ? c.date : `约${c.date.earliest}`;
            const sname = state.scenario.sides.find((s) => s.id === c.side)?.name.split("（")[0] || c.side;
            return `<span class="pop-note">${d} → ${sname}${c.note ? `：${c.note}` : ""}</span>`;
          }).join("<br>");
          const staleNote = side && side.endsWith(":stale")
            ? `<br><span class="pop-note">⚠ 距最近记载已超一年，控制状态待考（史料单侧记载偏差）</span>` : "";
          return `<h3>${pl.name} <span class="pop-note">占领点</span></h3>${hist}${staleNote}`;
        });
      }
      pl.curSide = side;
    }
  }

  for (const e of state.events) {
    const st = srcHidden(e) || t < e.startD ? "hidden" : t <= e.endD + 0.999 ? "active" : "past";
    if (st !== e.markerState) {
      e.marker?.remove(); e.marker = null;
      if (st !== "hidden") {
        const html = st === "active"
          ? `<div class="event-active">${EVENT_GLYPHS[e.type] || "•"}</div>`
          : `<div class="event-past"></div>`;
        const size = st === "active" ? 26 : 10;
        e.marker = L.marker(e.pos, {
          icon: L.divIcon({ className: "event-icon", html, iconSize: [size, size], iconAnchor: [size / 2, size / 2] }),
          zIndexOffset: st === "active" ? 300 : 0,
        }).addTo(map).bindTooltip(e.name).bindPopup(eventPopupHtml(e));
      }
      e.markerState = st;
    }
  }

  $("time-slider").value = t;
  $("date-display").textContent = fmtDate(t);
  const day = Math.floor(t);
  const t0 = Date.parse(state.scenario.period.start + "T00:00:00Z");
  if (state.scenario.subScenarios) {
    const active = state.scenario.subScenarios.filter(
      (s) => state.enabledSrcs.has(s.id) &&
        day >= parseDay(s.period.start, t0) && day <= parseDay(s.period.end, t0)
    );
    $("phase-display").textContent = active.length
      ? "进行中：" + active.map((s) => s.title).join("、") : "";
  } else {
    const phase = (state.scenario.phases || []).find(
      (p) => day >= parseDay(p.start, t0) && day <= parseDay(p.end, t0)
    );
    $("phase-display").textContent = phase ? phase.name : "";
  }

  for (const li of $("event-list").children) {
    const e = state.events.find((x) => x.id === li.dataset.id);
    li.classList.toggle("active-now", e && t >= e.startD && t <= e.endD + 0.999);
  }
}

/* ---------- event list & search ---------- */

function renderEventList() {
  const q = $("event-search").value.trim().toLowerCase();
  const ul = $("event-list");
  ul.innerHTML = "";
  const events = [...state.events].sort((a, b) => a.startD - b.startD);
  for (const e of events) {
    if (srcHidden(e)) continue;
    const hay = `${e.name} ${e.description || ""} ${e.result || ""} ${e.srcTitle || ""}`.toLowerCase();
    if (q && !hay.includes(q)) continue;
    const li = document.createElement("li");
    li.dataset.id = e.id;
    li.className = `importance-${e.importance || 2}`;
    const srcTag = e.srcTitle ? `<span class="ev-src">${e.srcTitle}</span> ` : "";
    li.innerHTML = `${EVENT_GLYPHS[e.type] || "•"} ${srcTag}${e.name}<span class="ev-date">${e.start}</span>` +
      (e.result && (e.importance || 2) <= 2 ? `<span class="ev-result">${e.result}</span>` : "");
    li.onclick = () => jumpToEvent(e);
    ul.appendChild(li);
  }
}

function jumpToEvent(e) {
  stopPlayback();
  state.t = Math.min(e.startD + 0.5, state.totalDays);
  render();
  map.setView(e.pos, Math.max(map.getZoom(), 9));
  e.marker?.openPopup();
}

/* ---------- playback ---------- */

function stopPlayback() {
  state.playing = false;
  if (state.timer) { clearInterval(state.timer); state.timer = null; }
  $("play-btn").textContent = "▶";
}

function startPlayback() {
  if (state.timer) return;  // never stack a second interval
  if (state.t >= state.totalDays) state.t = 0;
  state.playing = true;
  $("play-btn").textContent = "⏸";
  state.timer = setInterval(() => {
    state.t += Number($("speed-select").value) * 0.1;
    if (state.t >= state.totalDays) { state.t = state.totalDays; stopPlayback(); }
    render();
  }, 100);
}

$("play-btn").onclick = () => (state.playing ? stopPlayback() : startPlayback());
$("time-slider").oninput = (ev) => {
  stopPlayback();  // scrubbing while playing lets the timer yank the thumb back
  state.t = Number(ev.target.value);
  render();
};
$("event-search").oninput = renderEventList;

init();
