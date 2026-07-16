/* Warplay chronicle — the fact layer browsed by three dimensions:
   部队 (units, side→echelon tree), 人物 (people: tenures + every related
   entry), 命令 (orders grouped by issuer). Same data that drives the map. */

const SIDE_LABEL = { pla: "解放军", roc: "国民党军", usn: "美国海军", ijn: "日本海军" };
const SIDE_COLOR = { pla: "#C8362B", roc: "#2B5DA8", usn: "#2B5DA8", ijn: "#C8362B" };
const ECHELON_LABEL = { front: "战略集团", "army-group": "兵团级", corps: "军/纵队级", other: "机关及其他" };
const ECHELON_ORDER = ["front", "army-group", "corps", "other"];
const STATUS_LABEL = {
  corroborated: ["多源", "st-good"], resolved: ["已裁决", "st-good"],
  conflicted: ["冲突", "st-bad"], "single-source": ["单源", "st-dim"],
};
const KIND_META = {
  lifecycle: ["★", "建制"], commander: ["👤", "人事"], subordination: ["⛓", "隶属"],
  movement: ["→", "机动"], battle: ["⚔", "战斗"], attack: ["⚔", "战斗"],
  command: ["✉", "命令"], strength: ["▤", "实力"], oob: ["▤", "实力"],
  control: ["⚑", "控制"], formation: ["✚", "建制"], dissolution: ["✕", "建制"],
};
const LIFECYCLE_LABEL = {
  created: "组建/成立", destroyed: "被歼灭", disbanded: "撤销/解散", dissolved: "撤销/解散",
  "merged-into": "并入他部", "side-changed": "起义/投诚", renamed: "改称",
  "left-theater": "撤离战区（撤台）",
  "entered-theater": "进入战区", split: "分编", subordinated: "改隶",
};
const FILTERS = ["全部", "战斗", "机动", "命令", "建制", "人事", "隶属", "实力", "控制"];
const DIMS = [["unit", "部队"], ["person", "人物"], ["order", "命令"], ["graph", "指令链"], ["oob", "序列"]];

const state = {
  dim: "unit",
  units: null, people: null, ordersIdx: null, scenarios: null, graph: null, oobOpen: new Set(),
  current: null,           // detail payload of the open item
  currentKey: null,        // "unit:<id>" / "person:<name>" / "orders:<issuer>"
  filter: "全部",
  collapsed: new Set(),
};

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const sortKey = (d) => (d || "9999") + (d && d.length === 7 ? "-00" : "");
const range = (from, to) => `${from || "？"} ~ ${to || "…"}`;
const goto = (key) => { location.hash = encodeURIComponent(key); };

async function boot() {
  state.units = (await (await fetch("api/chronicle/units")).json()).units;
  renderTabs();
  renderList();
  $("unit-search").addEventListener("input", renderList);
  window.addEventListener("hashchange", openFromHash);
  openFromHash();
}

async function ensureIndex(dim) {
  if (dim === "person" && !state.people)
    state.people = (await (await fetch("api/chronicle/people")).json()).people;
  if (dim === "order" && !state.ordersIdx)
    state.ordersIdx = await (await fetch("api/chronicle/orders")).json();
  if (dim === "oob" && !state.scenarios)
    state.scenarios = await (await fetch("api/scenarios")).json();
  if (dim === "graph" && !state.graph)
    state.graph = await (await fetch("api/chronicle/graph")).json();
}

function renderTabs() {
  const box = $("dim-tabs");
  box.innerHTML = "";
  for (const [dim, label] of DIMS) {
    const b = document.createElement("button");
    b.className = "dim-tab" + (state.dim === dim ? " dim-on" : "");
    b.textContent = label;
    b.onclick = async () => {
      state.dim = dim;
      await ensureIndex(dim);
      renderTabs();
      renderList();
    };
    box.appendChild(b);
  }
}

/* ---------------- sidebar lists ---------------- */

function listItem(html, key, color) {
  const li = document.createElement("li");
  li.className = "unit-row" + (state.currentKey === key ? " active-now" : "");
  if (color) li.style.borderLeftColor = color;
  li.innerHTML = html;
  li.onclick = () => goto(key);
  return li;
}

function groupHead(list, gid, label, color) {
  const h = document.createElement("li");
  h.className = "side-head";
  const closed = state.collapsed.has(gid);
  h.innerHTML = `<span class="tree-caret">${closed ? "▸" : "▾"}</span>${esc(label)}`;
  if (color) h.style.color = color;
  h.onclick = () => {
    state.collapsed.has(gid) ? state.collapsed.delete(gid) : state.collapsed.add(gid);
    renderList();
  };
  list.appendChild(h);
  return !closed;
}

