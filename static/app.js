// Truck Day Planner front end. Plain JS, no build step.
const COLORS = { T1: "#2563eb", T2: "#db2777", T3: "#059669", T4: "#d97706", T5: "#7c3aed", T6: "#0891b2" };
const DAY_START = 6 * 60, DAY_END = 19 * 60;
const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const fmt = (n) => Math.round(n).toLocaleString();
const mins = (t) => { const [h, m] = t.split(":").map(Number); return h * 60 + m; };
const clone = (o) => JSON.parse(JSON.stringify(o));

let defaults, S, R, map, layers = [], focus = null, firstFit = true;
const approved = new Set();
const whatifs = new Set();

// ---------- settings panel ----------
const sliders = {
  lbs_per_truck_hour: "v-lbs", truck_fixed_min: "v-fixed", near_date_days: "v-days",
  lbs_per_household: "v-hh", time_limit_s: "v-time",
};

function renderSettings() {
  for (const [k, out] of Object.entries(sliders)) { $("#" + k).value = S[k]; $("#" + out).textContent = S[k]; }
  $("#include_unknown_partners").checked = S.include_unknown_partners;
  $("#include_mobile_market").checked = S.include_mobile_market;
  document.querySelectorAll("#storage_mode button").forEach((b) => b.classList.toggle("on", b.dataset.v === S.storage_mode));
  $("#fleet").innerHTML = S.fleet.map((t, i) => `
    <div class="truck ${t.on ? "" : "off"}">
      <div class="sw" style="background:${COLORS[t.id]}"></div>
      <div class="nm">${t.id} · ${esc(t.driver)} <small>${esc(t.kind)}</small></div>
      <label class="toggle"><input type="checkbox" data-i="${i}" data-k="on" ${t.on ? "checked" : ""}><span></span></label>
      <div class="row2">
        <input type="number" min="1" max="26" data-i="${i}" data-k="pallets" value="${t.pallets}"> pallets
        <label title="Refrigerated: can carry cold food"><input type="checkbox" data-i="${i}" data-k="cold" ${t.cold ? "checked" : ""}> cold</label>
        <input class="hm" data-i="${i}" data-k="start" value="${t.start}">–<input class="hm" data-i="${i}" data-k="end" value="${t.end}">
      </div>
    </div>`).join("");
  $("#active-whatifs").innerHTML = [...whatifs].map((w) => `<span class="chip">${esc(WHATIF_LABEL[w])}</span>`).join("");
}

function wireSettings() {
  for (const [k, out] of Object.entries(sliders)) {
    const el = $("#" + k);
    el.addEventListener("input", () => { $("#" + out).textContent = el.value; });
    el.addEventListener("change", () => { S[k] = Number(el.value); plan(); });
  }
  for (const k of ["include_unknown_partners", "include_mobile_market"]) {
    $("#" + k).addEventListener("change", (e) => { S[k] = e.target.checked; plan(); });
  }
  document.querySelectorAll("#storage_mode button").forEach((b) =>
    b.addEventListener("click", () => { S.storage_mode = b.dataset.v; renderSettings(); plan(); }));
  $("#fleet").addEventListener("change", (e) => {
    const { i, k } = e.target.dataset; if (i === undefined) return;
    S.fleet[i][k] = (k === "on" || k === "cold") ? e.target.checked : k === "pallets" ? Number(e.target.value) : e.target.value;
    renderSettings(); plan();
  });
  document.querySelectorAll("[data-whatif]").forEach((b) => b.addEventListener("click", () => whatIf(b.dataset.whatif)));
  $("#replan").addEventListener("click", () => plan());
  $("#print").addEventListener("click", () => printHTML(sheetsHTML()));
  $("#csv").addEventListener("click", downloadCSV);
  document.querySelectorAll(".tabs button").forEach((b) => b.addEventListener("click", () => showTab(b.dataset.tab)));
}

const WHATIF_LABEL = {
  breakdown: "T3 broke down", spare: "Spare truck in", p050: "P-050 at 1 pm", bread: "S-11 +800 lb bread",
  closed: "S-04 closed", ready: "P-086 ready at 11",
};
async function whatIf(w) {
  if (w === "reset") {
    // Fetch fresh: the server's defaults may have changed since this page loaded.
    try { defaults = await (await fetch("/api/defaults")).json(); } catch { /* keep the copy we have */ }
    S = clone(defaults); whatifs.clear(); approved.clear(); renderSettings(); renderCountsChip(); return plan("reset to this morning");
  }
  whatifs.add(w);
  const truck = (id) => S.fleet.find((t) => t.id === id);
  if (w === "breakdown") truck("T3").on = false;
  if (w === "spare") truck("T6").on = true;
  if (w === "p050") S.window_overrides["P-050"] = ["12:30", "13:30"];
  if (w === "bread") S.extra_lbs["S-11"] = 800;
  if (w === "closed") S.closed_stops = [...new Set([...S.closed_stops, "S-04"])];
  if (w === "ready") S.window_overrides["P-086"] = ["11:00", "13:00"];
  renderSettings(); plan(WHATIF_LABEL[w]);
}

