"use strict";
const $ = (s, r = document) => r.querySelector(s);
const content = $("#content");
const DAY = 86400000;
let offline = false;

/* ---------- small DOM helpers ---------- */
function el(tag, attrs, ...kids) {
  const e = document.createElement(tag);
  if (typeof attrs === "string") e.className = attrs;
  else if (attrs)
    for (const [k, v] of Object.entries(attrs)) {
      if (v === undefined || v === null || v === false) continue;
      if (k === "class") e.className = v;
      else if (k === "text") e.textContent = v;
      else if (k.startsWith("on")) e[k] = v;
      else e.setAttribute(k, v === true ? "" : v);
    }
  for (const k of kids.flat()) if (k !== null && k !== undefined && k !== false) e.append(k);
  return e;
}
function button(text, fn, cls) {
  const b = el("button", { type: "button", class: cls }, text);
  b.onclick = async () => {
    b.disabled = true;
    try {
      await fn(b);
    } catch (e) {
      toast(e.message, true);
    } finally {
      b.disabled = offline;
    }
  };
  return b;
}
function svg(d) {
  const s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  s.setAttribute("viewBox", "0 0 24 24");
  s.setAttribute("fill", "none");
  s.setAttribute("stroke", "currentColor");
  s.setAttribute("stroke-width", "1.6");
  s.setAttribute("stroke-linecap", "round");
  s.setAttribute("stroke-linejoin", "round");
  s.setAttribute("aria-hidden", "true");
  s.innerHTML = d;
  return s;
}
let toastTimer;
function toast(text, bad = false) {
  const t = $("#toast");
  t.textContent = text;
  t.className = "toast show" + (bad ? " bad" : "");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (t.className = "toast"), bad ? 6000 : 3000);
}