function renderList() {
  const q = $("unit-search").value.trim().toLowerCase();
  const list = $("unit-list");
  list.innerHTML = "";

  if (state.dim === "unit") {
    const bySide = new Map();
    for (const u of state.units) {
      if (q && !u.name.toLowerCase().includes(q)) continue;
      if (!bySide.has(u.side)) bySide.set(u.side, []);
      bySide.get(u.side).push(u);
    }
    for (const [side, us] of bySide) {
      if (!groupHead(list, "side:" + side, `${SIDE_LABEL[side] || side}（${us.length}）`, SIDE_COLOR[side])) continue;
      for (const ech of ECHELON_ORDER) {
        const es = us.filter((u) => u.echelon === ech);
        if (!es.length) continue;
        const gid = `ech:${side}:${ech}`;
        const h = document.createElement("li");
        h.className = "ech-head";
        const closed = state.collapsed.has(gid);
        h.innerHTML = `<span class="tree-caret">${closed ? "▸" : "▾"}</span>${ECHELON_LABEL[ech]}（${es.length}）`;
        h.onclick = () => {
          closed ? state.collapsed.delete(gid) : state.collapsed.add(gid);
          renderList();
        };
        list.appendChild(h);
        if (closed) continue;
        for (const u of es) {
          list.appendChild(listItem(
            `${esc(u.name)}<span class="ev-date">${u.factCount} 条</span>` +
            (u.span ? `<span class="ev-result">${u.span.from} ~ ${u.span.to}</span>` : ""),
            "unit:" + u.id, SIDE_COLOR[u.side]));
        }
      }
    }
  } else if (state.dim === "person") {
    for (const p of state.people || []) {
      if (q && !p.name.toLowerCase().includes(q)) continue;
      const side = p.sides[0];
      list.appendChild(listItem(
        `${esc(p.name)}<span class="ev-date">${p.factCount} 条</span>` +
        `<span class="ev-result">${p.sides.map((s) => SIDE_LABEL[s] || s).join("/") || "—"}` +
        (p.tenureCount ? ` · 任职 ${p.tenureCount}` : "") + `</span>`,
        "person:" + p.name, SIDE_COLOR[side] || "#7a5f9e"));
    }
  } else if (state.dim === "oob") {
    const h = document.createElement("li");
    h.className = "side-head";
    h.textContent = "选择日期查看当日战斗序列";
    list.appendChild(h);
    for (const s of state.scenarios || []) {
      if (q && !s.title.toLowerCase().includes(q)) continue;
      for (const [label, d] of [["开始", s.period.start], ["结束", s.period.end]]) {
        list.appendChild(listItem(
          `${esc(s.title)} ${label}<span class="ev-date">${d}</span>`,
          "oob:" + d, "#5a8a5a"));
      }
    }
  } else if (state.dim === "graph") {
    const nodes = state.graph?.nodes || [];
    const issuers = nodes.filter((n) => (n.out || 0) > 0);
    const units = nodes.filter((n) => n.kind === "unit" && (n.in || 0) > 0);
    if (groupHead(list, "g:issuers", `发电者（${issuers.length}）`, "#7a5f9e")) {
      for (const n of issuers) {
        if (q && !n.name.toLowerCase().includes(q)) continue;
        list.appendChild(listItem(
          `${esc(n.name)}<span class="ev-date">发 ${n.out}${n.in ? ` · 收 ${n.in}` : ""}</span>`,
          "graph:" + n.id, "#7a5f9e"));
      }
    }
    if (groupHead(list, "g:units", `收电部队（${units.length}）`, "#5a8a5a")) {
      for (const n of units) {
        if (q && !n.name.toLowerCase().includes(q)) continue;
        list.appendChild(listItem(
          `${esc(n.name)}<span class="ev-date">收 ${n.in}</span>`,
          "graph:" + n.id, SIDE_COLOR[n.sides[0]] || "#5a8a5a"));
      }
    }
  } else {
    const all = (state.ordersIdx?.issuers || []);
    const total = all.reduce((s, i) => s + i.count, 0);
    list.appendChild(listItem(`全部命令<span class="ev-date">${total} 道</span>`, "orders:*", "#7a5f9e"));
    for (const i of all) {
      if (q && !i.name.toLowerCase().includes(q)) continue;
      list.appendChild(listItem(
        `${esc(i.name)}<span class="ev-date">${i.count} 道</span>`,
        "orders:" + i.name, "#7a5f9e"));
    }
  }
}

/* ---------------- routing ---------------- */

async function openFromHash() {
  const key = decodeURIComponent(location.hash.slice(1));
  if (!key || key === state.currentKey) return;
  const [kind, ...rest] = key.includes(":") ? key.split(":") : ["unit", key];
  const arg = rest.join(":");
  if (kind === "unit") {
    const res = await fetch(`api/chronicle/units/${encodeURIComponent(arg)}`);
    if (!res.ok) return;
    state.current = await res.json();
  } else if (kind === "person") {
    await ensureIndex("person");
    const res = await fetch(`api/chronicle/people/${encodeURIComponent(arg)}`);
    if (!res.ok) return;
    state.current = await res.json();
  } else if (kind === "orders") {
    await ensureIndex("order");
    state.current = { issuer: arg };
  } else if (kind === "oob") {
    await ensureIndex("oob");
    const res = await fetch(`api/chronicle/oob?date=${encodeURIComponent(arg)}`);
    if (!res.ok) return;
    state.current = await res.json();
  } else if (kind === "graph") {
    await ensureIndex("graph");
    state.current = { nodeId: arg };
  } else return;
  state.currentKey = `${kind}:${arg}`;
  state.dim = { orders: "order" }[kind] || kind;
  state.filter = "全部";
  await ensureIndex(state.dim);
  renderTabs();
  renderList();
  ({ unit: renderUnit, person: renderPerson, orders: renderOrders, oob: renderOOB, graph: renderGraph })[kind]();
  $("chron-wrap").scrollTop = 0;
}