// ---------- solving ----------
let firstPlan = true;
function toast(html) {
  let t = $("#toast");
  if (!t) { t = Object.assign(document.createElement("div"), { id: "toast" }); document.body.appendChild(t); }
  t.innerHTML = html; t.classList.remove("show"); void t.offsetWidth; t.classList.add("show");
  clearTimeout(toast.timer); toast.timer = setTimeout(() => t.classList.remove("show"), 6000);
}

async function plan(why) {
  const btn = $("#replan"), st = $("#status");
  btn.disabled = true; st.className = "status busy"; st.textContent = "Optimizing…";
  const t0 = performance.now();
  try {
    const res = await fetch("/api/solve", { method: "POST", body: JSON.stringify(S) });
    R = await res.json();
    if (R.error) throw new Error(R.error);
    for (const k of [...approved]) if (!R.offers.some((o) => o.key === k)) approved.delete(k);
    renderAll();
    const secs = ((performance.now() - t0) / 1000).toFixed(1);
    st.className = "status"; st.textContent = `Planned in ${secs} s`;
    const k = $("#kpis"); k.classList.remove("flash"); void k.offsetWidth; k.classList.add("flash");
    if (!firstPlan) {
      const missing = R.dropped.filter((d) => d.kind === "delivery").map((d) => d.id);
      toast(`<b>Re-planned in ${secs} s</b>${why ? ` · ${esc(why)}` : ""}` +
        (missing.length ? `<br><span class="bad">Not on any truck: ${esc(missing.join(", "))}. See "Not planned".</span>` : ""));
    }
    firstPlan = false;
  } catch (e) {
    st.className = "status"; st.textContent = "";
    $("#kpis").innerHTML = `<div class="error" style="grid-column:1/-1">${esc(e.message)}</div>`;
  } finally { btn.disabled = false; }
}

function renderAll() {
  renderKPIs(); renderMap(); renderTimeline(); renderOffers(); renderDock(); renderSheetsTab(); renderFlags();
  renderNotPlanned(); renderHow();
}

// ---------- KPIs ----------
function renderKPIs() {
  const k = R.kpi, a = R.baseline, b = R.baseline_best;
  const delTot = k.deliveries_total, stTot = k.stores_total;
  const rows = [
    ["Trucks on the road", a.trucks, b.trucks, k.trucks, -1],
    ["Miles driven", a.miles, b.miles, k.miles, -1],
    ["Truck hours", a.truck_hours, b.truck_hours, k.truck_hours, -1],
    ["Deliveries in their window", `${delTot - a.late.length - (R.settings.include_mobile_market ? 1 : 0)} / ${delTot - (R.settings.include_mobile_market ? 1 : 0)}`,
      `${delTot - b.late.length - (R.settings.include_mobile_market ? 1 : 0)} / ${delTot - (R.settings.include_mobile_market ? 1 : 0)}`,
      `${k.deliveries} / ${delTot}`, 0],
    ["Stores reached", `${stTot - a.missed_stores.length} / ${stTot}`, `${stTot - b.missed_stores.length} / ${stTot}`, `${k.stores} / ${stTot}`, 0],
    ["Store food picked up (lb)", a.store_lbs, b.store_lbs, k.store_lbs, 1],
    ["Near-date food placed (lb)", "by phone, ad hoc", "by phone, ad hoc", k.near_date_lbs, 1],
  ];
  let h = `<div class="hd"></div><div class="hd">Today's sheet, as listed</div><div class="hd">Same drivers, best order</div><div class="hd plan">One plan for the whole fleet</div>`;
  for (const [lbl, x, y, z, dir] of rows) {
    let delta = "";
    if (dir && typeof y === "number" && typeof z === "number" && y !== z) {
      const d = z - y, good = dir * d > 0;
      delta = `<span class="delta ${good ? "good" : "bad"}">${d > 0 ? "+" : ""}${Number.isInteger(d) ? fmt(d) : d.toFixed(1)}</span>`;
    }
    const f = (v) => (typeof v === "number" ? (Number.isInteger(v) ? fmt(v) : v.toFixed(1)) : esc(v));
    h += `<div class="lbl">${lbl}</div><div class="v">${f(x)}</div><div class="v">${f(y)}</div><div class="v plan">${f(z)}${delta}</div>`;
  }
  const mm = R.settings.include_mobile_market ? " The plan also covers today's mobile market drop, which isn't on the sheet." : "";
  h += `<div class="foot">The sheet doesn't record stop order, so "as listed" is a yardstick: real drivers reorder by experience. Green and red numbers compare the plan with "same drivers, best order".${mm}</div>`;
  $("#kpis").innerHTML = h;
}

// ---------- map ----------
function pinIcon(kind, label, color, dropped) {
  const cls = dropped ? `pin ${kind} dropped` : `pin ${kind}`;
  return L.divIcon({ className: "", iconSize: [22, 22], iconAnchor: [11, 11],
    html: `<div class="${cls}" style="background:${color}"><span>${label}</span></div>` });
}

