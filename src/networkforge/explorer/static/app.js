"use strict";
const $ = (s) => document.querySelector(s),
  base = "/api/v1/",
  net = "network/",
  paths = { diagnostics: net + "diagnostics", discovery: "discovery" };
const pages = {
  overview: "Overview",
  devices: "Devices",
  interfaces: "Interfaces",
  routing: "Routing",
  diagnostics: "DNS & diagnostics",
  topology: "Topology",
  settings: "Settings",
};
const icons = {
  overview: "M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z",
  devices: "M3 4h18v12H3zM12 16v4M8 20h8",
  interfaces: "M8 3v6m8-6v6M5 9h14v2a7 7 0 0 1-14 0zM12 18v4",
  routing:
    "M4 20v-4q0-5 5-5h6q5 0 5-5V3m-4 4 4-4 3 4M4 4v2q0 2 2 3m12 5q2 1 2 6m-3-3 3 3 3-3",
  diagnostics: "M2 12h5l3-9 4 18 3-9h5",
  topology: "M9 3h6v5H9zM12 8v4M5 16v-4h14v4M2 16h6v5H2zM16 16h6v5h-6z",
  settings:
    "M3 6h6m4 0h8M3 18h12m4 0h2M3 12h2m4 0h12M9 4h4v4H9zM5 10h4v4H5zM15 16h4v4h-4z",
  internet:
    "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M2 12h20M12 2q-9 10 0 20 9-10 0-20",
  theme: "M20 15a9 9 0 0 1-11-11 9 9 0 1 0 11 11Z",
  refresh: "M20 5v5h-5m5 0A8 8 0 1 0 19 17",
};
const icon = (k) =>
  `<svg class="icon" aria-hidden="true" viewBox="0 0 24 24"><path d="${icons[k]}"/></svg>`;
const esc = (v) =>
  String(v ?? "Unknown").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const date = (v) => (v ? new Date(v).toLocaleString() : "Not yet");
const badge = (v, c = "") => `<span class="badge ${c}">${esc(v)}</span>`;
const pair = (k, v) =>
  `<div class="pair"><span class="muted">${esc(k)}</span><strong>${esc(v)}</strong></div>`;
const card = (title, body, extra = "") =>
  `<section class="card"><div class="title"><h2>${title}</h2>${extra}</div>${body}</section>`;
function table(head, rows, empty = "No records available.", sortable = false) {
  if (!rows.length) return `<p class="muted">${esc(empty)}</p>`;
  return `<div class="scroll" tabindex="0"><table><thead><tr>${head.map((h, i) => `<th>${sortable ? `<button data-sort="${i}">${h} ${i === sort ? (dir > 0 ? "↑" : "↓") : "↕"}</button>` : h}</th>`).join("")}</tr></thead><tbody>${rows.map((row) => "<tr>" + row.map((v) => `<td>${esc(v)}</td>`).join("") + "</tr>").join("")}</tbody></table></div>`;
}
let prefs = {
  interval: 60,
  probe: 3,
  timeout: 30,
  retries: 1,
  reverse: false,
  mdns: false,
  vendor: true,
  retention: 600,
  theme: matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light",
};
try {
  Object.assign(prefs, JSON.parse(localStorage.getItem("nf-settings") || "{}"));
} catch {}
function theme() {
  document.documentElement.dataset.theme = prefs.theme;
  try {
    localStorage.setItem("nf-settings", JSON.stringify(prefs));
  } catch {}
}
theme();
let state,
  summary,
  tunnels = [],
  ranges = [],
  historyRows = [],
  last,
  diag,
  scanJob,
  filter = "All",
  sort = 0,
  dir = 1,
  query = "",
  selected = "",
  busy = false,
  timer;
const page = () =>
  Object.hasOwn(pages, location.hash.slice(1))
    ? location.hash.slice(1)
    : "overview";