/* ---------------- shared rendering ---------------- */

function viewShell() {
  $("chron-empty").hidden = true;
  $("chron-view").hidden = false;
  $("chron-graph").hidden = true;
  $("chron-graph").innerHTML = "";
}

function renderFilterChips(onpick) {
  const fbox = $("chron-filters");
  fbox.innerHTML = "";
  for (const f of FILTERS) {
    const b = document.createElement("button");
    b.className = "lens-btn" + (state.filter === f ? " lens-on" : "");
    b.textContent = f;
    b.onclick = () => { state.filter = f; onpick(); };
    fbox.appendChild(b);
  }
}

function factHtml(f, unitBadge) {
  const place = f.place && f.place.name ? `<span class="tl-place">📍${esc(f.place.name)}</span>` : "";
  let head = "";
  if (f.type === "command" && (f.issuer || f.recipients)) {
    head = `<div class="tl-cmdline">${esc(f.issuer || "？")} → ${esc((f.recipients || []).join("、") || "？")}` +
      (f.docTitle ? ` <i>《${esc(f.docTitle)}》</i>` : "") + `</div>`;
  }
  const docs = [...new Set((f.sources || []).map((s) => s.doc))];
  const st = STATUS_LABEL[f.status];
  let conflict = "";
  if (f.conflict && f.status === "conflicted") {
    conflict = `<div class="tl-conflict">` +
      f.conflict.claims.map((c) => `<div>▸ <span class="ev-src">${esc(c.doc)}</span> ${esc(c.claim)}</div>`).join("") +
      `</div>`;
  }
  const badge = unitBadge
    ? `<a class="unit-badge" href="#${encodeURIComponent("unit:" + f.unitId)}">${esc(unitBadge)}</a>` : "";
  return head + `<div class="tl-claim">${esc(f.claim)}</div>` + conflict +
    `<div class="tl-foot">${badge}${place}` +
    docs.map((d) => `<span class="ev-src">${esc(d)}</span>`).join(" ") +
    (st ? `<span class="st-badge ${st[1]}">${st[0]}</span>` : "") + `</div>`;
}

function renderItems(items, withUnitBadge) {
  const ol = $("chron-timeline");
  ol.innerHTML = "";
  let year = null, shown = 0;
  for (const it of items) {
    const [icon, group] = KIND_META[it.kind] || ["·", it.kind];
    if (state.filter !== "全部" && group !== state.filter) continue;
    const y = (it.date || "").slice(0, 4);
    if (y && y !== year) {
      year = y;
      const h = document.createElement("li");
      h.className = "tl-year";
      h.textContent = y + " 年";
      ol.appendChild(h);
    }
    const li = document.createElement("li");
    li.className = "tl-item tl-" + it.kind + (it.major ? " tl-major" : "");
    li.innerHTML = `<span class="tl-icon">${icon}</span><span class="tl-date">${it.date || "日期不详"}</span>` +
      `<div class="tl-body">` +
      (it.fact ? factHtml(it.fact, withUnitBadge ? it.fact.unitName : null)
               : `<div class="tl-claim"><b>${esc(it.title)}</b></div>` +
                 (it.body ? `<div class="tl-foot">${it.bodyHtml || esc(it.body)}</div>` : "")) +
      `</div>`;
    ol.appendChild(li);
    shown++;
  }
  if (!shown) {
    const li = document.createElement("li");
    li.className = "tl-year";
    li.textContent = "（该类别下无记录）";
    ol.appendChild(li);
  }
}

/* ---------------- unit view ---------------- */