function stopPopup(s, r) {
  const what = s.kind === "delivery" ? `Deliver ${palletText(s)} · orders ${esc((s.orders || []).join(", "))}`
    : s.kind === "store" ? `Pick up about ${fmt(s.lbs)} lb (${fmt(s.cold_lbs)} cold, ${fmt(s.dry_lbs)} dry)`
    : `Drop near-date food: ${(s.items || []).map((i) => `${esc(i.item)} ${fmt(i.lbs)} lb`).join("; ")}`;
  return `<b>${esc(s.name)}</b><br>${r ? `${r.id} · ${esc(r.driver)} · arrive <b>${s.arrive}</b> · ` : "<i>Not planned</i> · "}window ${s.window}<br>${what}` +
    (s.notes && s.notes.length ? `<br><i>${esc(s.notes.join(" · "))}</i>` : "");
}

function renderMap() {
  if (typeof L === "undefined") { $("#map").innerHTML = '<div class="error">Map tiles need an internet connection.</div>'; return; }
  if (!map) {
    map = L.map("map", { zoomControl: true }).setView([30.25, -95.5], 10);
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: "&copy; OpenStreetMap contributors", maxZoom: 18, className: "tiles" }).addTo(map);
  }
  layers.forEach((l) => l.remove()); layers = [];
  const wh = R.warehouse, all = [[wh.lat, wh.lon]];
  for (const r of R.routes) {
    const c = COLORS[r.id], dim = focus && focus !== r.id;
    const pts = r.path && r.path.length ? r.path : [[wh.lat, wh.lon], ...r.stops.map((s) => [s.lat, s.lon]), [wh.lat, wh.lon]];
    layers.push(L.polyline(pts, { color: c, weight: dim ? 2 : 4, opacity: dim ? 0.15 : 0.85 }).addTo(map));
    r.stops.forEach((s, i) => {
      const m = L.marker([s.lat, s.lon], { icon: pinIcon(s.kind, i + 1, c), opacity: dim ? 0.25 : 1, zIndexOffset: dim ? 0 : 500 })
        .bindPopup(stopPopup(s, r)).addTo(map);
      layers.push(m); all.push([s.lat, s.lon]);
    });
  }
  for (const s of R.dropped) {
    layers.push(L.marker([s.lat, s.lon], { icon: pinIcon(s.kind, "–", "#fff", true) }).bindPopup(stopPopup(s, null)).addTo(map));
  }
  layers.push(L.marker([wh.lat, wh.lon], { icon: L.divIcon({ className: "", iconSize: [30, 30], iconAnchor: [15, 15],
    html: '<div class="pin wh">⌂</div>' }), zIndexOffset: 1000 }).bindPopup(`<b>${esc(wh.name)}</b>`).addTo(map));
  if (firstFit) { map.fitBounds(all, { padding: [20, 20] }); firstFit = false; }

  $("#legend").innerHTML = R.routes.map((r) => `
    <div class="lt ${focus === r.id ? "on" : ""}" data-t="${r.id}"><span class="sw" style="background:${COLORS[r.id]}"></span>
      <b>${r.id}</b> ${esc(r.driver)} · ${r.stops.length} stops · ${r.miles} mi</div>`).join("") +
    `<div class="keys"><div><span class="pin delivery k"></span>Scheduled delivery</div>
     <div><span class="pin store k"></span>Store pickup</div>
     <div><span class="pin offer k"></span>Near-date add-on</div>
     <div><span class="pin dropped k" style="background:#fff"></span>Not planned</div></div>`;
  document.querySelectorAll("#legend .lt").forEach((el) => el.addEventListener("click", () => {
    focus = focus === el.dataset.t ? null : el.dataset.t; renderMap(); }));
}

// ---------- timeline ----------
function renderTimeline() {
  const pct = (t) => ((t - DAY_START) / (DAY_END - DAY_START)) * 100;
  let h = `<div class="gantt"><div class="g-axis">`;
  for (let t = DAY_START; t <= DAY_END; t += 60) h += `<span style="left:${pct(t)}%">${t / 60}:00</span>`;
  h += `</div>`;
  for (const t of S.fleet.filter((t) => t.on)) {
    const r = R.routes.find((x) => x.id === t.id);
    h += `<div class="g-row"><div class="g-name"><b style="color:${COLORS[t.id]}">${t.id} · ${esc(t.driver)}</b>
      <small>${r ? `${r.leave}–${r.back} · ${r.miles} mi` : "not needed today"}</small></div><div class="g-track">
      <div class="g-shift" style="left:${pct(mins(t.start))}%;width:${pct(mins(t.end)) - pct(mins(t.start))}%"></div>`;
    if (r) {
      h += `<div class="g-route" style="left:${pct(mins(r.leave))}%;width:${pct(mins(r.back)) - pct(mins(r.leave))}%;background:${COLORS[t.id]}"></div>`;
      r.stops.forEach((s, i) => {
        const a = mins(s.arrive), b = mins(s.leave);
        h += `<div class="g-stop ${s.kind}" style="left:${pct(a)}%;width:${pct(b) - pct(a)}%"
          title="${esc(`${i + 1}. ${s.name}\n${s.arrive}–${s.leave} (window ${s.window})`)}">${i + 1}</div>`;
      });
    }
    h += `</div></div>`;
  }
  h += `</div><p class="hint">Grey bar: driver shift. Coloured line: on the road. Blue: scheduled delivery · green: store pickup · orange: near-date add-on. Hover a block for details.</p>`;
  $("#tab-timeline").innerHTML = h;
}

