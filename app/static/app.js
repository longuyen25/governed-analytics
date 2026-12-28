// Every figure on every page comes from figure(), which asks the API for a named metric.
// There is no arithmetic on business numbers here, only on pixels.

const app = document.getElementById("app");
const state = { me: null, catalog: null };

function h(tag, props = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "style") Object.assign(el.style, v);
    else if (v !== false && v != null) el.setAttribute(k, v === true ? "" : v);
  }
  el.append(...children.flat().filter((c) => c != null && c !== false));
  return el;
}
function s(tag, props = {}, text) {
  const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(props)) el.setAttribute(k, v);
  if (text != null) el.textContent = text;
  return el;
}

async function api(path, body, method) {
  const res = await fetch(`/api/${path}`, {
    method: method ?? (body ? "POST" : "GET"),
    headers: body ? { "Content-Type": "application/json" } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (res.status === 401 && state.me) { state.me = null; signIn(); }
  if (!res.ok) throw new Error(typeof data.detail === "string" ? data.detail : "That request was not accepted.");
  return data;
}
const figure = (metric, start, end = start, more = {}) => api("query", { metric, start, end, ...more });

// --- months ---
const NAMES = "January February March April May June July August September October November December".split(" ");
const shift = (m, n) => {
  const t = Number(m.slice(0, 4)) * 12 + Number(m.slice(5)) - 1 + n;
  return `${Math.floor(t / 12)}-${String((t % 12) + 1).padStart(2, "0")}`;
};
const monthName = (m) => `${NAMES[Number(m.slice(5)) - 1]} ${m.slice(0, 4)}`;
const shortMonth = (m) => `${NAMES[Number(m.slice(5)) - 1].slice(0, 3)} ${m.slice(0, 4)}`;

// --- pieces ---
function define(result, period) {
  const info = state.catalog.metrics[result.metric];
  return h("button", {
    class: "define", type: "button", title: "See the definition and query",
    onclick: () => {
      const box = document.getElementById("definition");
      box.replaceChildren(
        h("h2", { id: "definition-title" }, info.label), h("p", {}, info.description),
        h("p", { class: "soft small" }, `Period: ${period}. Covers ${result.scope}.`),
        h("pre", { tabindex: 0 }, result.sql),
        h("button", { class: "plain", type: "button", onclick: () => box.close() }, "Close"));
      box.showModal();
    },
  }, info.label);
}
const tile = (result, period) =>
  h("div", { class: "figure" }, define(result, period), h("strong", {}, result.rows[0]?.text ?? "no data"), h("span", { class: "soft small" }, period));

// A column with no heading holds bars. Small screens hide it, since the figures are beside it.
const table = (heads, rows, numeric = [heads.length - 1]) => {
  const kind = (i) => (heads[i] === "" ? "bars" : numeric.includes(i) ? "num" : null);
  return (
  h("div", { class: "scroll" }, h("table", {},
    h("thead", {}, h("tr", {}, heads.map((t, i) => h("th", { class: kind(i), scope: "col" }, t)))),
    h("tbody", {}, rows.map((r) => h("tr", { class: r.total ? "total" : null }, r.cells.map((c, i) => h("td", { class: kind(i) }, c))))))));
};

function bar(value, max, tick) {
  const pct = (v) => `${Math.min(100, (Math.abs(v) / max) * 100)}%`;
  return h("div", { class: "track", "aria-hidden": "true" }, h("i", { style: { left: 0, width: pct(value) } }), tick != null && h("b", { style: { left: `calc(${pct(tick)} - 1px)` } }));
}
function diverging(value, max) {
  const width = `${(Math.abs(value) / max) * 50}%`;
  return h("div", { class: "track", "aria-hidden": "true" }, h("i", { class: value < 0 ? "down" : null, style: { width, left: value < 0 ? `calc(50% - ${width})` : "50%" } }), h("b", { style: { left: "50%", width: "1px", opacity: .4 } }));
}
const biggest = (rows) => Math.max(1, ...rows.map((r) => Math.abs(r.value ?? 0)));

function niceTop(max) {
  const p = 10 ** Math.floor(Math.log10(max || 1));
  return [1, 2, 2.5, 5, 10].map((n) => n * p).find((n) => n >= max);
}
const axis = (v) => (v >= 1000 ? `$${v / 1000}k` : `$${v}`);

function chart(rows, kind, label) {
  const holder = h("div", { class: "chart" });
  const tip = h("div", { class: "tip", hidden: true });
  function draw() {
    const W = holder.clientWidth || 600, H = 230, L = 48, R = 14, T = 12, B = 26;
    const top = niceTop(biggest(rows)), step = (W - L - R) / (kind === "line" ? Math.max(1, rows.length - 1) : rows.length);
    const x = (i) => L + step * (kind === "line" ? i : i + 0.5), y = (v) => H - B - (v / top) * (H - T - B);
    const svg = s("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": label });
    for (const f of [0, 0.5, 1]) {
      svg.append(s("line", { class: "grid", x1: L, x2: W - R, y1: y(top * f), y2: y(top * f) }), s("text", { x: L - 8, y: y(top * f) + 4, "text-anchor": "end" }, axis(top * f)));
    }
    const every = Math.ceil(rows.length / Math.max(1, Math.floor((W - L) / 90)));
    rows.forEach((r, i) => { if (i % every === 0) svg.append(s("text", { x: x(i), y: H - 6, "text-anchor": kind === "line" && i === 0 ? "start" : "middle" }, shortMonth(r.month))); });
    const cross = s("line", { class: "cross", y1: T, y2: H - B, visibility: "hidden" });
    if (kind === "line") {
      svg.append(cross, s("polyline", { class: "path", points: rows.map((r, i) => `${x(i)},${y(r.value)}`).join(" ") }));
      if (rows.length) svg.append(s("circle", { class: "dot", r: 5, cx: x(rows.length - 1), cy: y(rows.at(-1).value) }));
    } else {
      const w = Math.min(48, step - 6);
      rows.forEach((r, i) => svg.append(s("rect", { class: "column", x: x(i) - w / 2, y: y(r.value), width: w, height: Math.max(0, y(0) - y(r.value)), rx: 3 })));
    }
    svg.addEventListener("pointermove", (e) => {
      const at = e.clientX - svg.getBoundingClientRect().left;
      const i = Math.max(0, Math.min(rows.length - 1, Math.round((at - x(0)) / step)));
      if (!rows[i]) return;
      tip.hidden = false;
      tip.textContent = `${monthName(rows[i].month)}: ${rows[i].text}`;
      tip.style.left = `${Math.max(0, Math.min(W - tip.offsetWidth, x(i) - tip.offsetWidth / 2))}px`;
      if (kind === "line") { cross.setAttribute("x1", x(i)); cross.setAttribute("x2", x(i)); cross.setAttribute("visibility", "visible"); }
    });
    svg.addEventListener("pointerleave", () => { tip.hidden = true; cross.setAttribute("visibility", "hidden"); });
    holder.replaceChildren(svg, tip);
  }
  new ResizeObserver(draw).observe(holder);
  return h("div", {}, holder, h("details", {}, h("summary", {}, "Show as a table"), table(["Month", label], rows.map((r) => ({ cells: [monthName(r.month), r.text] })))));
}

const card = (title, ...body) => h("section", { class: "card" }, h("h2", {}, title), ...body);
function picker(label, options, value, onpick) {
  const el = h("select", { onchange: (e) => onpick(e.target.value) }, options.map(([v, t]) => h("option", { value: v, selected: v === value }, t)));
  return h("label", { class: "small soft" }, `${label} `, el);
}

// --- pages ---
async function overview(pick) {
  const last = state.catalog.data_through, month = pick ?? last, when = monthName(month);
  const lines = ["opening_mrr", "new_mrr", "expansion_mrr", "reactivation_mrr", "contraction_mrr", "churn_mrr", "closing_mrr", "tie_out_gap"];
  const [tiles, trend, ties, products] = await Promise.all([
    Promise.all(["closing_mrr", "arr", "active_customers", "net_revenue_retention", "gross_revenue_retention"].map((m) => figure(m, month))),
    figure("closing_mrr", "2023-01", last, { dimensions: ["month"] }),
    Promise.all(lines.map((m) => figure(m, month))),
    figure("closing_mrr", month, month, { dimensions: ["product"], sort: "highest" }),
  ]);
  const max = biggest(ties.slice(1, 6).map((t) => t.rows[0]));
  const months = [];
  for (let m = last; m >= "2024-01"; m = shift(m, -1)) months.push([m, monthName(m)]);
  return ["Revenue overview", picker("Month", months, month, (v) => show(overview, v)), [
    h("div", { class: "figures" }, tiles.map((t) => tile(t, when))),
    card("MRR by month", chart(trend.rows, "line", "MRR")),
    h("div", { class: "columns" },
      card(`What changed in ${when}`, table(["Line", "", "MRR"], ties.map((t, i) => ({
        total: i === 0 || i >= 6, cells: [define(t, when), i > 0 && i < 6 ? diverging(t.rows[0].value ?? 0, max) : "", t.rows[0].text] })))),
      card(`MRR by product, ${when}`, table(["Product", "", "MRR"], products.rows.map((r) => ({ cells: [r.product, bar(r.value, biggest(products.rows)), r.text] })))))]];
}

async function attainment(pick) {
  const last = state.catalog.data_through, quarters = [];
  for (let m = shift(last, -2); m >= "2024-01"; m = shift(m, -3)) quarters.push([m, `Q${Math.ceil(Number(m.slice(5)) / 3)} ${m.slice(0, 4)}`]);
  const start = pick ?? quarters[0][0], end = shift(start, 2), when = quarters.find(([m]) => m === start)[1];
  const [tiles, sold, target, rate] = await Promise.all([
    Promise.all(["sold_mrr", "target_mrr", "attainment"].map((m) => figure(m, start, end))),
    ...["sold_mrr", "target_mrr", "attainment"].map((m) => figure(m, start, end, { dimensions: ["rep"] })),
  ]);
  const by = (res) => Object.fromEntries(res.rows.map((r) => [r.rep, r]));
  const [so, ta] = [by(sold), by(target)], max = biggest([...sold.rows, ...target.rows]);
  const rows = [...rate.rows].sort((a, b) => (b.value ?? 0) - (a.value ?? 0));
  return ["Target attainment", picker("Quarter", quarters, start, (v) => show(attainment, v)), [
    h("div", { class: "figures" }, tiles.map((t) => tile(t, when))),
    card(`Sold against target by rep, ${when}`,
      h("p", { class: "soft small bars", style: { width: "auto" } }, "The bar is MRR sold. The upright line is the target."),
      table(["Rep", "", "Sold", "Target", "Attainment"], rows.map((r) => ({
        cells: [r.rep, bar(so[r.rep]?.value ?? 0, max, ta[r.rep]?.value ?? 0), so[r.rep]?.text ?? "$0.00", ta[r.rep]?.text ?? "none", r.text] })), [2, 3, 4]))]];
}

async function renewals(pick) {
  const last = state.catalog.data_through, n = Number(pick ?? 3), start = shift(last, 1), end = shift(last, n);
  const when = `${monthName(start)} to ${monthName(end)}`, year = [shift(last, -11), last];
  const reps = state.me.role !== "rep"; // a rep sees one name, so the column says nothing
  const [mrr, count, rate, months, accounts] = await Promise.all([
    figure("renewals_due_mrr", start, end), figure("renewals_due_count", start, end), figure("renewal_rate", ...year),
    figure("renewals_due_mrr", start, end, { dimensions: ["month"] }),
    figure("renewals_due_mrr", start, end, { dimensions: reps ? ["account", "rep", "month"] : ["account", "month"], filters: { outcome: ["Upcoming"] }, sort: "highest", limit: 25 }),
  ]);
  return ["Renewals", picker("Looking ahead", [["3", "3 months"], ["6", "6 months"], ["12", "12 months"]], String(n), (v) => show(renewals, v)), [
    h("div", { class: "figures" }, tile(mrr, when), tile(count, when), tile(rate, `${monthName(year[0])} to ${monthName(year[1])}`)),
    card("MRR up for renewal by month", chart(months.rows, "column", "MRR up for renewal")),
    card("Largest renewals coming up", accounts.rows.length
      ? table(["Account", ...(reps ? ["Rep"] : []), "Term ends", "MRR"], accounts.rows.map((r) => ({ cells: [r.account, ...(reps ? [r.rep] : []), monthName(r.month), r.text] })))
      : h("p", { class: "soft" }, "Nothing is up for renewal in this period."))]];
}

const PAGES = { "/": ["Overview", overview], "/attainment": ["Attainment", attainment], "/renewals": ["Renewals", renewals] };

let latest = 0;
async function show(build, pick) {
  const turn = ++latest, main = document.querySelector("main");
  main.setAttribute("aria-busy", "true");
  try {
    const [title, control, body] = await build(pick);
    if (turn !== latest) return;
    document.title = `${title} | Northwind Kitchens`;
    const picking = document.activeElement?.matches(".title select");
    main.replaceChildren(h("div", { class: "title" }, h("div", {}, h("h1", {}, title), h("p", { class: "soft" }, `Covers ${state.me.scope}`)), control), ...body);
    if (picking) main.querySelector(".title select").focus();
  } catch (e) {
    if (turn === latest && state.me) main.replaceChildren(h("p", { role: "alert" }, `This page could not load. ${e.message}`));
  }
  main.removeAttribute("aria-busy");
}

function go(to, push = true) {
  path = to;
  if (push) history.pushState({}, "", path);
  document.querySelectorAll("nav a").forEach((a) => a.getAttribute("href") === path ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current"));
  show((PAGES[path] ?? PAGES["/"])[1]);
}
let path = location.pathname;
addEventListener("popstate", () => {
  if (state.me && location.pathname !== path) go(location.pathname, false); // ignore jumps to #ask
});

// --- assistant ---
function assistant() {
  const log = h("div", { class: "log", "aria-live": "polite", tabindex: 0, role: "region", "aria-label": "Answers" });
  const input = h("input", { "aria-label": "Your question", placeholder: "Ask about revenue", maxlength: 500, autocomplete: "off" });
  const send = h("button", { class: "primary" }, "Ask");
  async function ask(question) {
    if (!question || send.disabled) return;
    send.disabled = true;
    const box = h("div", { class: "reply" }, h("p", { class: "asked" }, question), h("p", { class: "soft" }, "Looking it up"));
    log.prepend(box);
    log.scrollTop = 0;
    try {
      const r = await api("ask", { question });
      box.replaceChildren(h("p", { class: "asked" }, question), h("p", { class: r.status === "refused" ? "refused" : null }, r.text),
        ...r.tables.map((t) => h("div", {}, h("h3", {}, t.title), table(t.columns, t.rows.map((cells) => ({ cells }))))),
        ...(r.not_verified.length ? [h("div", { class: "note" }, h("strong", {}, "Not verified"), h("ul", {}, r.not_verified.map((n) => h("li", {}, n))))] : []),
        ...(r.blocked.length ? [h("p", { class: "note" }, `The checker rejected figures no query returned: ${r.blocked.join(", ")}. The wording above was rebuilt from the data.`)] : []),
        ...(r.definition ? [h("p", { class: "soft small" }, `${r.definition} Covers ${r.scope}.`)] : []),
        ...(r.sql.length ? [h("details", {}, h("summary", {}, "Show the queries"), h("pre", { tabindex: 0 }, r.sql.join("\n\n")))] : []));
      input.value = "";
    } catch (e) {
      box.replaceChildren(h("p", { class: "asked" }, question), h("p", { role: "alert" }, e.message));
    }
    send.disabled = false;
  }
  const ideas = ["Why did revenue change in March?", "Top 5 accounts by MRR", "What is Bram Oakes's MRR?"];
  return h("aside", { class: "card", id: "ask" },
    h("h2", {}, "Ask a question"),
    h("form", { class: "ask", onsubmit: (e) => { e.preventDefault(); ask(input.value.trim()); } }, input, send),
    h("div", { class: "ideas" }, ideas.map((q) => h("button", { class: "plain small", type: "button", onclick: () => ask(q) }, q))),
    log,
    h("p", { class: "soft small" }, state.me.planner === "claude" ? "Answered by Claude, checked against the data." : "Offline mode: answers come from fixed rules, not an AI model."));
}

// --- shell ---
async function signIn() {
  document.title = "Sign in | Northwind Kitchens";
  const down = () => app.replaceChildren(h("p", { class: "signin", role: "alert" }, "The demo is not responding. Reload to try again."));
  let users;
  try { users = await api("demo-users"); } catch { return down(); }
  const pick = async (u) => {
    try { await api("session", { user_id: u.user_id }); } catch { return down(); }
    start();
  };
  const group = (role, title) => h("section", {}, h("h2", {}, title), h("div", { class: "people" },
    users.filter((u) => u.role === role).map((u) => h("button", { type: "button", onclick: () => pick(u) }, h("strong", {}, u.name), h("br"), h("span", { class: "soft small" }, `Sees ${role === "rep" ? "own accounts" : role === "manager" ? "own team" : u.scope}`)))));
  app.replaceChildren(h("div", { class: "signin" }, h("div", {}, h("h1", {}, "Northwind Kitchens revenue"),
    h("p", { class: "soft" }, "A demo on made-up data. Choose who to sign in as. This stands in for company sign-on.")),
    group("executive", "Executive"), group("manager", "Managers"), group("rep", "Reps")));
}

async function start() {
  try {
    state.me = await api("me");
    state.catalog = await api("catalog");
  } catch {
    // Either nobody is signed in, or the server is down. Sign-in tells us which.
    state.me = null;
    return signIn();
  }
  const link = ([path, [label]]) => h("a", { href: path, onclick: (e) => { if (e.metaKey || e.ctrlKey) return; e.preventDefault(); go(path); } }, label);
  app.replaceChildren(
    h("header", {}, h("div", { class: "bar" }, h("span", { class: "brand" }, "Northwind Kitchens"), h("nav", { "aria-label": "Pages" }, Object.entries(PAGES).map(link), h("a", { href: "#ask", class: "jump" }, "Ask")),
      h("div", { class: "person" }, h("span", {}, state.me.name, h("span", { class: "soft" }, ` (${state.me.role})`)),
        h("button", { class: "plain", type: "button", onclick: async () => { await api("session", null, "DELETE"); state.me = null; signIn(); } }, "Switch person")))),
    h("div", { class: "layout" }, h("main", {}), assistant()));
  go(location.pathname, false);
}
start();