function renderUnit() {
  const u = state.current;
  viewShell();
  const color = SIDE_COLOR[u.side] || "#666";
  $("chron-name").textContent = u.name;
  $("chron-name").style.color = color;
  $("chron-meta").innerHTML =
    `<span class="chron-badge" style="background:${color}">${esc(SIDE_LABEL[u.side] || u.side)}</span>` +
    `<span class="chron-badge dim">${esc(ECHELON_LABEL[u.echelon] || u.echelon)}</span>` +
    `<span class="chron-badge dim">${u.facts.length} 条史实</span>` +
    `<a class="unit-badge" href="#${encodeURIComponent("graph:u:" + u.id)}">指令链 ▸</a>`;
  const aliases = u.names.filter((n) => n !== u.name);
  $("chron-aliases").textContent = aliases.length ? "别称：" + aliases.join(" / ") : "";

  $("chron-panels").hidden = false;
  $("panel-sub").querySelector("h3").textContent = "隶属沿革";
  $("sub-table").innerHTML = u.subordination.length
    ? u.subordination.map((s) =>
        `<tr><td><a href="#${encodeURIComponent("unit:" + (s.parent || ""))}">${esc(s.parentName)}</a></td>` +
        `<td class="tbl-date">${s.from || s.to ? range(s.from, s.to) : ""}</td></tr>`
      ).join("")
    : `<tr><td class="tbl-none">（无记录）</td></tr>`;
  $("panel-cmd").querySelector("h3").textContent = "指挥序列";
  $("cmd-table").innerHTML = u.commanders.length
    ? u.commanders.map((c) =>
        `<tr><td><a href="#${encodeURIComponent("person:" + c.name)}"><b>${esc(c.name)}</b></a> ` +
        `<span class="tbl-role">${esc(c.role || "")}</span></td>` +
        `<td class="tbl-date">${range(c.from, c.to)}</td></tr>`
      ).join("")
    : `<tr><td class="tbl-none">（无记录）</td></tr>`;

  renderFilterChips(renderUnit);
  const items = [];
  for (const lc of u.lifecycle) {
    items.push({
      date: lc.date, kind: "lifecycle", major: true,
      title: LIFECYCLE_LABEL[lc.event] || lc.event,
      body: [lc.place, lc.to && "→ " + lc.to, lc.note].filter(Boolean).join(" · "),
    });
  }
  for (const c of u.commanders) {
    if (!c.from) continue;
    items.push({
      date: c.from, kind: "commander",
      title: `${c.name} 就任${c.role || "指挥员"}`,
      body: `任期 ${range(c.from, c.to)}`,
      bodyHtml: `<a class="unit-badge" href="#${encodeURIComponent("person:" + c.name)}">${esc(c.name)}</a>任期 ${range(c.from, c.to)}`,
    });
  }
  for (const s of u.subordination) {
    if (!s.from) continue;
    items.push({
      date: s.from, kind: "subordination",
      title: `划归 ${s.parentName} 指挥`,
      body: `隶属期 ${range(s.from, s.to)}`,
    });
  }
  for (const f of u.facts) items.push({ date: f.date.earliest, kind: f.type, fact: f });
  items.sort((a, b) => sortKey(a.date).localeCompare(sortKey(b.date)));
  renderItems(items, false);
}

/* ---------------- person view ---------------- */

function renderPerson() {
  const p = state.current;
  viewShell();
  const color = SIDE_COLOR[p.sides[0]] || "#7a5f9e";
  $("chron-name").textContent = p.name;
  $("chron-name").style.color = color;
  $("chron-meta").innerHTML =
    p.sides.map((s) => `<span class="chron-badge" style="background:${SIDE_COLOR[s] || '#666'}">${esc(SIDE_LABEL[s] || s)}</span>`).join("") +
    `<span class="chron-badge dim">任职 ${p.tenures.length + (p.positions || []).length}</span>` +
    `<span class="chron-badge dim">${p.facts.length} 条相关史实</span>` +
    `<a class="unit-badge" href="#${encodeURIComponent("graph:p:" + p.name)}">指令链 ▸</a>`;
  $("chron-aliases").textContent = "";

  $("chron-panels").hidden = false;
  $("panel-sub").querySelector("h3").textContent = "任职沿革";
  const posRows = (p.positions || []).map((t) =>
    `<tr><td>${esc(t.title)} <span class="src-tag">维基百科</span></td>` +
    `<td class="tbl-date">${range(t.from, t.to)}</td></tr>`);
  const tenRows = p.tenures.map((t) =>
    `<tr><td><a href="#${encodeURIComponent("unit:" + t.unitId)}">${esc(t.unitName)}</a> ` +
    `<span class="tbl-role">${esc(t.role || "")}</span></td>` +
    `<td class="tbl-date">${range(t.from, t.to)}</td></tr>`);
  const disclaimer = posRows.length || tenRows.length
    ? `<tr><td class="tbl-none" colspan="2">（任职数据仅来自参考文献与公开资料，会有缺漏）</td></tr>`
    : `<tr><td class="tbl-none">（注册表无任职记录，条目来自署名与正文提及）</td></tr>`;
  $("sub-table").innerHTML = posRows.join("") + tenRows.join("") + disclaimer;
  $("panel-cmd").querySelector("h3").textContent = "相关条目构成";
  const byKind = {};
  for (const f of p.facts) byKind[(KIND_META[f.type] || ["·", f.type])[1]] = (byKind[(KIND_META[f.type] || ["·", f.type])[1]] || 0) + 1;
  $("cmd-table").innerHTML = Object.entries(byKind).sort((a, b) => b[1] - a[1])
    .map(([k, v]) => `<tr><td>${esc(k)}</td><td class="tbl-date">${v} 条</td></tr>`).join("") ||
    `<tr><td class="tbl-none">（无）</td></tr>`;

  renderFilterChips(renderPerson);
  const items = [];
  for (const t of p.positions || []) {
    items.push({
      date: t.from, kind: "commander", major: true,
      title: `就任 ${t.title}`,
      body: `任期 ${range(t.from, t.to)} · 维基百科`,
    });
  }
  for (const t of p.tenures) {
    if (!t.from) continue;
    items.push({
      date: t.from, kind: "commander", major: true,
      title: `就任 ${t.unitName} ${t.role || ""}`,
      body: `任期 ${range(t.from, t.to)}` + (t.note ? ` · ${t.note}` : ""),
      bodyHtml: `<a class="unit-badge" href="#${encodeURIComponent("unit:" + t.unitId)}">${esc(t.unitName)}</a>任期 ${range(t.from, t.to)}` + (t.note ? ` · ${esc(t.note)}` : ""),
    });
  }
  for (const f of p.facts) items.push({ date: f.date.earliest, kind: f.type, fact: f });
  items.sort((a, b) => sortKey(a.date).localeCompare(sortKey(b.date)));
  renderItems(items, true);
}