// ---------- offers ----------
const ANSWER = { yes: ["b-yes", "says yes to same-day"], "call first": ["b-call", "call first"], unknown: ["b-unknown", "answer unknown"] };
const CHANNEL = { dock: ["b-dock", "at the dock"], "ride-along": ["b-ride", "rides along"], detour: ["b-detour", "extra stop"] };
const storageBadge = (s) => `<span class="badge ${s === "Dry" ? "b-dry" : s === "Frozen" ? "b-frozen" : "b-cold"}">${s}</span>`;

function renderOffers() {
  const planned = R.offers.filter((o) => o.planned);
  const unapproved = planned.filter((o) => !approved.has(o.key));
  $("#n-offers").textContent = planned.length;
  let h = `<div style="display:flex;justify-content:space-between;align-items:center;gap:10px;margin-bottom:8px">
    <div><b>${planned.length} pallets, ${fmt(planned.reduce((a, o) => a + o.lbs, 0))} lb</b> matched to partners who hand food out before it goes bad.
    <span class="why">Nothing is sent: staff approve each one, call or text the partner, then re-plan.</span></div>
    <div class="rowbtns"><button id="approve-all">Approve all</button>
    <button id="drop-unapproved" ${unapproved.length ? "" : "disabled"}>Drop ${unapproved.length} unapproved and re-plan</button></div></div>
    <table><thead><tr><th></th><th>Food</th><th class="num">lb</th><th>Partner</th><th>How it gets there</th><th>Why this partner</th><th></th></tr></thead><tbody>`;
  for (const o of R.offers) {
    const [ac, at] = ANSWER[o.answer] || ANSWER.unknown, [cc, ct] = CHANNEL[o.channel];
    const ok = approved.has(o.key);
    h += `<tr class="${o.planned ? "" : "unplanned"}">
      <td>${o.planned ? `<input type="checkbox" data-approve="${o.key}" ${ok ? "checked" : ""} title="Approved by staff">` : ""}</td>
      <td><b>${esc(o.item)}</b><br><span class="why">${o.pallet} · rack ${o.location}</span> ${storageBadge(o.storage)}
        <span class="badge ${o.days <= 1 ? "b-call" : "b-unknown"}">${o.days} day${o.days === 1 ? "" : "s"} left</span></td>
      <td class="num">${fmt(o.lbs)}</td>
      <td>${esc(o.partner)} · ${esc(o.partner_type)}<br><span class="badge ${ac}">${at}</span></td>
      <td><span class="badge ${cc}">${ct}</span>${o.truck ? ` on <b style="color:${COLORS[o.truck]}">${o.truck}</b>` : ""}
        ${o.planned ? "" : '<br><span class="why">no truck could fit it</span>'}</td>
      <td class="why">${esc(o.why)}<details><summary>Message draft</summary><div class="msg">${esc(o.message)}</div></details></td>
      <td class="rowbtns"><button data-copy="${o.key}">Copy text</button><button data-reject="${o.key}">Reject</button></td></tr>`;
  }
  h += `</tbody></table>`;
  if (!R.offers.length) h = `<p>No near-date pallets matched. Try more days, or "Don't use" the cooler data.</p>`;
  $("#tab-offers").innerHTML = h;
  const tab = $("#tab-offers");
  tab.querySelectorAll("[data-approve]").forEach((c) => c.addEventListener("change", () => {
    c.checked ? approved.add(c.dataset.approve) : approved.delete(c.dataset.approve); renderOffers(); renderSheetsTab(); }));
  tab.querySelectorAll("[data-copy]").forEach((b) => b.addEventListener("click", async () => {
    const o = R.offers.find((x) => x.key === b.dataset.copy);
    try { await navigator.clipboard.writeText(o.message); b.textContent = "Copied"; } catch { prompt("Copy this:", o.message); }
  }));
  tab.querySelectorAll("[data-reject]").forEach((b) => b.addEventListener("click", () => {
    S.rejected_offers = [...new Set([...S.rejected_offers, b.dataset.reject])]; plan(); }));
  $("#approve-all")?.addEventListener("click", () => { planned.forEach((o) => approved.add(o.key)); renderOffers(); renderSheetsTab(); });
  $("#drop-unapproved")?.addEventListener("click", () => {
    S.rejected_offers = [...new Set([...S.rejected_offers, ...unapproved.map((o) => o.key)])]; plan(); });
}