/* ---------- API ---------- */
async function api(path, method = "GET", body) {
  const r = await fetch("/api/" + path, {
    method,
    credentials: "same-origin",
    headers: { "X-Academic-Request": "1", "Content-Type": "application/json" },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (r.status === 401) {
    showLogin();
    throw Error("Please sign in again.");
  }
  if (r.status === 503 && r.headers.get("X-Folio-Offline")) throw Error("offline");
  if (!r.ok) {
    let msg = "Something went wrong (" + r.status + ").";
    try {
      const j = await r.json();
      if (typeof j.detail === "string") msg = j.detail;
      else if (Array.isArray(j.detail)) msg = j.detail.map((d) => d.msg).join("; ");
    } catch {}
    throw Error(msg);
  }
  if (method === "GET") setOffline(r.headers.get("X-Folio-Offline") ? r.headers.get("X-Folio-Saved") : null);
  return r.json();
}
function setOffline(savedAt) {
  offline = savedAt !== null;
  const bar = $("#offline");
  bar.hidden = !offline;
  if (offline) {
    bar.replaceChildren(
      el("strong", null, "Offline."),
      " Showing what was saved " + (savedAt ? ago(Number(savedAt) / 1000) : "earlier") + ". Changes are paused.",
    );
  }
}

/* ---------- dates ---------- */
const fmtDay = new Intl.DateTimeFormat("en-IN", { weekday: "short", day: "numeric", month: "short" });
const fmtLong = new Intl.DateTimeFormat("en-IN", { weekday: "long", day: "numeric", month: "long" });
const fmtTime = new Intl.DateTimeFormat("en-IN", { hour: "numeric", minute: "2-digit" });
const fmtMonth = new Intl.DateTimeFormat("en-IN", { month: "long", year: "numeric" });
function startOfDay(d) {
  const x = new Date(d);
  x.setHours(0, 0, 0, 0);
  return x;
}
function parseDue(s) {
  if (!s) return null;
  const d = s.length === 10 ? new Date(s + "T00:00:00") : new Date(s.replace(" ", "T"));
  return isNaN(d) ? null : { date: d, timed: s.length > 10 };
}
function dayDiff(d) {
  return Math.round((startOfDay(d) - startOfDay(new Date())) / DAY);
}
function when(s) {
  const p = parseDue(s);
  if (!p) return "";
  const n = dayDiff(p.date);
  let day =
    n === 0 ? "Today" : n === 1 ? "Tomorrow" : n === -1 ? "Yesterday" : n > 1 && n < 7 ? fmtDay.format(p.date).split(",")[0] : fmtDay.format(p.date).replace(/^\w+,?\s*/, "");
  return p.timed ? day + ", " + fmtTime.format(p.date) : day;
}
function whenCell(s, late) {
  const p = parseDue(s);
  const cls = "when" + (late ? " late" : "");
  if (!p) return el("span", cls, "No date");
  const [day, time] = p.timed ? [when(s).split(", ")[0], fmtTime.format(p.date)] : [when(s), ""];
  return el("span", cls, el("span", null, day), time ? el("span", "time", time) : "");
}
function isLate(i) {
  if (i.status === "overdue") return true;
  if (!["pending"].includes(i.status)) return false;
  const p = parseDue(i.deadline);
  if (!p) return false;
  return p.timed ? p.date < new Date() : dayDiff(p.date) < 0;
}
function ago(sec) {
  if (!sec) return "never";
  const s = Math.max(0, Date.now() / 1000 - Number(sec));
  if (s < 90) return "just now";
  if (s < 3600) return Math.round(s / 60) + " min ago";
  if (s < 86400) return Math.round(s / 3600) + " h ago";
  return Math.round(s / 86400) + " days ago";
}
function dayName(iso) {
  const p = parseDue(iso);
  if (!p) return iso;
  const n = dayDiff(p.date);
  return n === 0 ? "Today" : n === -1 ? "Yesterday" : fmtLong.format(p.date);
}
function offsetString() {
  const m = -new Date().getTimezoneOffset();
  const a = Math.abs(m);
  return (m >= 0 ? "+" : "-") + String(Math.floor(a / 60)).padStart(2, "0") + ":" + String(a % 60).padStart(2, "0");
}

/* ---------- navigation ---------- */
const ICONS = {
  today: '<circle cx="12" cy="12" r="4"/><path d="M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6l1.4 1.4M17 17l1.4 1.4M5.6 18.4 7 17M17 7l1.4-1.4"/>',
  tasks: '<path d="M9 6h11M9 12h11M9 18h11"/><path d="m3.5 6 1.2 1.2L7 5M3.5 12l1.2 1.2L7 11M3.5 18l1.2 1.2L7 17"/>',
  digests: '<path d="M6 3h9l4 4v14H6z"/><path d="M15 3v4h4M9 11h7M9 15h7M9 19h4"/>',
  search: '<circle cx="11" cy="11" r="6.5"/><path d="m20 20-4.4-4.4"/>',
  settings: '<path d="M4 7h10M18 7h2M4 17h4M12 17h8"/><circle cx="16" cy="7" r="2"/><circle cx="10" cy="17" r="2"/>',
};
const ROUTES = {
  today: ["Today", renderToday],
  tasks: ["Tasks", renderTasks],
  digests: ["Digests", renderDigests],
  search: ["Search", renderSearch],
  settings: ["Settings", renderSettings],
};
function buildNav() {
  const nav = $("#nav");
  nav.replaceChildren(
    ...Object.entries(ROUTES).map(([k, [name]]) => el("a", { href: "#" + k, "data-route": k }, svg(ICONS[k]), el("span", null, name))),
  );
}
function parseHash() {
  const [route, query] = location.hash.slice(1).split("?");
  return { route: ROUTES[route] ? route : "today", params: new URLSearchParams(query || "") };
}
let renderSeq = 0;
async function route() {
  const { route: r, params } = parseHash();
  const [name, fn] = ROUTES[r];
  for (const a of $("#nav").children) {
    if (a.dataset.route === r) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  }
  document.title = name + " · Folio";
  $("#title").textContent = name;
  $("#page").className = r === "tasks" ? "wide" : "";
  const seq = ++renderSeq;
  const frag = el("div");
  try {
    await fn(frag, params);
  } catch (e) {
    if (e.message === "Please sign in again.") return;
    frag.replaceChildren(
      el("p", "empty", e.message === "offline" || !navigator.onLine ? "This page isn't saved for offline reading. Today, Tasks and Digests are." : e.message),
    );
  }
  if (seq !== renderSeq) return;
  content.replaceChildren(...frag.childNodes);
  if (offline) for (const c of content.querySelectorAll("button,input,select,textarea")) c.disabled = true;
  hideSplash();
}
function hideSplash() {
  const s = $("#splash");
  if (!s || s.classList.contains("gone")) return;
  s.classList.add("gone");
  setTimeout(() => s.remove(), 400);
}
function sub(text) {
  return el("p", "sub", text);
}
function section(title, aside) {
  const s = el("section", "section");
  s.append(el("h2", null, title, aside || null));
  return s;
}

/* ---------- task rows ---------- */
const STATUS = { pending: "Open", overdue: "Overdue", completed: "Done", cancelled: "Cancelled", info: "Note" };
function taskRow(i, onSaved) {
  const late = isLate(i);
  const done = ["completed", "cancelled"].includes(i.status);
  const d = el("details", "task" + (done ? " done" : ""));
  d.id = "item-" + i.id;
  const meta = [i.subject, i.category].filter(Boolean).join(" · ");
  d.append(
    el(
      "summary",
      null,
      whenCell(i.deadline, late),
      el("div", null, el("div", "t-title", i.title), meta ? el("div", "t-meta", meta) : null),
      i.status === "info" ? el("span", "flag", "Note") : i.confidence === "ambiguous" && !i.manual ? el("span", "flag", "Check") : null,
    ),
  );
  d.addEventListener("toggle", () => {
    if (d.open && d.childElementCount === 1) d.append(taskBody(i, onSaved));
  });
  return d;
}
function taskBody(i, onSaved) {
  const body = el("div", "task-body");
  if (i.description) body.append(el("p", null, i.description));
  if (i.action) body.append(el("p", null, el("span", "k", "To do"), i.action));
  const refs = (i.refs || "").split(",").filter(Boolean);
  if (refs.length)
    body.append(el("p", null, el("span", "k", refs.length > 1 ? "From messages" : "From message"), ...refs.flatMap((id, n) => [n ? ", " : "", el("a", { href: "#search?id=" + id }, "#" + id)])));

  const form = el("form", "form-grid");
  const p = parseDue(i.deadline);
  const title = el("input", { type: "text", id: "t" + i.id, value: i.title, maxlength: 180, required: true });
  const date = el("input", { type: "date", id: "d" + i.id });
  const time = el("input", { type: "time", id: "h" + i.id });
  if (p) {
    const y = p.date;
    date.value = y.getFullYear() + "-" + String(y.getMonth() + 1).padStart(2, "0") + "-" + String(y.getDate()).padStart(2, "0");
    if (p.timed) time.value = String(y.getHours()).padStart(2, "0") + ":" + String(y.getMinutes()).padStart(2, "0");
  }
  const status = el("select", { id: "s" + i.id }, ...Object.entries(STATUS).map(([v, n]) => new Option(n, v, false, v === i.status)));
  const cal = el("input", { type: "checkbox", id: "c" + i.id });
  form.append(
    el("label", { for: title.id }, "Title"),
    title,
    el("div", "pair", el("div", null, el("label", { for: date.id }, "Date"), date), el("div", null, el("label", { for: time.id }, "Time (optional)"), time)),
    el("label", { for: status.id }, "Status"),
    status,
    el("label", { class: "check" }, cal, "Confirm this date for Google Calendar"),
  );
  const save = el("button", { class: "primary" }, "Save");
  const quick = done(i) ? null : button("Mark done", async () => {
    await api("items/" + i.id, "PUT", { title: i.title, deadline: i.deadline, status: "completed", confirm_calendar: false });
    toast("Marked done.");
    onSaved();
  });
  form.append(el("div", "buttons", save, quick));
  form.onsubmit = async (e) => {
    e.preventDefault();
    save.disabled = true;
    try {
      const deadline = date.value ? (time.value ? date.value + "T" + time.value + ":00" + offsetString() : date.value) : null;
      await api("items/" + i.id, "PUT", { title: title.value.trim(), deadline, status: status.value, confirm_calendar: cal.checked });
      toast("Saved.");
      onSaved();
    } catch (err) {
      toast(err.message, true);
    } finally {
      save.disabled = false;
    }
  };
  body.append(form);
  return body;
}
function done(i) {
  return ["completed", "cancelled"].includes(i.status);
}

/* ---------- Today ---------- */
async function renderToday(p) {
  const t = await api("today");
  p.append(sub(fmtLong.format(new Date())));

  const soon = t.items.filter((i) => {
    const d = parseDue(i.deadline);
    return isLate(i) || (d && dayDiff(d.date) <= 7);
  });
  const due = section("Due this week", el("a", { href: "#tasks" }, "All tasks"));
  if (!soon.length) due.append(el("p", "empty", t.items.length ? "Nothing due in the next seven days." : "No open tasks."));
  else due.append(el("div", "tasks", soon.map((i) => taskRow(i, route))));
  p.append(due);

  const dg = section("Latest digest", t.digest ? el("small", null, digestWhen(t.digest.day)) : null);
  if (t.digest) {
    const body = el("div", "digest clip", t.digest.body);
    dg.append(body, el("p", null, el("a", { href: "#digests" }, "Read all digests")));
  } else dg.append(el("p", "empty", "The first digest arrives after your next scheduled run."));
  p.append(dg);

  const conn = t.connection === "connected";
  const line = el(
    "p",
    "status-line",
    el("span", null, el("span", "dot " + (conn ? "ok" : "bad")), conn ? "WhatsApp connected" : "WhatsApp " + (t.connection || "offline")),
    el("span", null, t.groups === 1 ? "1 group followed" : t.groups + " groups followed"),
  );
  if (t.failures) line.append(el("a", { href: "#settings", class: "warn" }, t.failures + " failed — retry in Settings"));
  if (t.errors.length) line.append(el("a", { href: "#settings", class: "warn" }, "Service error — see Settings"));
  if (!t.groups) line.append(el("a", { href: "#settings" }, "Choose groups to follow"));
  p.append(line);
}

/* ---------- Tasks ---------- */
const taskView = { mode: "list", filter: "open", month: (() => { const d = new Date(); d.setDate(1); return d; })() };
async function renderTasks(p) {
  const all = await api("items");
  const tabs = (opts, key, cb) =>
    el(
      "div",
      { class: "tabs", role: "group" },
      opts.map(([v, n]) => {
        const b = el("button", { type: "button", "aria-pressed": String(taskView[key] === v) }, n);
        b.onclick = () => {
          taskView[key] = v;
          cb();
        };
        return b;
      }),
    );
  const open = all.filter((i) => !done(i));
  p.append(sub(open.length === 1 ? "1 open task" : open.length + " open tasks"));
  p.append(
    el(
      "div",
      "toolbar",
      tabs([["list", "List"], ["month", "Month"]], "mode", route),
      taskView.mode === "list" ? tabs([["open", "Open"], ["done", "Done"], ["all", "All"]], "filter", route) : null,
    ),
  );
  if (taskView.mode === "month") return month(p, all);

  const list = all.filter((i) => (taskView.filter === "open" ? !done(i) : taskView.filter === "done" ? done(i) : true));
  if (!list.length) {
    p.append(el("p", "empty", taskView.filter === "open" ? "Nothing open. New tasks appear here as messages are read." : "Nothing here yet."));
    return;
  }
  const groups = [
    ["Overdue", (i) => isLate(i)],
    ["This week", (i) => { const d = parseDue(i.deadline); return d && dayDiff(d.date) <= 7; }],
    ["Later", (i) => !!parseDue(i.deadline)],
    ["No date", () => true],
  ];
  const seen = new Set();
  for (const [name, test] of groups) {
    const g = list.filter((i) => !seen.has(i.id) && test(i));
    if (!g.length) continue;
    g.forEach((i) => seen.add(i.id));
    p.append(el("h3", "daylabel" + (name === "Overdue" ? " late" : ""), name + " · " + g.length), el("div", "tasks", g.map((i) => taskRow(i, route))));
  }
}
function month(p, all) {
  const m = taskView.month;
  const head = el(
    "div",
    "month-head",
    el("h2", null, fmtMonth.format(m)),
    el(
      "div",
      "buttons",
      button("Previous", () => { m.setMonth(m.getMonth() - 1); route(); }, "quiet"),
      button("This month", () => { const d = new Date(); d.setDate(1); taskView.month = d; route(); }, "quiet"),
      button("Next", () => { m.setMonth(m.getMonth() + 1); route(); }, "quiet"),
    ),
  );
  const grid = el("div", { class: "month", role: "grid" });
  for (const d of ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]) grid.append(el("div", "dow", d));
  const first = new Date(m);
  const start = new Date(first);
  start.setDate(1 - ((first.getDay() + 6) % 7));
  const byDay = {};
  for (const i of all) {
    const d = parseDue(i.deadline);
    if (!d || i.status === "cancelled") continue;
    (byDay[startOfDay(d.date).getTime()] ||= []).push(i);
  }
  for (let n = 0; n < 42; n++) {
    const d = new Date(start);
    d.setDate(start.getDate() + n);
    if (n === 35 && d.getMonth() !== m.getMonth()) break;
    const items = byDay[startOfDay(d).getTime()] || [];
    const cell = el("div", "cell" + (d.getMonth() !== m.getMonth() ? " out" : "") + (dayDiff(d) === 0 ? " today" : ""), el("span", "num", String(d.getDate())));
    for (const i of items) cell.append(el("a", { class: "ev" + (isLate(i) ? " late" : ""), href: "#tasks", title: i.title, onclick: (e) => { e.preventDefault(); taskView.mode = "list"; taskView.filter = "all"; route().then(() => { const t = document.getElementById("item-" + i.id); if (t) { t.open = true; t.scrollIntoView({ block: "center" }); } }); } }, i.title));
    grid.append(cell);
  }
  p.append(head, grid);
}

/* ---------- Digests ---------- */
let digestLimit = 30;
function digestWhen(day) {
  return day.length > 10 ? dayName(day.slice(0, 10)) + ", " + day.slice(11) : dayName(day);
}
async function renderDigests(p) {
  const list = await api("digests?limit=" + digestLimit);
  if (!list.length) {
    p.append(el("p", "empty", "No digests yet. One is written at each time you set in Settings."));
    return;
  }
  p.append(sub("Written from the groups you follow, at the times you set."));
  const ul = el("ul", "digest-list");
  list.forEach((d, n) => {
    const det = el("details", n === 0 ? { open: true } : null, el("summary", null, el("h2", null, digestWhen(d.day)), el("span", "muted", d.day)), el("div", "digest", d.body));
    ul.append(el("li", null, det));
  });
  p.append(ul);
  if (list.length >= digestLimit)
    p.append(el("p", null, button("Show older digests", () => { digestLimit += 60; return route(); }, "quiet")));
}

/* ---------- Search ---------- */
const searchState = { kind: "messages", q: "" };
function highlight(text, q) {
  const out = el("span");
  if (!q) {
    out.textContent = text;
    return out;
  }
  const lower = text.toLowerCase(), ql = q.toLowerCase();
  let i = 0, j;
  while ((j = lower.indexOf(ql, i)) !== -1) {
    out.append(text.slice(i, j), el("mark", null, text.slice(j, j + q.length)));
    i = j + q.length;
  }
  out.append(text.slice(i));
  return out;
}
async function renderSearch(p, params) {
  const id = params.get("id");
  if (id) {
    const [m] = await api("messages?id=" + encodeURIComponent(id));
    p.append(el("p", "sub", el("a", { href: "#search" }, "Back to search")));
    if (!m) return p.append(el("p", "empty", "That message is no longer stored."));
    p.append(el("ul", "results", messageRow(m, "")));
    return;
  }
  const input = el("input", { type: "search", id: "q", "aria-label": "Search", value: searchState.q, placeholder: searchState.kind === "messages" ? "Words, sender or message number" : "File name or text inside the file", autocomplete: "off" });
  const results = el("div");
  const tabs = el(
    "div",
    { class: "tabs", role: "group" },
    [["messages", "Messages"], ["files", "Files"]].map(([v, n]) => {
      const b = el("button", { type: "button", "aria-pressed": String(searchState.kind === v) }, n);
      b.onclick = () => { searchState.kind = v; route(); };
      return b;
    }),
  );
  p.append(tabs, input, results);
  let timer;
  const run = async () => {
    const q = (searchState.q = input.value.trim());
    try {
      const rows = await api((searchState.kind === "messages" ? "messages" : "attachments") + "?q=" + encodeURIComponent(q));
      if (!rows.length) return results.replaceChildren(el("p", "empty", q ? "No matches for “" + q + "”." : "Nothing stored yet."));
      results.replaceChildren(el("ul", "results", rows.map((r) => (searchState.kind === "messages" ? messageRow(r, q) : fileRow(r, q)))));
    } catch (e) {
      results.replaceChildren(el("p", "empty", e.message));
    }
  };
  input.oninput = () => { clearTimeout(timer); timer = setTimeout(run, 250); };
  await run();
  setTimeout(() => input.focus({ preventScroll: true }), 0);
}
function messageRow(m, q) {
  const at = m.at ? new Date(m.at * 1000) : null;
  return el(
    "li",
    null,
    el("span", "r-meta", [m.name, m.sender, at ? fmtDay.format(at) + ", " + fmtTime.format(at) : null, "#" + m.id].filter(Boolean).join(" · ")),
    m.quoted_text ? el("span", "r-meta", "Replying to: " + m.quoted_text.slice(0, 140)) : null,
    el("span", "r-body clip", highlight(m.body || m.filename || "(no text)", q)),
    m.error ? el("span", "r-meta", "Not processed: " + m.error) : null,
  );
}
function fileRow(f, q) {
  const kb = f.bytes ? (f.bytes > 1e6 ? (f.bytes / 1e6).toFixed(1) + " MB" : Math.max(1, Math.round(f.bytes / 1e3)) + " KB") : null;
  return el(
    "li",
    null,
    el("span", null, f.blob ? el("a", { href: "/api/attachments/" + f.id, download: f.filename || "" }, f.filename || "Attachment #" + f.id) : f.filename || "Attachment #" + f.id),
    el("span", "r-meta", [f.name, f.mime, kb, f.state === "failed" ? "Failed: " + (f.error || "") : null].filter(Boolean).join(" · ")),
    f.excerpt ? el("span", "r-body clip", highlight(f.excerpt, q)) : null,
  );
}

/* ---------- Settings ---------- */
async function renderSettings(p) {
  const [cfg, health, groups, meta] = await Promise.all([api("settings"), api("health"), api("groups"), api("meta")]);
  const save = async (patch) => {
    await api("settings", "PUT", { ...cfg, ...patch });
    Object.assign(cfg, patch);
    toast("Saved.");
  };
  const row = (label, input, hint) => el("div", "row", el("label", { for: input.id }, label), input, hint ? el("p", "hint", hint) : null);

  /* Digest */
  const dg = section("Digest");
  const slots = (cfg.schedules && cfg.schedules.length ? cfg.schedules : [cfg.schedule]).slice();
  const timesBox = el("div", "times");
  const drawTimes = () => {
    const kids = slots.map((t, n) => {
      const inp = el("input", { type: "time", id: n === 0 ? "schedule" : null, value: t, "aria-label": "Digest time " + (n + 1), required: true });
      inp.onchange = () => { slots[n] = inp.value; };
      return el("span", "time", inp, slots.length > 1 ? button("Remove", () => { slots.splice(n, 1); drawTimes(); }, "quiet") : null);
    });
    if (slots.length < 6)
      kids.push(button("Add a time", () => {
        slots.push(["08:00", "13:00", "17:00", "20:00", "22:00", "06:00"].find((x) => !slots.includes(x)) || "12:00");
        drawTimes();
      }, "quiet"));
    timesBox.replaceChildren(...kids);
  };
  drawTimes();
  const tz = el("input", { type: "text", id: "timezone", value: cfg.timezone, spellcheck: "false" });
  const retention = el("input", { type: "number", id: "retention", value: cfg.retention, min: 1, max: 3650 });
  const dform = el("form", "form-grid", row("Send at", timesBox, "Up to six a day. Each digest covers what arrived since the one before."), row("Time zone", tz, "For example Asia/Kolkata."), row("Keep messages for", retention, "Days. Older messages are removed."), el("div", "buttons", el("button", { class: "primary" }, "Save digest")));
  dform.onsubmit = (e) => { e.preventDefault(); (async () => {
    const picked = [...new Set(slots.filter(Boolean))].sort();
    if (!picked.length) throw new Error("Add at least one time.");
    return save({ schedule: picked[0], schedules: picked, timezone: tz.value.trim(), retention: Number(retention.value) });
  })().catch((x) => toast(x.message, true)); };
  dg.append(dform);

  /* Notifications */
  const nt = section("Notifications");
  const nform = el("div", "form-grid");
  const pushOk = "serviceWorker" in navigator && "PushManager" in window;
  const push = el("input", { type: "checkbox", id: "push", role: "switch" });
  push.checked = !!cfg.push;
  push.disabled = !pushOk;
  push.onchange = async () => {
    push.disabled = true;
    try {
      if (push.checked) await enablePush();
      else await disablePush();
      await save({ push: push.checked });
    } catch (e) {
      push.checked = !push.checked;
      toast(e.message, true);
    } finally {
      push.disabled = !pushOk;
    }
  };
  nform.append(
    el("label", { class: "switch", for: "push" }, el("span", null, el("span", "switch-title", "Phone alerts for tasks due soon"), el("span", "muted", pushOk ? "Sent to this device. Digests still go to your channels." : "This browser can't receive alerts. Install Folio to your home screen first.")), push),
    el("div", "buttons", button("Send a test alert", async () => { const r = await api("push/test", "POST"); toast(r.sent ? "Test alert sent." : "No device received it.", !r.sent); }, "quiet")),
  );
  const rem = el("input", { type: "checkbox", id: "reminders" });
  rem.checked = !!cfg.reminders;
  rem.onchange = () => save({ reminders: rem.checked }).catch((x) => { rem.checked = !rem.checked; toast(x.message, true); });
  nform.append(el("label", { class: "check" }, rem, "Remind me before deadlines"));
  const chans = meta.channels.map(([v, n]) => {
    const c = el("input", { type: "checkbox", value: v });
    c.checked = cfg.channels.includes(v);
    return [c, el("label", { class: "check" }, c, n)];
  });
  const urg = meta.urgent.map((v) => {
    const c = el("input", { type: "checkbox", value: v });
    c.checked = cfg.urgent.includes(v);
    return [c, el("label", { class: "check" }, c, v[0].toUpperCase() + v.slice(1))];
  });
  nform.append(
    el("p", "daylabel", "Deliver the digest by"),
    el("div", "checks", chans.map((x) => x[1])),
    el("p", "daylabel", "Send at once, without waiting for the digest"),
    el("div", "checks", urg.map((x) => x[1])),
    el("div", "buttons", button("Save notifications", () => save({ channels: chans.filter((x) => x[0].checked).map((x) => x[0].value), urgent: urg.filter((x) => x[0].checked).map((x) => x[0].value) }), "primary")),
  );
  nt.append(nform);

  /* ntfy */
  const nf = el("div", "form-grid");
  const ntfyUrl = el("input", { type: "text", inputmode: "url", id: "ntfy-url", value: cfg.ntfy_url || "", placeholder: health.ntfy_server ? "Using the server's topic" : "https://ntfy.sh/your-topic", spellcheck: "false", autocomplete: "off" });
  const ntfyDigest = el("select", { id: "ntfy-digest" }, [["off", "Don't send digests"], ["short", "A short note that it's ready"], ["full", "The full digest text"]].map(([v, n]) => {
    const o = el("option", { value: v }, n);
    o.selected = (cfg.ntfy_digest || "short") === v;
    return o;
  }));
  const ntfyAlerts = el("input", { type: "checkbox", id: "ntfy-alerts" });
  ntfyAlerts.checked = !!cfg.ntfy_alerts;
  const ntfyPatch = () => ({ ntfy_url: ntfyUrl.value.trim(), ntfy_digest: ntfyDigest.value, ntfy_alerts: ntfyAlerts.checked });
  nf.append(
    el("p", "daylabel", "ntfy"),
    row("Topic URL", ntfyUrl, health.ntfy_server ? "Leave empty to use the topic set on the server." : "Install the ntfy app, subscribe to a topic, and paste its https address here."),
    row("Digest", ntfyDigest),
    el("label", { class: "check" }, ntfyAlerts, "Also send urgent items and deadline reminders"),
    el("div", "buttons",
      button("Save ntfy", () => save(ntfyPatch()), "primary"),
      button("Send a test", async () => { await save(ntfyPatch()); await api("ntfy/test", "POST"); toast("Test sent to ntfy."); }, "quiet")),
  );
  nt.append(nf);

  /* AI */
  const ai = section("Reading model");
  const provider = el("select", { id: "provider" }, new Option("Gemini", "gemini"), new Option("OpenAI-compatible", "compatible"));
  provider.value = cfg.provider;
  const model = el("input", { type: "text", id: "model", value: cfg.model, placeholder: "Default for the provider", spellcheck: "false" });
  const daily = el("input", { type: "number", id: "daily", value: cfg.daily_usd, min: 0, step: "0.01" });
  const monthly = el("input", { type: "number", id: "monthly", value: cfg.monthly_usd, min: 0, step: "0.01" });
  const aform = el("form", "form-grid", row("Provider", provider), row("Model", model), row("Daily limit (USD)", daily, "0 means no limit."), row("Monthly limit (USD)", monthly), el("div", "buttons", el("button", { class: "primary" }, "Save model")));
  aform.onsubmit = (e) => { e.preventDefault(); save({ provider: provider.value, model: model.value.trim(), daily_usd: Number(daily.value), monthly_usd: Number(monthly.value) }).catch((x) => toast(x.message, true)); };
  ai.append(aform);
  const usage = health.usage || [];
  if (usage.length)
    ai.append(el("table", null, el("thead", null, el("tr", null, el("th", null, "Model"), el("th", null, "Tokens in"), el("th", null, "Tokens out"), el("th", null, "Est. USD"))), el("tbody", null, usage.map((u) => el("tr", null, el("td", null, u.model), el("td", null, (u.input || 0).toLocaleString("en-IN")), el("td", null, (u.output || 0).toLocaleString("en-IN")), el("td", null, (u.estimated_usd || 0).toFixed(3)))))));

  /* Groups */
  const gr = section("Groups", el("small", null, groups.filter((g) => g.selected).length + " of " + groups.length + " followed"));
  const conn = health.connection;
  gr.append(el("p", null, el("span", "dot " + (conn === "connected" ? "ok" : "bad")), conn === "connected" ? "WhatsApp is connected." : "WhatsApp is " + (conn || "offline") + "."));
  if (conn !== "connected") {
    const qrBox = el("div");
    gr.append(qrBox);
    fetch("/api/qr", { headers: { "X-Academic-Request": "1" } }).then((r) => {
      if (r.ok && r.headers.get("content-type")?.startsWith("image/"))
        r.blob().then((b) => qrBox.replaceChildren(el("p", "muted", "Scan with WhatsApp › Linked devices to connect."), el("div", "qr", el("img", { src: URL.createObjectURL(b), alt: "WhatsApp link code" }))));
    });
  }
  if (health.groups_fails) {
    const next = health.groups_next ? new Date(health.groups_next * 1000).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" }) : null;
    gr.append(el("p", "muted", "Group list didn't load (" + health.groups_fails + (health.groups_fails === 1 ? " try" : " tries") + (health.groups_fails > 5 ? ", now waiting longer between tries" : "") + ")." + (next ? " Next try at " + next + "." : "")));
  }
  if (conn === "connected") {
    const when = health.groups_refreshed ? new Date(health.groups_refreshed * 1000).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : null;
    gr.append(el("p", "muted", (when ? "Group list last updated " + when + ". " : "") + "It updates by itself once a week. Joined a new group? Refresh now."));
    gr.append(el("div", "buttons", button("Refresh groups now", async () => { await api("groups/refresh", "POST"); toast("Refreshing within a few seconds."); setTimeout(route, 4000); })));
  }
  if (groups.length) {
    const filter = el("input", { type: "search", id: "gfilter", placeholder: "Filter groups", autocomplete: "off" });
    const list = el("div", "grouplist");
    const items = groups.map((g) => {
      const c = el("input", { type: "checkbox" });
      c.checked = !!g.selected;
      c.onchange = () => api("groups/" + encodeURIComponent(g.jid), "PUT", { selected: c.checked }).then(() => toast(c.checked ? "Following " + g.name + "." : "Stopped following " + g.name + "."), (e) => { c.checked = !c.checked; toast(e.message, true); });
      const lab = el("label", { class: "check" }, c, g.name || g.jid);
      lab.dataset.name = (g.name || "").toLowerCase();
      return lab;
    });
    items.sort((a, b) => b.firstChild.checked - a.firstChild.checked);
    list.append(...items);
    filter.oninput = () => { const q = filter.value.toLowerCase(); for (const l of items) l.hidden = !l.dataset.name.includes(q); };
    gr.append(el("div", "form-grid", filter), list);
  } else gr.append(el("p", "empty", "Groups appear here once WhatsApp is connected."));

  /* Health */
  const hl = section("Service");
  const errs = [health.capture_error, health.worker_error].filter(Boolean);
  const proc = Object.fromEntries((health.processing || []).map((r) => [r.state, r.count]));
  const failed = (proc.failed || 0) + (health.delivery || []).filter((d) => d.state === "failed").length;
  hl.append(
    el(
      "dl",
      "kv",
      el("dt", null, "Capture"), el("dd", null, "Last seen " + ago(health.capture_beat)),
      el("dt", null, "Worker"), el("dd", null, "Last seen " + ago(health.worker_beat)),
      el("dt", null, "Messages"), el("dd", null, Object.entries(proc).map(([k, v]) => v + " " + k).join(", ") || "None yet"),
      el("dt", null, "Problems"), el("dd", null, [errs.join(" · "), failed ? failed + " gave up" : "", health.waiting ? health.waiting + " waiting to retry" : ""].filter(Boolean).join(" · ") || "None"),
    ),
  );
  if (failed || health.waiting || errs.length) hl.append(el("div", "buttons", button("Retry now", async () => { await api("retry", "POST"); toast("Retrying now."); route(); })));
  const raw = el("details", "more", el("summary", null, "Raw logs"));
  raw.addEventListener("toggle", () => {
    if (!raw.open || raw.childElementCount > 1) return;
    const lines = (health.logs || []).map((l) => [l.at ? new Date(l.at * 1000).toISOString().slice(5, 19).replace("T", " ") : "", l.level || l.service || "", l.message || l.text || JSON.stringify(l)].join("  "));
    raw.append(
      el("pre", "log", lines.join("\n") || "No log lines."),
      el("pre", "log", "Deliveries\n" + (health.delivery || []).map((d) => [d.id, d.channel, d.state, d.attempt, d.error || ""].join("  ")).join("\n")),
      health.gaps?.length ? el("pre", "log", "Gaps\n" + health.gaps.map((g) => [new Date(g.start * 1000).toISOString().slice(0, 16), g.reason].join("  ")).join("\n")) : null,
    );
  });
  hl.append(raw);

  /* Data */
  const da = section("Data");
  const confirmBox = el("input", { type: "text", id: "erase", placeholder: "DELETE COLLECTED DATA", autocomplete: "off", spellcheck: "false" });
  da.append(
    el("div", "buttons", el("a", { href: "/api/export", download: "folio-export.json" }, "Download everything (JSON)")),
    el("div", "form-grid", el("label", { for: "erase" }, "To erase all collected messages, tasks and digests, type DELETE COLLECTED DATA"), confirmBox),
    el(
      "div",
      "buttons",
      button("Erase collected data", async () => {
        await api("erase", "POST", { confirmation: confirmBox.value });
        await clearData();
        toast("Collected data erased.");
        route();
      }, "danger"),
      button("Sign out", async () => {
        await api("logout", "POST").catch(() => {});
        await clearData();
        location.hash = "";
        location.reload();
      }),
    ),
  );
  p.append(dg, nt, gr, ai, hl, da);
}

/* ---------- service worker and push ---------- */
async function clearData() {
  if ("caches" in window) for (const k of await caches.keys()) if (k.startsWith("folio-data")) await caches.delete(k);
}
function keyBytes(b64) {
  const s = atob(b64.replace(/-/g, "+").replace(/_/g, "/") + "===".slice((b64.length + 3) % 4));
  return Uint8Array.from(s, (c) => c.charCodeAt(0));
}
async function enablePush() {
  const perm = await Notification.requestPermission();
  if (perm !== "granted") throw Error("Notifications are blocked for Folio in this browser.");
  const { key } = await api("push/key");
  if (!key) throw Error("Phone alerts aren't set up on the server yet.");
  const reg = await navigator.serviceWorker.ready;
  let s = await reg.pushManager.getSubscription();
  if (!s) s = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(key) });
  const j = s.toJSON();
  await api("push/subscribe", "POST", { endpoint: j.endpoint, keys: j.keys });
}
async function disablePush() {
  const reg = await navigator.serviceWorker.ready;
  const s = await reg.pushManager.getSubscription();
  if (!s) return;
  await api("push/unsubscribe", "POST", { endpoint: s.endpoint });
  await s.unsubscribe();
}

/* ---------- boot ---------- */
function showLogin() {
  $("#shell").hidden = true;
  $("#login").hidden = false;
  hideSplash();
  setTimeout(() => $("#password").focus(), 50);
}
function showShell() {
  $("#login").hidden = true;
  $("#shell").hidden = false;
}
$("#signin").onsubmit = async (e) => {
  e.preventDefault();
  const b = $("#signin button");
  b.disabled = true;
  $("#loginerror").textContent = "";
  try {
    const r = await fetch("/api/login", { method: "POST", headers: { "X-Academic-Request": "1", "Content-Type": "application/json" }, body: JSON.stringify({ password: $("#password").value }) });
    if (!r.ok) throw Error(r.status === 429 ? "Too many tries. Wait a minute." : r.status === 401 ? "That password isn't right." : "Couldn't sign in (" + r.status + ").");
    $("#password").value = "";
    showShell();
    route();
  } catch (err) {
    $("#loginerror").textContent = navigator.onLine ? err.message : "You're offline. Sign in once you're back online.";
  } finally {
    b.disabled = false;
  }
};
window.addEventListener("hashchange", () => {
  route();
  window.scrollTo(0, 0);
});
window.addEventListener("online", () => route());
buildNav();
showShell();
route();
if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