/* ---------------- command-graph view ---------------- */

function graphOrdersFor(id) {
  const isPerson = id.startsWith("p:");
  const name = id.slice(2);
  const inbound = [], outbound = [];
  for (const o of state.graph.orders) {
    const isIssuer = (o.issuerNodes || []).includes(id) || (isPerson && (o.persons || []).includes(name));
    if (isIssuer) outbound.push(o);
    const hit = (o.recipients || []).some((r) =>
      (r.nodes || []).includes(id) ||
      (isPerson && (r.persons ? r.persons.includes(name) : r.name === name)));
    if (hit && !isIssuer) inbound.push(o);
  }
  return { inbound, outbound };
}

/* incremental force-directed point cloud (obsidian-style).
   Cycles are safe: nodes dedup by id, so 毛泽东→朱德→毛泽东 renders as a
   bidirectional edge pair instead of growing the tree forever. */
const GV = { nodes: new Map(), edges: new Map(), focus: null, W: 860, H: 480 };

function gvCounterparties(id) {
  const { inbound, outbound } = graphOrdersFor(id);
  const m = new Map();
  const bump = (k, dir) => {
    if (!k || k === id) return;
    const e = m.get(k) || { in: 0, out: 0 };
    e[dir]++; m.set(k, e);
  };
  for (const o of inbound) for (const inid of o.issuerNodes || []) bump(inid, "in");
  for (const o of outbound)
    for (const r of o.recipients || []) {
      const ns = r.nodes || [];
      bump(ns[ns.length - 1], "out");
    }
  return m;
}

function gvAddNode(id, x, y) {
  if (GV.nodes.has(id)) return GV.nodes.get(id);
  const meta = state.graph.nodes.find((n) => n.id === id) ||
    { id, name: id.slice(2), kind: "org", sides: [] };
  const n = { id, name: meta.name, kind: meta.kind, unitId: meta.unitId,
    color: meta.kind === "unit" ? (SIDE_COLOR[meta.sides[0]] || "#5a8a5a") : "#7a5f9e",
    deg: (meta.in || 0) + (meta.out || 0), x, y, expanded: false };
  GV.nodes.set(id, n);
  return n;
}

function gvExpand(id) {
  const n = GV.nodes.get(id);
  if (!n || n.expanded) return false;
  n.expanded = true;
  const cps = [...gvCounterparties(id).entries()]
    .sort((a, b) => (b[1].in + b[1].out) - (a[1].in + a[1].out)).slice(0, 12);
  cps.forEach(([cid, cnt], i) => {
    const ang = (i / Math.max(cps.length, 1)) * Math.PI * 2;
    gvAddNode(cid, n.x + Math.cos(ang) * 95 + (i % 3) * 7, n.y + Math.sin(ang) * 95);
    const [a, b] = id < cid ? [id, cid] : [cid, id];
    const e = GV.edges.get(a + "|" + b) || { a, b, ab: 0, ba: 0 };
    if (a === id) { e.ab += cnt.out; e.ba += cnt.in; } else { e.ab += cnt.in; e.ba += cnt.out; }
    GV.edges.set(a + "|" + b, e);
  });
  return true;
}

function gvSim(iter = 220) {
  const ns = [...GV.nodes.values()];
  const { W, H } = GV;
  for (let t = 0; t < iter; t++) {
    const cool = 1 - t / iter;
    for (const a of ns) { a.fx = (W / 2 - a.x) * 0.003; a.fy = (H / 2 - a.y) * 0.003; }
    for (let i = 0; i < ns.length; i++)
      for (let j = i + 1; j < ns.length; j++) {
        const a = ns[i], b = ns[j];
        const dx = a.x - b.x, dy = a.y - b.y;
        const d2 = dx * dx + dy * dy || 1, d = Math.sqrt(d2);
        const f = 4200 / d2;
        a.fx += dx / d * f; a.fy += dy / d * f;
        b.fx -= dx / d * f; b.fy -= dy / d * f;
      }
    for (const e of GV.edges.values()) {
      const a = GV.nodes.get(e.a), b = GV.nodes.get(e.b);
      const dx = b.x - a.x, dy = b.y - a.y;
      const d = Math.sqrt(dx * dx + dy * dy) || 1;
      const f = (d - 150) * 0.02;
      a.fx += dx / d * f; a.fy += dy / d * f;
      b.fx -= dx / d * f; b.fy -= dy / d * f;
    }
    for (const a of ns) {
      a.x += Math.max(-9, Math.min(9, a.fx)) * cool * 4;
      a.y += Math.max(-9, Math.min(9, a.fy)) * cool * 4;
      a.x = Math.max(64, Math.min(W - 64, a.x));
      a.y = Math.max(30, Math.min(H - 34, a.y));
    }
  }
}