// ---------- dock and pull list ----------
function dockHTML() {
  let h = `<div class="sheet"><h3>Warehouse: pull list and dock list</h3><div class="meta">Friday, Dec 11 · for the warehouse lead · printed from the Truck Day Planner</div>`;
  h += `<h4>Pull these near-date pallets for trucks</h4><table><thead><tr><th>Truck</th><th>Pallet</th><th>Rack</th><th>Item</th><th class="num">lb</th><th>For</th><th>Approved</th><th>Pulled</th></tr></thead><tbody>`;
  const onTrucks = R.offers.filter((o) => o.planned && o.truck).sort((a, b) => a.truck.localeCompare(b.truck) || a.location.localeCompare(b.location));
  for (const o of onTrucks) h += `<tr><td><b>${o.truck}</b></td><td>${o.pallet}</td><td>${o.location}</td><td>${esc(o.item)} ${storageBadge(o.storage)}</td>
    <td class="num">${fmt(o.lbs)}</td><td>${o.partner}</td><td>${approved.has(o.key) ? "yes" : "<b>WAIT</b>"}</td><td><span class="box"></span></td></tr>`;
  if (!onTrucks.length) h += `<tr><td colspan="8" class="why">None today.</td></tr>`;
  h += `</tbody></table><h4>Partners picking up at the dock today: add these</h4><table><thead><tr><th>Time</th><th>Partner</th><th>Add pallet</th><th>Rack</th><th>Item</th><th class="num">lb</th><th>Approved</th><th>Handed over</th></tr></thead><tbody>`;
  for (const d of R.dock_list) {
    for (const p of d.pallets) {
      const key = `${p.pallet}|${d.partner}`;
      h += `<tr><td>${d.time}</td><td>${d.partner}</td><td>${p.pallet}</td><td>${p.location}</td><td>${esc(p.item)} ${storageBadge(p.storage)}</td>
        <td class="num">${fmt(p.lbs)}</td><td>${approved.has(key) ? "yes" : "<b>WAIT</b>"}</td><td><span class="box"></span></td></tr>`;
    }
  }
  if (!R.dock_list.length) h += `<tr><td colspan="8" class="why">None today.</td></tr>`;
  h += `</tbody></table><div class="foot">Only pull or hand over pallets marked approved. Food-safety calls stay with staff.</div></div>`;
  return h;
}
function renderDock() {
  $("#tab-dock").innerHTML = `<div class="rowbtns" style="margin-bottom:8px"><button id="print-dock">Print for the warehouse</button></div>` + dockHTML();
  $("#print-dock").addEventListener("click", () => printHTML(dockHTML()));
}

// ---------- driver sheets ----------
function palletText(s) {
  const parts = [];
  if (s.dry) parts.push(`${s.dry} dry`);
  if (s.ref) parts.push(`${s.ref} refrigerated`);
  if (s.frz) parts.push(`${s.frz} frozen`);
  if (s.cold && s.kind === "offer") parts.push(`${s.cold.toFixed(1)} cold`);
  return (parts.join(", ") || "0") + " pallets";
}
function sheetsHTML() {
  let h = "";
  for (const r of R.routes) {
    const loads = r.stops.filter((s) => s.kind !== "store");
    h += `<div class="sheet"><h3><span style="color:${COLORS[r.id]}">■</span> ${r.id} · ${esc(r.driver)} · ${esc(r.kind)}</h3>
      <div class="meta">Friday, Dec 11 · leave ${r.leave} · back about ${r.back} · ${r.miles} miles · ${r.stops.length} stops</div>
      <div class="loadbox"><b>Load before you leave:</b> ${r.start_load} pallets (${r.start_cold} cold).
        ${loads.map((s) => s.kind === "delivery" ? `${esc(s.partner || s.id)}: ${palletText(s)} (${esc((s.orders || []).join(", "))})`
          : `${esc(s.partner)}: ${(s.items || []).map((i) => `${i.pallet} ${esc(i.item)} @ ${i.location}${approvedFor(i.pallet, s.partner) ? "" : " <b>(only if approved)</b>"}`).join(", ")}`).join(" · ") || "nothing"}</div>
      <table><thead><tr><th>#</th><th>Arrive</th><th>Window</th><th>Stop</th><th>What to do</th><th>Notes</th><th>Done</th><th>Actual lb</th></tr></thead><tbody>`;
    r.stops.forEach((s, i) => {
      const what = s.kind === "delivery" ? `Deliver ${palletText(s)}`
        : s.kind === "store" ? `Pick up · expect ~${fmt(s.lbs)} lb`
        : `Drop near-date food (${fmt(s.lbs)} lb)`;
      h += `<tr><td>${i + 1}</td><td><b>${s.arrive}</b></td><td>${s.window}</td><td>${esc(s.name)}<br><small>ZIP ${s.zip}</small></td>
        <td>${what}</td><td>${esc((s.notes || []).join("; "))}</td><td><span class="box"></span></td><td>${s.kind === "store" ? '<span class="blank"></span>' : ""}</td></tr>`;
    });
    h += `<tr><td></td><td><b>${r.back}</b></td><td></td><td>Back at the warehouse</td><td>Unload, weigh store food</td><td></td><td><span class="box"></span></td><td></td></tr>`;
    h += `</tbody></table><div class="foot">Times are estimates. If a stop runs late, call dispatch; the plan can be redone in seconds.</div></div>`;
  }
  return h;
}
function approvedFor(pallet, partner) { return approved.has(`${pallet}|${partner}`); }
function renderSheetsTab() {
  $("#tab-sheets").innerHTML = `<p class="hint">One page per truck, for drivers without a screen. Use "Print driver sheets" at the top.</p>` + sheetsHTML();
  if (!$("#tab-dock").hidden) renderDock();
}
function printHTML(html) { $("#printarea").innerHTML = html; window.print(); }