const active = (j) => j && ["running", "queued"].includes(j.state);
const up = (l) => l.up && ["UP", "UNKNOWN"].includes(l.state);
const addresses = (l) => state.addresses.filter((a) => a.interface === l.name);
const isVPN = (l) => tunnels.includes(l.name);
const note = (s) => ($("#note").textContent = s);
const fail = (e) => ($("#error").textContent = e.message || String(e));
async function api(path, method = "GET", body) {
  const r = await fetch(base + path, {
    method,
    headers: { "X-NetworkForge": "1", "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal: AbortSignal.timeout(16000),
  });
  const data = await r.json();
  if (!r.ok) throw Error(data.error?.message || "Service unavailable.");
  return data;
}
function metric(k, title, value, desc, color) {
  return `<section class="card metric"><div class="line"><span class="square ${color}">${icon(k)}</span>${title}</div><b>${esc(value)}</b><small>${esc(desc)}</small></section>`;
}
function verdict(p) {
  if (!p) return "Untested";
  if (p.intermittent) return "Intermittent";
  if (p.ok) return "Responding";
  return p.attempts.every((a) => a.outcome === "unavailable")
    ? "Unavailable"
    : "Unconfirmed";
}
function overview() {
  const report = diag?.result,
    local = summary.local,
    dns = report?.resolvers || [],
    lan = state.interfaces
      .filter((l) => up(l) && !isVPN(l) && l.kind !== "loopback")
      .flatMap(addresses)
      .filter((a) => !a.ip.startsWith("127."));
  const vpn = state.interfaces
    .filter((l) => up(l) && isVPN(l))
    .flatMap(addresses);
  const health =
    report?.health === "untested"
      ? "Unavailable"
      : report?.health === "degraded"
        ? "Degraded"
        : report?.connectivity === "internet"
          ? "Online"
          : report?.connectivity === "offline"
            ? "Offline"
            : report?.connectivity === "local"
              ? "Local only"
              : local === "offline"
                ? "Offline"
                : local === "unknown"
                  ? "Unavailable"
                  : "Untested";
  const dnsLabel = !dns.length
    ? report
      ? "Unavailable"
      : "Untested"
    : dns.every((p) => verdict(p) === "Responding")
      ? "Healthy"
      : dns.every((p) => verdict(p) === "Unavailable")
        ? "Unavailable"
        : "Degraded";
  const current = state.addresses.find((a) => a.ip === state.lan);
  const line = (k, v) => pair(k, v || "Unavailable");
  return `<div class="grid">${metric("diagnostics", "Network health", health, report ? "Latest diagnostics" : "No recent diagnostics", health === "Online" ? "good" : health === "Degraded" ? "warn" : "")}${metric("interfaces", "Local network", local === "connected" ? "Connected" : local === "offline" ? "Offline" : "Unavailable", state.lan || "No LAN address", state.lan ? "good" : "")}${metric("internet", "Internet", report?.internet?.ok ? "Confirmed" : verdict(report?.internet), report?.internet?.target || "No external test", report?.internet?.ok ? "good" : "")}${metric("routing", "DNS health", dnsLabel, state.dns.length + " configured servers", dnsLabel === "Healthy" ? "good" : dnsLabel === "Degraded" ? "warn" : "")}</div>
 <div class="split">${card("Network map", map(true), '<a href="#topology">View topology →</a>')}${card(
   "Address details",
   line("Preferred IPv4", state.preferred) +
     line("LAN IPv4", lan.map((a) => a.ip).join(", ")) +
     line("VPN IPv4", vpn.map((a) => a.ip).join(", ")) +
     line("Default gateway", state.gateways.join(", ")) +
     line("Current subnet", current?.subnet) +
     line(
       "Active interfaces",
       state.interfaces
         .filter(up)
         .map((l) => l.name)
         .join(", "),
     ),
   badge(vpn.length ? "VPN active" : "No active VPN", vpn.length ? "good" : ""),
 )}</div>
 <div class="split">${card("Device discovery", pair("Devices last observed", last ? last.result.length : "Untested") + pair("Last completed scan", date(last?.finished_at)), '<a href="#devices">Explore devices →</a>')}${card("Connectivity checks", `<p class="muted">${report ? "Last checked " + date(diag.finished_at) : "Check your router, internet connection and DNS servers on demand."}</p>`, '<a href="#diagnostics">Diagnostics →</a>')}</div>
 ${state.warnings.length ? card("Limited information", state.warnings.map((w) => `<p>${esc(w)}</p>`).join("")) : ""}`;
}
function map(compact = false) {
  const rows = [];
  for (const link of state.interfaces.filter(
    (l) => up(l) && l.kind !== "loopback",
  )) {
    const nets = [...new Set(addresses(link).map((a) => a.subnet))];
    if (!nets.length) nets.push(null);
    for (const subnet of nets) {
      const entries = state.defaults
        .filter((r) => r.interface === link.name && r.gateway)
        .map((r) => ["Gateway", r.gateway]);
      if (last?.interface === link.name && last.cidr === subnet) {
        const clients = last.result.filter((d) => !d.is_local && !d.is_gateway);
        if (compact && clients.length)
          entries.push(["Last scan", clients.length + " devices"]);
        else
          for (const d of clients) entries.push([d.hostname || "Device", d.ip]);
      }
      if (!entries.length) entries.push(["Peers", "Unknown"]);
      for (const [label, ip] of entries)
        rows.push([
          link.name,
          isVPN(link) ? "VPN tunnel" : "Active interface",
          subnet,
          label,
          ip,
        ]);
    }
  }
  if (last && !rows.some((r) => r[0] === last.interface && r[2] === last.cidr))
    for (const d of last.result)
      rows.push([
        last.interface,
        "Historical",
        last.cidr,
        d.hostname || "Device",
        d.ip,
      ]);
  if (!rows.length) return "<p>No active network relationships observed.</p>";
  const list = compact ? rows.slice(0, 3) : rows,
    H = Math.max(220, list.length * 94 + 20);
  const node = (x, y, a, b) =>
    `<g transform="translate(${x},${y})"><title>${esc(a)} · ${esc(b)}</title><rect x="-77" y="-31" width="154" height="62" rx="11"/><text y="-4">${esc(String(a || "Unknown").slice(0, 18))}</text><text class="sub" y="16">${esc(b)}</text></g>`;
  const vertical =
    innerWidth < 700 || (compact && innerWidth < 1410 && innerWidth > 1050);
  if (vertical) {
    const groups = list
      .map(([name, role, subnet, label, ip], i) => {
        const y = 50 + i * 186;
        return (
          `<path d="M173 ${y} H215 M292 ${y + 31} v30"/><path stroke-dasharray="5 5" d="M215 ${y + 92} H173"/>` +
          node(
            96,
            y,
            role === "Historical" ? "Past observation" : "This device",
            role === "Historical"
              ? "Link unknown"
              : state.preferred || "No routed IP",
          ) +
          node(292, y, name, role) +
          node(292, y + 92, "Subnet", subnet || "Unknown") +
          node(96, y + 92, label, ip)
        );
      })
      .join("");
    return `<div class="map scroll" tabindex="0"><svg viewBox="0 0 388 ${list.length * 186}" text-anchor="middle" role="img" aria-label="Logical network associations">${groups}</svg></div><small>Dashed lines show inferred or historical associations, not physical connections.</small>`;
  }
  let edges = "",
    nodes = "";
  list.forEach(([name, role, subnet, label, ip], i) => {
    const y = ((i + 0.5) * H) / list.length;
    edges += `<path d="M161 ${H / 2} C190 ${H / 2} 180 ${y} 207 ${y} M361 ${y} H407"/><path stroke-dasharray="5 5" d="M561 ${y} H607"/>`;
    nodes +=
      node(284, y, name, role) +
      node(484, y, "Subnet", subnet || "Unknown") +
      node(684, y, label, ip);
  });
  return `<div class="map scroll" tabindex="0"><svg viewBox="0 0 768 ${H}" text-anchor="middle" role="img" aria-label="Logical network associations">${edges}${node(84, H / 2, "This device", state.preferred || "No routed IP")}${nodes}</svg></div><small>Solid lines show interface assignments. Dashed lines show inferred or historical associations, not physical connections.</small>`;
}
function interfaces() {
  const links = state.interfaces.filter(
    (l) =>
      ({
        All: true,
        Active: up(l),
        Inactive: !up(l),
        Physical: l.virtual === false,
        Virtual: l.virtual === true,
        VPN: isVPN(l),
      })[filter],
  );
  return card(
    "Network interfaces",
    table(
      [
        "Name",
        "Type",
        "Admin",
        "State",
        "IPv4 / prefix",
        "Subnet",
        "MAC",
        "Hardware",
        "VPN",
        "Default route",
      ],
      links.map((l) => [
        l.name,
        l.kind,
        l.up ? "Enabled" : "Disabled",
        l.state,
        addresses(l)
          .map((a) => a.ip + "/" + a.prefix)
          .join(", ") || "None",
        addresses(l)
          .map((a) => a.subnet)
          .join(", ") || "None",
        l.mac || "Unavailable",
        l.virtual == null ? "Unknown" : l.virtual ? "Virtual" : "Physical",
        isVPN(l) ? "Yes" : "No",
        state.defaults.some((r) => r.interface === l.name) ? "Yes" : "No",
      ]),
    ),
    `<select aria-label="Filter interfaces" id="filter">${["All", "Active", "Inactive", "Physical", "Virtual", "VPN"].map((f) => `<option ${filter === f ? "selected" : ""}>${f}</option>`).join("")}</select>`,
  );
}
function routing() {
  const routes = (rs) =>
    table(
      [
        "Destination",
        "Gateway",
        "Interface",
        "Metric",
        "Source",
        "Table",
        "Type",
      ],
      rs.map((r) => [
        r.destination,
        r.gateway || "On link",
        r.interface,
        r.metric,
        r.source || "Automatic",
        r.table,
        r.kind,
      ]),
    );
  return (
    card("Default routes", routes(state.defaults)) +
    card(
      "Other routes",
      routes(
        state.routes.filter(
          (r) => !["default", "0.0.0.0/0"].includes(r.destination),
        ),
      ),
    ) +
    card(
      "Advanced routing",
      `<details><summary>Show policy rules</summary>${table(
        ["Priority", "Table", "Selectors"],
        state.rules.map((r) => [
          r.priority,
          r.table,
          JSON.stringify(r.selectors),
        ]),
      )}</details>`,
    )
  );
}
function progress(job) {
  if (!job) return "<small>No operation started.</small>";
  const elapsed = Math.max(
    0,
    Math.floor(
      ((job.finished_at ? Date.parse(job.finished_at) : Date.now()) -
        Date.parse(job.created_at)) /
        1000,
    ),
  );
  return `<div class="line" role="status">${badge(job.state.replace("_", " "), active(job) ? "blue" : job.state === "completed" ? "good" : "warn")}${elapsed}s · ${date(job.created_at)} ${esc(job.error || "")}${active(job) ? '<button id="cancel">Cancel</button>' : ""}</div>`;
}
function inventory() {
  const rows = (last?.result || []).map((d) => [
    d.ip,
    d.hostname || "Unknown",
    d.mac || "Unavailable",
    d.locally_administered ? "Local address" : d.vendor || "Unknown",
    last.interface,
    d.is_local ? "This device" : d.is_gateway ? "Gateway" : "Unknown",
    date(d.observed_at),
    "Nmap",
  ]);
  const shown = rows
    .filter((r) => r.join(" ").toLowerCase().includes(query.toLowerCase()))
    .sort(
      (a, b) =>
        dir *
        String(a[sort]).localeCompare(String(b[sort]), undefined, {
          numeric: true,
        }),
    );
  return table(
    [
      "IPv4",
      "Hostname",
      "MAC",
      "Manufacturer",
      "Interface",
      "Role",
      "Observed",
      "Source",
    ],
    shown,
    last ? "No matching observations." : "No completed scans.",
    true,
  );
}
function devices() {
  if (!ranges.some((r) => r.cidr === selected))
    selected = ranges[0]?.cidr || "";
  return (
    card(
      "Discover devices",
      `<p>Choose a local network you have permission to inspect.</p>
 ${
   ranges.length
     ? `<label>Local subnet <select id="range" ${active(scanJob) ? "disabled" : ""}>${ranges.map((r) => `<option value="${esc(r.cidr)}" ${r.cidr === selected ? "selected" : ""}>${esc(r.cidr)} · ${esc(r.interface)}</option>`).join("")}</select></label>
 <label><input id="authorize" type="checkbox"> I am authorized to scan this subnet.</label>
 <button class="primary" id="scan" disabled>Start scan</button>`
     : '<p class="muted">No eligible subnet. Start the service with --allow-subnet for a connected private network.</p>'
 }${progress(scanJob)}`,
    ) +
    card(
      "Device inventory",
      `<p class="muted">Historical observations do not establish current availability.</p><div class="line"><select id="previous" aria-label="Previous results">${historyRows
        .filter((j) => j.state === "completed")
        .map(
          (j) =>
            `<option value="${j.id}" ${last?.id === j.id ? "selected" : ""}>${esc(j.cidr)} · ${date(j.finished_at)}</option>`,
        )
        .join(
          "",
        )}</select><input id="search" type="search" aria-label="Search devices" placeholder="Search devices" value="${esc(query)}"></div><div id="inventory">${inventory()}</div>`,
      '<button id="reload">Refresh results</button>',
    )
  );
}
function diagnostics() {
  const r = diag?.result;
  const probes = [
    ...(r?.gateways || []),
    ...(r?.internet ? [r.internet] : []),
    ...(r?.resolvers || []),
  ];
  const type = (p) =>
    r.gateways.includes(p) ? "Gateway" : p === r.internet ? "Internet" : "DNS";
  return (
    card(
      "DNS servers",
      pair("Configured", state.dns.join(", ") || "Unavailable") +
        pair("Upstream", state.upstream_dns?.join(", ") || "Unavailable"),
    ) +
    card(
      "Connectivity tests",
      `<p>Check each configured DNS server and router. Internet testing needs an operator-configured IPv4 target.</p>${progress(diag)}
 ${r ? `<p>${r.gateways.some((p) => p.ok) ? "Your router is responding. " : ""}${r.internet?.ok ? "Internet connectivity confirmed." : r.internet ? "Internet connectivity could not be confirmed. Echo requests may be filtered." : "Internet connection untested."}</p>` : ""}
 ${table(
   ["Check", "Target", "Result", "Protocol", "Elapsed", "Attempts"],
   probes.map((p) => [
     type(p),
     p.target,
     verdict(p),
     p.protocol_ms == null ? "Unavailable" : p.protocol_ms + " ms",
     p.latency_ms + " ms",
     p.attempts.map((a) => a.outcome.replaceAll("_", " ")).join(" → "),
   ]),
   "No test results yet.",
 )}
 ${(r?.advice || []).map((a) => `<p>${esc(a)}</p>`).join("")}${probes
   .filter((p) => !p.ok || p.intermittent)
   .map((p) => pair(p.target, p.detail))
   .join("")}`,
      `<button id="run" class="primary" ${active(diag) ? "disabled" : ""}>Run diagnostics</button>`,
    )
  );
}
function settings() {
  const number = (k, name, min, max) =>
    `<label>${name}<input name="${k}" type="number" min="${min}" max="${max}" value="${esc(prefs[k])}" required></label>`;
  const check = (k, name) =>
    `<label>${name}<input name="${k}" type="checkbox" ${prefs[k] ? "checked" : ""}></label>`;
  return card(
    "Preferences",
    `<form id="settings">
 ${number("interval", "Snapshot refresh (seconds, 0 for manual)", 0, 3600)}
 ${number("probe", "Diagnostic timeout per probe (seconds)", 1, 10)}
 ${number("retries", "Additional attempts", 0, 4)}
 ${number("timeout", "Discovery timeout (seconds)", 1, 120)}
 ${number("retention", "Keep results (seconds, capped by server)", 1, 3600)}
 ${check("reverse", "Look up hostnames using DNS")}${check("mdns", "Try local multicast DNS")}${check("vendor", "Show offline manufacturer hints")}
 <label>Theme<select name="theme"><option value="light">Light</option><option value="dark" ${prefs.theme === "dark" ? "selected" : ""}>Dark</option></select></label>
 <small>Changes apply to future operations. Name lookups may disclose device addresses to DNS servers or local peers. Only preferences are saved in this browser.</small>
 <div><button class="primary">Save settings</button></div></form>`,
  );
}
function render() {
  const p = page();
  document.querySelectorAll("nav a").forEach((a) => {
    a.removeAttribute("aria-current");
    if (a.hash === "#" + p) a.setAttribute("aria-current", "page");
  });
  $("h1").textContent = pages[p];
  if (!state && p !== "settings") return;
  $("#page").innerHTML = {
    overview,
    interfaces,
    devices,
    diagnostics,
    settings,
    routing,
    topology: () => card("Logical network map", map()),
  }[p]();
}
function schedule() {
  clearTimeout(timer);
  if (prefs.interval > 0)
    timer = setTimeout(
      () => {
        if (
          document.hidden ||
          page() === "settings" ||
          $("#authorize")?.checked ||
          $("#page").contains(document.activeElement)
        )
          schedule();
        else refresh();
      },
      Math.max(10, prefs.interval) * 1000,
    );
}
async function refresh() {
  if (busy) return;
  busy = true;
  $("#refresh").disabled = true;
  $("#error").textContent = "";
  try {
    const [status, jobs] = await Promise.all([
      api(net + "status"),
      api(paths.discovery),
    ]);
    if (
      state &&
      !active(diag) &&
      JSON.stringify([state.addresses, state.defaults, state.dns]) !==
        JSON.stringify([
          status.snapshot.addresses,
          status.snapshot.defaults,
          status.snapshot.dns,
        ])
    )
      diag = null;
    state = status.snapshot;
    summary = status.summary;
    tunnels = status.vpn_interfaces;
    ranges = status.subnets;
    historyRows = jobs;
    last = jobs.find((j) => j.state === "completed");
    scanJob = jobs.find(active) || jobs[0];
    $("#stamp").textContent = "Updated " + date(state.observed_at);
    if (active(scanJob)) watch(scanJob);
    render();
  } catch (e) {
    fail(e);
    if (!state)
      $("#page").textContent = "Local service unavailable. Try Refresh.";
  } finally {
    busy = false;
    $("#refresh").disabled = false;
    schedule();
  }
}
const polling = new Set();
async function watch(job) {
  if (polling.has(job.id)) return;
  polling.add(job.id);
  try {
    while (active(job)) {
      await new Promise((resolve) => setTimeout(resolve, 1200));
      if ((job.kind === "discovery" ? scanJob : diag)?.id !== job.id) return;
      job = await api(paths[job.kind] + "/" + job.id);
      if (job.kind === "discovery") scanJob = job;
      else diag = job;
      if (
        page() === (job.kind === "discovery" ? "devices" : "diagnostics") ||
        page() === "overview"
      )
        render();
    }
    if (job.kind === "discovery") await refresh();
  } catch (e) {
    fail(e);
    if (job.kind === "diagnostics") diag = null;
    else scanJob = null;
    render();
  } finally {
    polling.delete(job.id);
  }
}
$("nav").innerHTML = Object.entries(pages)
  .map(([k, name]) => `<a href="#${k}">${icon(k)}${esc(name)}</a>`)
  .join("");
$("#theme").innerHTML = icon("theme");
$("#refresh").insertAdjacentHTML("afterbegin", icon("refresh"));
$("#theme").onclick = () => {
  prefs.theme = prefs.theme === "dark" ? "light" : "dark";
  theme();
  if (page() === "settings") render();
};
$("#refresh").onclick = refresh;
window.onhashchange = () => {
  note("");
  render();
  $("#main").focus();
  window.scrollTo(0, 0);
};
$("#page").oninput = ({ target: t }) => {
  if (t.id === "search") {
    query = t.value;
    $("#inventory").innerHTML = inventory();
  }
};
$("#page").onchange = ({ target: t }) => {
  if (t.id === "filter") {
    filter = t.value;
    render();
  }
  if (t.id === "range") {
    selected = t.value;
    render();
  }
  if (t.id === "authorize") $("#scan").disabled = !t.checked || active(scanJob);
  if (t.id === "previous") {
    last = historyRows.find((j) => j.id === t.value);
    render();
  }
};
$("#page").onsubmit = (e) => {
  e.preventDefault();
  for (const field of e.target.elements)
    if (field.name)
      prefs[field.name] =
        field.type === "checkbox"
          ? field.checked
          : field.type === "number"
            ? field.valueAsNumber
            : field.value;
  theme();
  schedule();
  note("Preferences saved. Automatic refresh has a 10-second minimum.");
};
$("#page").onclick = async (e) => {
  const button = e.target.closest("button");
  if (!button) return;
  const id = button.id;
  if (button.dataset.sort !== undefined) {
    const n = Number(button.dataset.sort);
    dir = n === sort ? -dir : 1;
    sort = n;
    $("#inventory").innerHTML = inventory();
    $(`[data-sort="${n}"]`).focus();
    return;
  }
  if (id === "reload") return refresh();
  if (!["run", "scan", "cancel"].includes(id)) return;
  button.disabled = true;
  $("#error").textContent = "";
  try {
    if (id === "cancel") {
      const j = page() === "devices" ? scanJob : diag;
      const result = await api(paths[j.kind] + "/" + j.id, "DELETE");
      if (j.kind === "discovery") scanJob = result;
      else diag = result;
    } else if (id === "run") {
      diag = await api(paths.diagnostics, "POST", {
        probe_timeout: prefs.probe,
        retries: prefs.retries,
        timeout: 120,
      });
      watch(diag);
    } else if ($("#authorize").checked) {
      scanJob = await api(paths.discovery, "POST", {
        cidr: selected,
        authorized: true,
        timeout: prefs.timeout,
        reverse_dns: prefs.reverse,
        mdns: prefs.mdns,
        manufacturer: prefs.vendor,
        retention: prefs.retention,
      });
      watch(scanJob);
    }
    render();
  } catch (err) {
    fail(err);
    button.disabled = false;
  }
};
render();
refresh();