function gvRender() {
  const { W, H } = GV;
  let svg = `<defs><marker id="gv-arr" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="4.5" markerHeight="4.5" orient="auto"><path d="M0,0L8,4L0,8z" fill="#cfc8b6"/></marker></defs>`;
  const rOf = (n) => 4.5 + Math.min(n.deg, 60) * 0.09;
  const dirPath = (a, b, cnt, bend) => {
    const dx = b.x - a.x, dy = b.y - a.y, d = Math.sqrt(dx * dx + dy * dy) || 1;
    const x1 = a.x + dx / d * rOf(a), y1 = a.y + dy / d * rOf(a);
    const x2 = b.x - dx / d * (rOf(b) + 4), y2 = b.y - dy / d * (rOf(b) + 4);
    const mx = (x1 + x2) / 2 - dy / d * bend, my = (y1 + y2) / 2 + dx / d * bend;
    const w = Math.min(0.6 + cnt * 0.22, 2.6);
    return `<path d="M${x1},${y1} Q${mx},${my} ${x2},${y2}" fill="none" stroke="#ddd6c4" stroke-width="${w}" opacity="0.85" marker-end="url(#gv-arr)"/>`;
  };
  for (const e of GV.edges.values()) {
    const a = GV.nodes.get(e.a), b = GV.nodes.get(e.b);
    const bend = e.ab && e.ba ? 10 : 0;  // 环（互发）分成两条弧
    if (e.ab) svg += dirPath(a, b, e.ab, bend);
    if (e.ba) svg += dirPath(b, a, e.ba, bend);
  }
  for (const n of GV.nodes.values()) {
    const r = rOf(n);
    const focus = n.id === GV.focus;
    svg += `<g class="gv-node" data-id="${esc(n.id)}">` +
      `<circle cx="${n.x}" cy="${n.y}" r="${r + 7}" fill="transparent"/>` +
      (focus ? `<circle cx="${n.x}" cy="${n.y}" r="${r + 3.5}" fill="none" stroke="${n.color}" stroke-width="1" opacity="0.45"/>` : "") +
      `<circle cx="${n.x}" cy="${n.y}" r="${r}" fill="${n.expanded ? n.color : "#fff"}" fill-opacity="${n.expanded ? 0.85 : 1}" stroke="${n.color}" stroke-width="1.4"/>` +
      `<text class="gv-label" data-id="${esc(n.id)}" x="${n.x}" y="${n.y + r + 11}" text-anchor="middle"` +
      `${focus ? ' font-weight="600"' : ""} fill="${focus ? n.color : "#6b675d"}">${esc(n.name.slice(0, 10))}</text></g>`;
  }
  const box = $("chron-graph");
  box.innerHTML =
    `<svg viewBox="0 0 ${W} ${H}" xmlns="http://www.w3.org/2000/svg">${svg}</svg>` +
    `<div class="gv-hint">点圆点展开上下游 · 点名称切换焦点 · 实心 = 已展开 · 箭头 = 电文方向</div>`;
  box.hidden = false;
  box.querySelectorAll(".gv-node circle").forEach((c) => {
    c.style.cursor = "pointer";
    c.addEventListener("click", () => {
      const id = c.parentNode.dataset.id;
      if (gvExpand(id)) { gvSim(120); gvRender(); }
    });
  });
  box.querySelectorAll(".gv-label").forEach((t) => {
    t.style.cursor = "pointer";
    t.addEventListener("click", () => goto("graph:" + t.dataset.id));
  });
}