// ---------- checks, not planned, how ----------
function renderFlags() {
  $("#n-flags").textContent = R.flags.length;
  const ic = { win: "✓", check: "?", info: "i" };
  $("#tab-flags").innerHTML = `<div class="cols"><div><h2>Found in today's data</h2>` +
    R.flags.map((f) => `<div class="flag ${f.level}"><span class="ic">${ic[f.level]}</span><span>${esc(f.text)}</span></div>`).join("") +
    `</div><div><h2>Made-up assumptions in this demo</h2><ul>${R.assumptions.map((a) => `<li>${esc(a)}</li>`).join("")}</ul></div></div>`;
}

function renderNotPlanned() {
  const n = R.dropped.length + R.unplaced.length + R.expired.length;
  $("#n-np").textContent = n;
  const reason = (s) => s.kind === "delivery" ? "No truck can make its window. Needs a dispatcher decision."
    : s.kind === "store" ? `Not worth a truck at ${S.lbs_per_truck_hour} lb per truck-hour, or no truck free in its window.`
    : "Didn't fit on a truck in time.";
  let h = `<div class="cols"><div><h2>Stops not on any truck</h2>`;
  h += R.dropped.length ? `<table><tbody>${R.dropped.map((s) => `<tr><td><b>${esc(s.id)}</b></td><td>${esc(s.name)}<br><span class="why">${reason(s)}</span></td></tr>`).join("")}</tbody></table>` : `<p class="why">Every stop is planned.</p>`;
  h += `<h2 style="margin-top:16px">Food-safety call (past its estimated date)</h2>`;
  h += R.expired.length ? `<table><tbody>${R.expired.map((p) => `<tr><td>${p.pallet}</td><td>${esc(p.item)} ${storageBadge(p.storage)}</td><td class="num">${fmt(p.lbs)} lb</td><td>${p.days} days</td><td>${p.location}</td></tr>`).join("")}</tbody></table>` : `<p class="why">None.</p>`;
  h += `<p class="hint">Never offered to partners. Staff decide: check, compost, or animal feed.</p></div><div><h2>Near-date pallets with no partner match</h2>`;
  h += R.unplaced.length ? `<table><tbody>${R.unplaced.map((p) => `<tr><td>${p.pallet}</td><td>${esc(p.item)} ${storageBadge(p.storage)}</td><td class="num">${fmt(p.lbs)} lb</td><td>${p.days} day(s) left</td></tr>`).join("")}</tbody></table>` : `<p class="why">All matched.</p>`;
  h += `<p class="hint">Next step today: offer to Houston Food Bank or a mobile market, as staff do now.</p></div></div>`;
  $("#tab-notplanned").innerHTML = h;
}

function renderHow() {
  $("#tab-how").innerHTML = `<div class="how">
  <h2>What goes in</h2><ul>
    <li>Today's printed delivery sheet (orders, pallets by temperature, time windows, notes), as an export.</li>
    <li>The store pickup log for last week, to predict each store's pounds today.</li>
    <li>The warehouse pallet list (an export, nothing written back), with estimated days left.</li>
    <li>The partner list (cooler, freezer, same-day answer) and the distribution calendar.</li>
    <li>The dock pickups already booked on the ordering portal.</li></ul>
  <h2>What the tool does</h2><ol>
    <li><b>Match.</b> A constraint solver (Google OR-Tools CP-SAT) gives each near-date pallet at most one partner
      who distributes before the food goes bad, has room for it, and is cheapest to reach. Partners already on a truck route or coming to the dock cost nothing extra.</li>
    <li><b>Route.</b> The OR-Tools routing solver plans every truck at once: delivery windows, driver shifts, pallets per truck,
      cold pallets only on reefers, food loaded at the warehouse and store food picked up along the way. Deliveries are required;
      store pickups and near-date drops are optional and earn their place by pounds rescued, at the rate the dispatcher sets.</li>
    <li><b>Explain.</b> Every offer says why that partner; every skipped stop says why it was skipped.</li></ol>
  <h2>What comes out</h2><ul>
    <li>A one-page sheet per driver, with stop order and times (today's sheet has neither).</li>
    <li>A pull list and dock list for the warehouse lead.</li>
    <li>Message drafts for each near-date offer, for staff to send after approving.</li>
    <li>A CSV of the plan.</li></ul>
  <h2>What a person still decides</h2><ul>
    <li>Approves or rejects every near-date offer, and calls partners whose cold storage isn't confirmed.</li>
    <li>Food-safety calls on anything past its date.</li>
    <li>Anything the plan leaves out: it says so, it doesn't hide it.</li></ul>
  <h2>Next steps with real data</h2><ul>
    <li>Real addresses and a road-distance service (OSRM is free and can run in-house).</li>
    <li>Real truck sizes and store pickup windows.</li>
    <li>A two-question form for partners: "How many pallets of cooler and freezer space do you have?" and "Can you take a same-day offer?"</li>
    <li>Multiple trips per truck (back to the warehouse to reload at midday).</li></ul></div>`;
}

function showTab(t) {
  document.querySelectorAll(".tabs button").forEach((b) => b.classList.toggle("on", b.dataset.tab === t));
  document.querySelectorAll(".tab").forEach((s) => (s.hidden = s.id !== "tab-" + t));
}

