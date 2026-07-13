/* Warplay chronicle — per-unit timeline over the fact layer.
   Same data that drives the map, viewed as a unit's life story:
   subordination, commanders, orders, battles, formation changes. */

const SIDE_LABEL = { pla: "解放军", roc: "国民党军", usn: "美国海军", ijn: "日本海军" };
const SIDE_COLOR = { pla: "#C8362B", roc: "#2B5DA8", usn: "#2B5DA8", ijn: "#C8362B" };
const ECHELON_LABEL = { front: "战略集团", "army-group": "兵团级", corps: "军/纵队级", other: "其他" };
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
  "entered-theater": "进入战区", split: "分编", subordinated: "改隶",
};
const FILTERS = ["全部", "战斗", "机动", "命令", "建制", "人事", "隶属", "实力", "控制"];

const state = { index: [], filter: "全部", unit: null };

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

// fuzzy dates ("1948-06") sort alongside full ones
const sortKey = (d) => (d || "9999") + (d && d.length === 7 ? "-00" : "");
const range = (from, to) => `${from || "？"} ~ ${to || "…"}`;

async function boot() {
  const res = await fetch("api/chronicle/units");
  state.index = (await res.json()).units;
  renderList();
  $("unit-search").addEventListener("input", renderList);
  window.addEventListener("hashchange", openFromHash);
  openFromHash();
}

function openFromHash() {
  const uid = decodeURIComponent(location.hash.slice(1));
  if (uid && (!state.unit || state.unit.id !== uid)) openUnit(uid);
}

function renderList() {
  const q = $("unit-search").value.trim().toLowerCase();
  const list = $("unit-list");
  list.innerHTML = "";
  let side = null;
  for (const u of state.index) {
    if (q && !u.name.toLowerCase().includes(q)) continue;
    if (u.side !== side) {
      side = u.side;
      const h = document.createElement("li");
      h.className = "side-head";
      h.textContent = SIDE_LABEL[side] || side;
      h.style.color = SIDE_COLOR[side] || "#999";
      list.appendChild(h);
    }
    const li = document.createElement("li");
    li.className = "unit-row" + (state.unit && state.unit.id === u.id ? " active-now" : "");
    li.style.borderLeftColor = SIDE_COLOR[u.side] || "#666";
    li.innerHTML = `${esc(u.name)}<span class="ev-date">${u.factCount} 条</span>` +
      (u.span ? `<span class="ev-result">${u.span.from} ~ ${u.span.to}</span>` : "");
    li.onclick = () => { location.hash = encodeURIComponent(u.id); };
    list.appendChild(li);
  }
}

async function openUnit(uid) {
  const res = await fetch(`api/chronicle/units/${encodeURIComponent(uid)}`);
  if (!res.ok) return;
  state.unit = await res.json();
  state.filter = "全部";
  renderList();
  renderUnit();
}

function renderUnit() {
  const u = state.unit;
  $("chron-empty").hidden = true;
  $("chron-view").hidden = false;
  const color = SIDE_COLOR[u.side] || "#666";
  $("chron-name").textContent = u.name;
  $("chron-name").style.color = color;
  $("chron-meta").innerHTML =
    `<span class="chron-badge" style="background:${color}">${esc(SIDE_LABEL[u.side] || u.side)}</span>` +
    `<span class="chron-badge dim">${esc(ECHELON_LABEL[u.echelon] || u.echelon)}</span>` +
    `<span class="chron-badge dim">${u.facts.length} 条史实</span>`;
  const aliases = u.names.filter((n) => n !== u.name);
  $("chron-aliases").textContent = aliases.length ? "别称：" + aliases.join(" / ") : "";

  $("sub-table").innerHTML = u.subordination.length
    ? u.subordination.map((s) =>
        `<tr><td>${esc(s.parentName)}</td><td class="tbl-date">${s.from || s.to ? range(s.from, s.to) : ""}</td></tr>`
      ).join("")
    : `<tr><td class="tbl-none">（无记录）</td></tr>`;
  $("cmd-table").innerHTML = u.commanders.length
    ? u.commanders.map((c) =>
        `<tr><td><b>${esc(c.name)}</b> <span class="tbl-role">${esc(c.role || "")}</span></td>` +
        `<td class="tbl-date">${range(c.from, c.to)}</td></tr>`
      ).join("")
    : `<tr><td class="tbl-none">（无记录）</td></tr>`;

  const fbox = $("chron-filters");
  fbox.innerHTML = "";
  for (const f of FILTERS) {
    const b = document.createElement("button");
    b.className = "lens-btn" + (state.filter === f ? " lens-on" : "");
    b.textContent = f;
    b.onclick = () => { state.filter = f; renderUnit(); };
    fbox.appendChild(b);
  }

  renderTimeline();
  $("chron-wrap").scrollTop = 0;
}

function buildItems(u) {
  const items = [];
  for (const lc of u.lifecycle) {
    items.push({
      date: lc.date, kind: "lifecycle",
      title: LIFECYCLE_LABEL[lc.event] || lc.event,
      body: [lc.place, lc.to && "→ " + lc.to, lc.note].filter(Boolean).join(" · "),
      major: true,
    });
  }
  for (const c of u.commanders) {
    if (!c.from) continue;
    items.push({
      date: c.from, kind: "commander",
      title: `${c.name} 就任${c.role || "指挥员"}`,
      body: `任期 ${range(c.from, c.to)}`,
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
  for (const f of u.facts) {
    items.push({ date: f.date.earliest, kind: f.type, fact: f });
  }
  items.sort((a, b) => sortKey(a.date).localeCompare(sortKey(b.date)));
  return items;
}

function factHtml(f) {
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
  return head + `<div class="tl-claim">${esc(f.claim)}</div>` + conflict +
    `<div class="tl-foot">${place}` +
    docs.map((d) => `<span class="ev-src">${esc(d)}</span>`).join(" ") +
    (st ? `<span class="st-badge ${st[1]}">${st[0]}</span>` : "") + `</div>`;
}

function renderTimeline() {
  const u = state.unit;
  const ol = $("chron-timeline");
  ol.innerHTML = "";
  let year = null, shown = 0;
  for (const it of buildItems(u)) {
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
    const dateStr = it.date || "日期不详";
    li.innerHTML = `<span class="tl-icon">${icon}</span><span class="tl-date">${dateStr}</span>` +
      `<div class="tl-body">` +
      (it.fact ? factHtml(it.fact) : `<div class="tl-claim"><b>${esc(it.title)}</b></div>` +
        (it.body ? `<div class="tl-foot">${esc(it.body)}</div>` : "")) +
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

boot();
