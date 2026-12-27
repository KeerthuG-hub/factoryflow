const $ = (s) => document.querySelector(s);
const esc = (v) => String(v).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
let products = [];
let auto = null;

async function api(path, options = {}) {
  const res = await fetch("/api/" + path, { headers: { "Content-Type": "application/json" }, ...options });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof data.detail === "string" ? data.detail : `Request failed (${res.status})`);
  return data;
}
const post = (path, body) => api(path, { method: "POST", body: body && JSON.stringify(body) });

function showError(message) {
  $("#alert").textContent = message;
  $("#alert").hidden = false;
  clearTimeout(showError.timer);
  showError.timer = setTimeout(() => ($("#alert").hidden = true), 5000);
}

const OPEN = ["WAITING_MATERIAL", "READY", "IN_PROGRESS"];

function orderCard(o) {
  const steps = o.stages.map((s, i) => {
    let cls = "", label = "";
    if (i < o.stage_index) cls = "done";
    else if (i === o.stage_index && OPEN.includes(o.status)) {
      cls = o.attempt ? "rework" : "active";
      label = { PENDING: "queued", RUNNING: o.machine_id, QC: "inspection" }[o.stage_state];
      if (o.attempt) label = `rework ${o.attempt}: ${label}`;
    }
    return `<li class="${cls}">${esc(s.name)}<small>${esc(label || "")}</small></li>`;
  }).join("");
  const buttons = OPEN.includes(o.status) ? `
    <button data-act="advance" data-id="${o.id}">Advance</button>
    ${o.stage_state === "QC" ? `<button class="ghost" data-act="advance?force=pass" data-id="${o.id}">Pass QC</button>
    <button class="ghost danger" data-act="advance?force=fail" data-id="${o.id}">Fail QC</button>` : ""}
    <button class="ghost" data-act="cancel" data-id="${o.id}">Cancel</button>` : "";
  return `<article>
    <div class="row"><strong>${o.id} · ${esc(o.product_name)}</strong><span class="badge ${o.status}">${o.status.replace("_", " ")}</span></div>
    <p class="muted">${o.good_units}/${o.quantity} units good · ${o.scrapped_units} scrapped · ${o.priority} · due in ${o.due_in_hours} h</p>
    <ol>${steps}</ol>
    ${o.note ? `<p class="warn">${esc(o.note)}</p>` : ""}
    <div class="actions">${buttons}</div></article>`;
}

function render({ orders, machines, materials, inspections, events, schedule, stats }) {
  const count = (f) => orders.filter(f).length;
  const kpis = [
    ["Open orders", count((o) => OPEN.includes(o.status))],
    ["Completed", count((o) => o.status === "COMPLETED")],
    ["Scrapped units", orders.reduce((n, o) => n + o.scrapped_units, 0)],
    ["First-pass yield", stats.first_pass_yield === null ? "–" : stats.first_pass_yield + "%"],
    ["Machines down", machines.filter((m) => m.status === "DOWN").length],
  ];
  $("#kpis").innerHTML = kpis.map(([k, v]) => `<div class="card"><b>${v}</b><span>${k}</span></div>`).join("");
  $("#orders").innerHTML = orders.map(orderCard).join("") || `<p class="muted">No orders yet. Create one above.</p>`;
  $("#machines").innerHTML = machines.map((m) => `<div class="row">
    <span><strong>${m.id}</strong> <small>${esc(m.order_id || "")}</small></span>
    <span><span class="badge ${m.status}">${m.status}</span>
    <button class="ghost" data-machine="${m.id}" data-act="${m.status === "DOWN" ? "repair" : "fail"}">${m.status === "DOWN" ? "Repair" : "Break"}</button></span></div>`).join("");
  $("#materials").innerHTML = materials.map((m) => `<div class="row">
    <span><strong>${esc(m.name)}</strong><br><small>${m.available} ${m.unit} free · ${m.reserved} reserved</small></span>
    <button class="ghost" data-restock="${m.id}">+50</button></div>`).join("");
  $("#inspections").innerHTML = inspections.map((i) => `<div class="row"><small>${i.order_id} ${esc(i.stage)} #${i.attempt + 1}</small>
    <span class="badge ${i.result}">${i.result} ${i.defective}/${i.units}</span></div>`).join("") || `<p class="muted">None yet.</p>`;
  $("#events").innerHTML = events.map((e) => `<p><small>${e.at.slice(11)} · ${e.order_id}</small><br>${esc(e.message)}</p>`).join("") || `<p class="muted">None yet.</p>`;

  const span = Math.max(1, ...schedule.flatMap((p) => p.slots.map((s) => s.end)));
  $("#schedule").innerHTML = schedule.map((p) => `<div class="gantt-row">
    <small>${p.order_id}${p.late ? ' <span class="warn">late</span>' : ""}</small>
    <div class="track">${p.slots.map((s) => `<i style="left:${(100 * s.start) / span}%;width:${(100 * (s.end - s.start)) / span}%"
      title="${esc(s.stage)} on ${s.machine_id}: ${s.start}-${s.end} min">${esc(s.stage)}</i>`).join("")}</div>
    ${p.blocked ? `<small class="warn">${esc(p.blocked)}</small>` : ""}</div>`).join("") || `<p class="muted">Nothing to schedule.</p>`;
}