function renderGraph() {
  const g = state.graph;
  const nid = state.current.nodeId;
  let node = g.nodes.find((n) => n.id === nid);
  if (!node) {
    viewShell();
    $("chron-name").textContent = nid.slice(2) || nid;
    $("chron-name").style.color = "#8a877f";
    $("chron-meta").innerHTML = `<span class="chron-badge dim">指令链中无此节点</span>`;
    $("chron-aliases").textContent = "该部队/人物在现有命令事实中没有指令往来记录。";
    $("chron-panels").hidden = true;
    $("chron-filters").innerHTML = "";
    $("chron-timeline").innerHTML = "";
    return;
  }
  viewShell();
  const color = node.kind === "unit" ? (SIDE_COLOR[node.sides[0]] || "#5a8a5a") : "#7a5f9e";
  $("chron-name").textContent = node.name;
  $("chron-name").style.color = color;
  const { inbound, outbound } = graphOrdersFor(node.id);
  const crossLink = node.kind === "unit"
    ? `<a class="unit-badge" href="#${encodeURIComponent("unit:" + node.unitId)}">部队页 ▸</a>`
    : node.kind === "person"
      ? `<a class="unit-badge" href="#${encodeURIComponent("person:" + node.name)}">人物页 ▸</a>` : "";
  $("chron-meta").innerHTML =
    `<span class="chron-badge dim">收电 ${inbound.length}</span>` +
    `<span class="chron-badge dim">发电 ${outbound.length}</span>` + crossLink;
  $("chron-aliases").textContent =
    "连线粗细 = 指令往来数量；点击节点跳转。承转与依令行动为推断关联（时间窗 + 共享地名），均有标注。";

  GV.nodes.clear();
  GV.edges.clear();
  GV.focus = node.id;
  gvAddNode(node.id, GV.W / 2, GV.H / 2);
  gvExpand(node.id);
  gvSim();
  gvRender();

  // unified stream: 电文 (收左/发右) + 承转 + 行动 interleaved on one time
  // axis, with a filter — instead of three separate modules
  $("chron-panels").hidden = true;
  const fids = new Set([...inbound, ...outbound].map((o) => o.fid));
  const byFid = new Map(g.orders.map((o) => [o.fid, o]));
  const relays = g.relays.filter((r) =>
    fids.has(r.upFid) || fids.has(r.downFid) ||
    (node.kind === "person" && r.via.includes(node.name)));
  const pursuant = g.pursuant.filter((p) =>
    fids.has(p.orderFid) || (node.kind === "unit" && p.unitId === node.unitId));

  const rows = [
    ...inbound.map((o) => ({ t: o.date, kind: "tg", dir: "recv", o })),
    ...outbound.map((o) => ({ t: o.date, kind: "tg", dir: "sent", o })),
    ...relays.map((r) => ({ t: byFid.get(r.downFid).date, kind: "relay", r })),
    ...pursuant.map((p) => ({ t: p.date, kind: "act", p })),
  ].sort((a, b) => sortKey(a.t).localeCompare(sortKey(b.t)));

  const G_FILTERS = [["全部", null], [`电文 ${inbound.length + outbound.length}`, "tg"],
                     [`承转 ${relays.length}`, "relay"], [`行动 ${pursuant.length}`, "act"]];
  if (!state.gfilter) state.gfilter = null;
  const fbox = $("chron-filters");
  fbox.innerHTML = "";
  for (const [label, key] of G_FILTERS) {
    const b = document.createElement("button");
    b.className = "lens-btn" + (state.gfilter === key ? " lens-on" : "");
    b.textContent = label;
    b.onclick = () => { state.gfilter = key; renderGraphStream(rows); };
    fbox.appendChild(b);
  }
  state._gRowsByFid = byFid;
  renderGraphStream(rows);
}

function renderGraphStream(rows, byFidOpt) {
  const byFid = byFidOpt || state._gRowsByFid;
  const shown = rows.filter((x) => !state.gfilter || x.kind === state.gfilter);
  const ol = $("chron-timeline");
  ol.innerHTML = shown.length
    ? `<li class="gtl-head"><span>◂ 收电</span><span>点击电文卡片展开原文与出处 · 承转/行动为推断关联</span><span>发电 ▸</span></li>`
    : `<li class="tl-year">（无记录）</li>`;
  let year = null;
  const tgCard = (o, dir) => {
    const who = dir === "recv"
      ? esc(o.issuer)
      : `致 ${esc((o.recipients || []).map((r) => r.name).join("、") || "—")}`;
    const srcs = (o.sources || []).map((s) => `${s.doc}${s.page ? ` p${s.page}` : ""}`).join("；");
    return `<li class="gtl-row ${dir}"><div class="gtl-card gtl-tg">` +
      `<span class="gtl-date">${o.date}</span> <b>${who}</b>` +
      (o.title ? `<span class="gtl-title">《${esc(o.title)}》</span>` : "") +
      `<div class="tl-foot gtl-brief">${esc(o.claim.slice(0, 72))}${o.claim.length > 72 ? "…" : ""}</div>` +
      `<div class="gtl-full" hidden>` +
      (o.title ? `<div class="gtl-doc">《${esc(o.title)}》</div>` : "") +
      `<div class="gtl-text">${esc(o.claim)}</div>` +
      (srcs ? `<div class="gtl-src">出处：${esc(srcs)}（考证摘录，非扫描原件）</div>` : "") +
      `</div></div></li>`;
  };
  for (const x of shown) {
    const y = (x.t || "").slice(0, 4);
    if (y && y !== year) {
      year = y;
      ol.insertAdjacentHTML("beforeend", `<li class="tl-year">${y} 年</li>`);
    }
    if (x.kind === "tg") {
      ol.insertAdjacentHTML("beforeend", tgCard(x.o, x.dir));
    } else if (x.kind === "relay") {
      const up = byFid.get(x.r.upFid), dn = byFid.get(x.r.downFid);
      ol.insertAdjacentHTML("beforeend",
        `<li class="gtl-mid"><div class="gtl-card">` +
        `<span class="gtl-tag">承转 · 推断</span><span class="gtl-date">${dn.date}</span>` +
        `${esc(up.issuer)}电（${up.date}）⇒ +${x.r.lagDays}天 经 ${esc(x.r.via)} 下达 · 涉 ${esc(x.r.places.join("、"))}` +
        `<div class="tl-foot">${esc(dn.claim.slice(0, 80))}</div></div></li>`);
    } else {
      const o = byFid.get(x.p.orderFid);
      ol.insertAdjacentHTML("beforeend",
        `<li class="gtl-mid act"><div class="gtl-card">` +
        `<span class="gtl-tag">依电行动 · 地名吻合</span><span class="gtl-date">${x.p.date}</span>` +
        `${esc(o.issuer)}电（${o.date}）⇒ +${x.p.lagDays}天 行动@${esc(x.p.place)}` +
        `<div class="tl-foot">${esc(x.p.action)}</div></div></li>`);
    }
  }
  ol.querySelectorAll(".gtl-tg").forEach((card) => {
    card.addEventListener("click", () => {
      const full = card.querySelector(".gtl-full"), brief = card.querySelector(".gtl-brief");
      full.hidden = !full.hidden;
      brief.hidden = !full.hidden;
    });
  });
}