// ---------- CSV ----------
function downloadCSV() {
  const rows = [["truck", "driver", "seq", "arrive", "leave", "window", "stop_id", "kind", "name", "zip", "deliver_pallets", "pickup_pallets", "lbs", "notes"]];
  for (const r of R.routes) r.stops.forEach((s, i) => rows.push([r.id, r.driver, i + 1, s.arrive, s.leave, s.window, s.id, s.kind, s.name, s.zip,
    s.drop_tot ?? "", s.pick_tot ?? "", s.lbs ?? "", (s.notes || []).join("; ")]));
  const csv = rows.map((r) => r.map((v) => `"${String(v).replace(/"/g, '""')}"`).join(",")).join("\n");
  const a = Object.assign(document.createElement("a"), { href: URL.createObjectURL(new Blob([csv], { type: "text/csv" })), download: "truck-plan-2026-12-11.csv" });
  a.click();
}


// ---------- pallet counts from photos ----------
let photos = [];          // [{name, url, media_type, data}]
let reading = null;       // {rows, sheets, source, ...}
let ordered = {};         // partner id -> {stop, dry, cooler, freezer}
const checkedRows = new Set();

async function shrink(blob, name) {
  // Phone photos are large; 1600 px on the long edge is plenty to read handwriting.
  const img = await createImageBitmap(blob);
  const k = Math.min(1, 1600 / Math.max(img.width, img.height));
  const c = Object.assign(document.createElement("canvas"), { width: Math.round(img.width * k), height: Math.round(img.height * k) });
  c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
  const url = c.toDataURL("image/jpeg", 0.85);
  return { name, url, media_type: "image/jpeg", data: url.split(",")[1] };
}

async function addFiles(files) {
  for (const f of files) if (f.type.startsWith("image/")) photos.push(await shrink(f, f.name));
  renderThumbs();
}

function renderThumbs() {
  $("#thumbs").innerHTML = photos.map((p, i) => `<figure><img src="${p.url}" data-i="${i}" alt="photo ${i + 1}">
    <button class="x" data-rm="${i}" title="Remove">×</button><figcaption>Photo ${i + 1} · ${esc(p.name)}</figcaption></figure>`).join("");
  $("#read").disabled = !photos.length;
  $("#thumbs").querySelectorAll("img").forEach((im) => im.addEventListener("click", () => showPhoto(+im.dataset.i)));
  $("#thumbs").querySelectorAll("[data-rm]").forEach((b) => b.addEventListener("click", () => { photos.splice(b.dataset.rm, 1); renderThumbs(); }));
}

function showPhoto(i) {
  // Big view on top of the page. (Opening a data: URL in a new tab is blocked by Chrome.)
  let box = $("#lightbox");
  if (!box) {
    box = Object.assign(document.createElement("div"), { id: "lightbox" });
    box.addEventListener("click", () => box.classList.remove("show"));
    document.addEventListener("keydown", (e) => { if (e.key === "Escape") box.classList.remove("show"); });
    document.body.appendChild(box);
  }
  box.innerHTML = `<img src="${photos[i].url}" alt="photo ${i + 1}"><div class="cap">Photo ${i + 1} · ${esc(photos[i].name)} · click or Esc to close</div>`;
  box.classList.add("show");
}

function wireCounts() {
  const drop = $("#drop");
  $("#pick").addEventListener("click", () => $("#files").click());
  $("#files").addEventListener("change", (e) => addFiles(e.target.files));
  drop.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("over"); });
  drop.addEventListener("dragleave", () => drop.classList.remove("over"));
  drop.addEventListener("drop", (e) => { e.preventDefault(); drop.classList.remove("over"); addFiles(e.dataTransfer.files); });
  $("#use-samples").addEventListener("click", async () => {
    photos = [];
    for (const n of ["count-sheet-1.jpg", "count-sheet-2.jpg"]) photos.push(await shrink(await (await fetch("samples/" + n)).blob(), n));
    renderThumbs();
  });
  $("#read").addEventListener("click", readWithClaude);
  $("#saved").addEventListener("click", async () => {
    showReading(await (await fetch("/api/sample-reading")).json());
    if (!photos.length) $("#use-samples").click();
  });
}

async function readWithClaude() {
  const st = $("#read-status"), btn = $("#read");
  btn.disabled = true;
  const t0 = Date.now();
  const tick = setInterval(() => { st.textContent = `Claude is reading ${photos.length} photo${photos.length > 1 ? "s" : ""}… ${Math.round((Date.now() - t0) / 1000)} s`; }, 500);
  try {
    const res = await fetch("/api/read-sheets", { method: "POST",
      body: JSON.stringify({ images: photos.map(({ media_type, data }) => ({ media_type, data })) }) });
    const r = await res.json();
    if (r.error) throw Object.assign(new Error(r.error), { needAuth: r.need_auth });
    showReading(r);
    st.textContent = "";
  } catch (e) {
    st.innerHTML = `<span style="color:var(--bad)">${esc(e.message)}</span>` + (e.needAuth
      ? ` Run <code>ant auth login</code> or set <code>ANTHROPIC_API_KEY</code> before starting the planner, or use the saved example reading.` : "");
  } finally { clearInterval(tick); btn.disabled = !photos.length; }
}

function showReading(r) {
  reading = r; checkedRows.clear();
  reading.rows.forEach((row, i) => { if (row.confidence === "high" && ordered[row.partner_id]) checkedRows.add(i); });
  renderReading();
}