async function refresh() {
  const paths = {
    orders: "production/orders", machines: "machine/machines", materials: "inventory/materials",
    inspections: "quality/inspections?limit=8", events: "production/events?limit=12",
    schedule: "production/schedule", stats: "quality/stats",
  };
  const fallback = { stats: { first_pass_yield: null } };
  const down = [];
  // One failing service must not blank the whole dashboard.
  const results = await Promise.all(Object.entries(paths).map(async ([key, path]) => {
    try { return [key, await api(path)]; }
    catch { down.push(path.split("/")[0]); return [key, fallback[key] || []]; }
  }));
  render(Object.fromEntries(results));
  if (down.length) showError("Unavailable: " + [...new Set(down)].join(", "));
}

async function act(fn) {
  try { await fn(); } catch (e) { showError(e.message); }
  await refresh();
}

document.addEventListener("click", (event) => {
  const b = event.target.closest("button");
  if (!b) return;
  if (b.dataset.id) act(() => post(`production/orders/${b.dataset.id}/${b.dataset.act}`));
  else if (b.dataset.machine) act(() => post(`machine/machines/${b.dataset.machine}/${b.dataset.act}`));
  else if (b.dataset.restock) act(() => post(`inventory/materials/${b.dataset.restock}/restock`, { quantity: 50 }));
});
$("#tick").onclick = () => act(() => post("production/tick"));
$("#auto").onclick = () => {
  if (auto) { clearInterval(auto); auto = null; }
  else auto = setInterval(() => $("#tick").click(), 2000);
  $("#auto").textContent = `Auto-run: ${auto ? "on" : "off"}`;
};
$("#order-form").onsubmit = (event) => {
  event.preventDefault();
  const body = Object.fromEntries(new FormData(event.target));
  body.quantity = Number(body.quantity);
  body.due_in_hours = Number(body.due_in_hours);
  act(() => post("production/orders", body));
};

function showBom() {
  const p = products.find((x) => x.id === $("select[name=product_id]").value);
  if (p) $("#bom").textContent = "Per unit: " + Object.entries(p.bom).map(([m, q]) => `${q} ${m}`).join(", ") +
    " · Route: " + p.stages.map((s) => s.name).join(" → ");
}

// Free hosting puts idle services to sleep; a health request wakes each one (about a minute).
async function wake() {
  const names = ["product", "inventory", "machine", "quality", "scheduling", "production"];
  const banner = $("#waking");
  for (let attempt = 0; attempt < 30; attempt++) {
    const up = await Promise.all(names.map((n) => api(`${n}/health`).then(() => true, () => false)));
    const asleep = names.filter((_, i) => !up[i]);
    banner.hidden = !asleep.length;
    if (!asleep.length) return;
    banner.textContent = `Waking services: ${asleep.join(", ")}. This can take a minute or two.`;
    await new Promise((resolve) => setTimeout(resolve, 5000));
  }
}

async function init() {
  await wake();
  try {
    products = await api("product/products");
    $("select[name=product_id]").innerHTML = products.map((p) => `<option value="${esc(p.id)}">${esc(p.name)}</option>`).join("");
    $("select[name=product_id]").onchange = showBom;
    showBom();
  } catch (e) {
    showError(e.message);
  }
  await refresh();
}
init();