/* ---------------- orders view ---------------- */

function renderOrders() {
  const issuer = state.current.issuer;
  viewShell();
  const all = state.ordersIdx.orders;
  const mine = issuer === "*" ? all : all.filter((o) => (o.issuer || "（不详）") === issuer);
  $("chron-name").textContent = issuer === "*" ? "全部命令" : issuer;
  $("chron-name").style.color = "#7a5f9e";
  $("chron-meta").innerHTML = `<span class="chron-badge" style="background:#7a5f9e">命令</span>` +
    `<span class="chron-badge dim">${mine.length} 道</span>`;
  $("chron-aliases").textContent = issuer === "*"
    ? "全库命令流，按时间排列；点收令部队徽章跳转其编年史" : "";
  $("chron-panels").hidden = true;
  $("chron-filters").innerHTML = "";

  const items = mine.map((o) => ({
    date: o.date, kind: "command",
    fact: { type: "command", claim: o.claim, issuer: o.issuer, recipients: o.recipients,
            docTitle: o.docTitle, unitId: o.unitId, unitName: o.unitName, sources: [] },
  }));
  renderItems(items, true);
}

/* ---------------- order-of-battle tree ---------------- */

function oobNodeHtml(n, depth) {
  const open = (depth < 2) !== state.oobOpen.has(n.id);  // toggled set flips the default
  const caret = n.children.length
    ? `<span class="oob-caret" data-id="${esc(n.id)}">${open ? "▾" : "▸"}</span>`
    : `<span class="oob-caret oob-leaf">·</span>`;
  const cmd = n.commander ? `<span class="oob-cmd">${esc(n.commander.name)}${n.commander.role ? " " + esc(n.commander.role) : ""}</span>` : "";
  const ech = n.echelon ? `<span class="oob-ech">${esc(ECHELON_LABEL[n.echelon] || n.echelon)}</span>` : "";
  let html = `<li>${caret}<a href="#${encodeURIComponent("unit:" + n.id)}">${esc(n.name)}</a>${ech}${cmd}`;
  if (n.children.length && open) {
    html += `<ul class="oob-branch">` + n.children.map((c) => oobNodeHtml(c, depth + 1)).join("") + `</ul>`;
  } else if (n.children.length) {
    html += `<span class="oob-count">${n.children.length} 部</span>`;
  }
  return html + `</li>`;
}

function renderOOB() {
  const r = state.current;
  viewShell();
  $("chron-name").textContent = "战斗序列 · " + r.date;
  $("chron-name").style.color = "#5a8a5a";
  $("chron-meta").innerHTML =
    `<input id="oob-date" type="date" value="${esc(r.date)}">` +
    `<span class="chron-badge dim">${r.unitCount} 个在编单位</span>`;
  $("chron-aliases").textContent = "隶属关系带起止日期——拖动日期看编制随战争重组。点部队名进入其编年史。";
  $("chron-panels").hidden = true;
  $("chron-filters").innerHTML = "";

  const ol = $("chron-timeline");
  const sideOrder = Object.keys(r.sides).sort((a, b) =>
    ({ pla: 0, roc: 1 }[a] ?? 9) - ({ pla: 0, roc: 1 }[b] ?? 9));
  ol.innerHTML = `<div id="oob-cols">` + sideOrder.map((side) => {
    const color = SIDE_COLOR[side] || "#666";
    return `<div class="oob-col"><h3 style="color:${color}">${esc(SIDE_LABEL[side] || side)}</h3>` +
      `<ul class="oob-tree">` + r.sides[side].map((n) => oobNodeHtml(n, 0)).join("") + `</ul></div>`;
  }).join("") + `</div>`;

  $("oob-date").onchange = (e) => { if (e.target.value) goto("oob:" + e.target.value); };
  ol.querySelectorAll(".oob-caret:not(.oob-leaf)").forEach((el) => {
    el.onclick = () => {
      const id = el.dataset.id;
      state.oobOpen.has(id) ? state.oobOpen.delete(id) : state.oobOpen.add(id);
      renderOOB();
    };
  });
}

boot();