function renderReading() {
  if (!reading) { $("#reading").innerHTML = ""; return; }
  const src = reading.source === "live"
    ? `Read live by ${esc(reading.model)} in ${reading.seconds} s.`
    : "Saved example reading (not live): what Claude should return for the two sample photos.";
  const ids = reading.rows.map((r) => r.partner_id);
  const missing = Object.keys(ordered).filter((p) => !ids.includes(p));
  let h = `<p class="why">${src} Rows Claude was sure of and that match a delivery are ticked; tick the rest after checking them against the photo.</p>
    <table class="ctable"><thead><tr><th>OK</th><th>Photo</th><th>Partner</th><th>Order</th><th class="num">Dry</th><th class="num">Cooler</th><th class="num">Freezer</th>
    <th>Ordered</th><th>Claude's confidence</th><th>Reading note</th></tr></thead><tbody>`;
  reading.rows.forEach((row, i) => {
    const o = ordered[row.partner_id];
    const differs = o && (o.dry !== row.dry || o.cooler !== row.cooler || o.freezer !== row.freezer);
    const cls = !o ? "bad" : checkedRows.has(i) ? "checked" : row.confidence !== "high" ? "low" : "";
    h += `<tr class="${cls}"><td><input type="checkbox" data-ok="${i}" ${checkedRows.has(i) ? "checked" : ""}></td>
      <td>${row.image}</td><td><input class="pid" data-i="${i}" data-k="partner_id" value="${esc(row.partner_id)}"></td><td class="why">${esc(row.order_no)}</td>
      ${["dry", "cooler", "freezer"].map((k) => `<td class="num"><input class="n" type="number" min="0" max="30" data-i="${i}" data-k="${k}" value="${row[k]}"></td>`).join("")}
      <td>${o ? `${o.dry} / ${o.cooler} / ${o.freezer}${differs ? ' <span class="diff">differs</span>' : ""}` : '<span class="diff">no delivery today</span>'}</td>
      <td><span class="badge b-${row.confidence}">${row.confidence}</span></td><td class="why">${esc(row.reading_note)}</td></tr>`;
  });
  h += `</tbody></table>`;
  if (missing.length) h += `<p class="why">No count on the sheets for: ${missing.join(", ")}. Those stops stay planned from the order.</p>`;
  const unchecked = reading.rows.length - checkedRows.size;
  h += `<div class="rowbtns" style="margin-top:10px"><button id="use-counts" class="primary" ${unchecked ? "disabled" : ""}>Use these counts and re-plan</button>
    ${unchecked ? `<span class="why">${unchecked} row${unchecked > 1 ? "s" : ""} still to check.</span>` : ""}
    ${Object.keys(S.pallet_counts || {}).length ? '<button id="clear-counts">Stop using counts</button>' : ""}</div>`;
  $("#reading").innerHTML = h;
  const box = $("#reading");
  box.querySelectorAll("[data-ok]").forEach((c) => c.addEventListener("change", () => {
    c.checked ? checkedRows.add(+c.dataset.ok) : checkedRows.delete(+c.dataset.ok); renderReading(); }));
  box.querySelectorAll("input[data-k]").forEach((inp) => inp.addEventListener("change", () => {
    const row = reading.rows[inp.dataset.i];
    row[inp.dataset.k] = inp.dataset.k === "partner_id" ? inp.value.trim().toUpperCase() : Math.max(0, Number(inp.value) || 0);
    checkedRows.add(+inp.dataset.i); renderReading(); }));
  $("#use-counts")?.addEventListener("click", () => {
    S.pallet_counts = {};
    for (const row of reading.rows) if (ordered[row.partner_id]) S.pallet_counts[row.partner_id] = [row.dry, row.cooler, row.freezer];
    const n = Object.keys(S.pallet_counts).length;
    const differs = reading.rows.filter((r) => { const o = ordered[r.partner_id];
      return o && (o.dry !== r.dry || o.cooler !== r.cooler || o.freezer !== r.freezer); }).length;
    renderCountsChip();
    window.scrollTo({ top: 0, behavior: "smooth" });
    plan(`using afternoon pallet counts for ${n} stops; ${differs} differ from the orders`);
  });
  $("#clear-counts")?.addEventListener("click", () => { S.pallet_counts = {}; renderCountsChip(); renderReading(); plan(); });
}

function renderCountsChip() {
  const n = Object.keys(S.pallet_counts || {}).length;
  $("#n-counts").textContent = n ? `${n} counted` : "";
  $(".sub").innerHTML = `Friday, Dec 11 · deliveries, store pickups and near-date food in one plan · sample data only` +
    (n ? ` · <span class="counts-chip">using afternoon pallet counts for ${n} stops</span>` : "");
}

// ---------- start ----------
(async () => {
  defaults = await (await fetch("/api/defaults")).json();
  S = clone(defaults);
  renderSettings(); wireSettings(); wireCounts();
  ordered = await (await fetch("/api/ordered")).json();
  const m = location.hash.match(/tab=(\w+)/); if (m) showTab(m[1]);
  if (location.hash.includes("saved")) $("#saved").click();   // e.g. #tab=counts&saved, for a quick demo
  plan();
})();
