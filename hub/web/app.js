// Alfred dashboard: live view of the hub over ws://<host>/ui.
// The hub sends loose events (heard, tool, reply, error). This file groups them into one card per request,
// and keeps the study plan and Gmail panels fresh from /api/study and /api/emails.
const $ = (id) => document.getElementById(id);
const list = $("requests");
const IDLE_HINT = "Hold Alfred's button and ask when to study next, or what's new in your Gmail.";

let ws;
let busy = false;
let seq = 0;
let current = null; // the request still being answered
let turns = [];     // { id, ts, source, text, tools, reply, error, el }
let filter = "all";

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text != null) node.textContent = text;
  return node;
}

// ---------- Theme ----------

function applyTheme(theme) {
  if (theme) document.documentElement.dataset.theme = theme;
  else delete document.documentElement.dataset.theme;
  const dark = document.documentElement.dataset.theme
    ? document.documentElement.dataset.theme === "dark"
    : matchMedia("(prefers-color-scheme: dark)").matches;
  $("theme-dark").setAttribute("aria-pressed", String(dark));
  $("theme-light").setAttribute("aria-pressed", String(!dark));
}
try { applyTheme(localStorage.getItem("muse-theme")); } catch { applyTheme(null); }
for (const t of ["light", "dark"]) {
  $(`theme-${t}`).addEventListener("click", () => {
    applyTheme(t);
    try { localStorage.setItem("muse-theme", t); } catch { /* private mode: fine */ }
  });
}

// ---------- Connection ----------

function connect() {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  ws = new WebSocket(`${proto}://${location.host}/ui`);
  ws.onopen = () => setPill("hub-pill", true, "Hub online", "Hub offline");
  ws.onclose = () => {
    setPill("hub-pill", false, "Hub online", "Hub offline");
    setPill("charm-pill", false, "Alfred connected", "");
    setTimeout(connect, 2000);
  };
  ws.onmessage = (e) => handle(JSON.parse(e.data));
}

function setPill(id, on, onText, offText) {
  const node = $(id);
  node.classList.toggle("on", on);
  node.classList.toggle("off", !on);
  node.textContent = on ? onText : offText;
  node.hidden = !on && !offText;   // an empty offText hides the pill
}

const STUDY_TOOLS = new Set(["log_study_session", "study_schedule"]);

function handle(msg) {
  switch (msg.type) {
    case "snapshot":
      resetRequests();
      applyState(msg.state);
      msg.history.forEach(onEvent);
      break;
    case "charm":
      setPill("charm-pill", msg.connected, "Alfred connected", "");
      break;
    case "status":
      setStatus(msg.text);
      setBusy(msg.text !== "Idle");
      break;
    case "lcd":
      setLcd(msg.lines);
      break;
    case "tool":
      onEvent(msg);
      if (msg.name === "save_note") loadNotes();
      if (STUDY_TOOLS.has(msg.name)) loadStudy();
      if (msg.name === "recent_emails" || msg.name === "daily_brief") loadMail();
      break;
    case "heard":
    case "reply":
    case "error":
      onEvent(msg);
      if (msg.type === "error") setBusy(false);
      break;
  }
}

function applyState(state) {
  setPill("charm-pill", state.charm_connected, "Alfred connected", "");
  setStatus(state.status);
  setLcd(state.lcd);
  setBusy(state.status !== "Idle");
}

// ---------- Hero: status orb and LCD mirror ----------

const MODES = [
  [/listen/i, "listening", "Listening", "Go ahead, I'm listening."],
  [/hearing|thinking/i, "thinking", null, "Working on it."],
  [/speak/i, "speaking", "Speaking", "Reading the answer out loud."],
];

function setStatus(text) {
  let mode = "idle";
  let label = "Ready";
  let hint = IDLE_HINT;
  for (const [re, m, l, h] of MODES) {
    if (re.test(text)) {
      mode = m;
      label = l || text.replace(/\.+$/, "");
      hint = h;
      break;
    }
  }
  $("orb").dataset.mode = mode;
  $("state").textContent = label;
  $("hint").textContent = hint;
}

function setLcd(lines) {
  $("lcd-1").textContent = (lines[0] || "").slice(0, 16);
  $("lcd-2").textContent = (lines[1] || "").slice(0, 16);
}

function setBusy(value) {
  busy = value;
  $("ask-btn").disabled = value;
  document.querySelectorAll(".quick button").forEach((b) => (b.disabled = value));
}

function greet() {
  const h = new Date().getHours();
  $("greeting").textContent = h < 12 ? "Good morning!" : h < 18 ? "Good afternoon!" : "Good evening!";
}

// ---------- Requests ----------

function resetRequests() {
  turns = [];
  current = null;
  list.replaceChildren();
  refreshSummary();
}

function onEvent(msg) {
  if (msg.type === "heard") {
    current = addTurn({ ts: msg.ts, source: msg.source === "charm" ? "charm" : "dashboard", text: msg.text });
  } else if (msg.type === "tool") {
    if (current && !current.reply && !current.error) current.tools.push(msg);
    else return;
  } else if (msg.type === "reply") {
    if (!current) return;
    current.reply = msg;
  } else if (msg.type === "error") {
    if (current && !current.reply && !current.error) {
      current.error = msg;
    } else {
      // A failure before anything was understood (too short, nothing caught).
      current = addTurn({ ts: msg.ts, source: "charm", text: null });
      current.error = msg;
    }
  } else {
    return;
  }
  render(current);
  refreshSummary();
}

function addTurn(fields) {
  const t = { id: ++seq, tools: [], reply: null, error: null, ...fields };
  t.el = document.createElement("li");
  turns.push(t);
  list.prepend(t.el); // newest first
  return t;
}

const clock = (ts) => new Date(ts * 1000).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });

const ICONS = {
  charm: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="9" y="3" width="6" height="12" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/></svg>',
  dashboard: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="6" width="18" height="12" rx="2"/><path d="M7 10h.01M11 10h.01M15 10h.01M7 14h10"/></svg>',
};

function render(t) {
  const state = t.error ? "error" : t.reply ? "done" : "pending";
  t.el.className = "turn";
  t.el.dataset.source = t.source;
  t.el.dataset.state = state;

  const meta = el("div", "turn-meta");
  const source = el("span", "source");
  source.innerHTML = ICONS[t.source];
  source.append(t.source === "charm" ? "Spoken to Alfred" : "Typed here");
  meta.append(source, el("time", null, clock(t.ts)));
  const end = t.reply || t.error;
  if (end && t.text) meta.append(el("span", "took", `${Math.max(0, end.ts - t.ts).toFixed(1)} s`));

  const said = t.text ? el("p", "said", `“${t.text}”`) : el("p", "said unheard", "Couldn't make out the request");
  const parts = [meta, said];

  if (t.tools.length) {
    const tools = el("div", "tools");
    t.tools.forEach((tool) => tools.append(toolChip(tool)));
    parts.push(tools);
  }

  if (t.reply) {
    const a = el("div", "answer");
    a.append(el("span", "label", "Alfred said"), el("p", "headline", t.reply.headline), el("p", "speech", t.reply.speech));
    parts.push(a);
  } else if (t.error) {
    const a = el("div", "answer");
    a.append(el("span", "label", "Something went wrong"), el("p", "speech", t.error.text));
    parts.push(a);
  } else {
    const p = el("div", "pending");
    p.append(el("i"), el("i"), el("i"), el("span", null, "Working on it"));
    parts.push(p);
  }
  t.el.replaceChildren(...parts);
}

const TOOL_LABELS = {
  log_study_session: (a) => ["Logged a study session", [a.topic, a.confidence ? `confidence ${a.confidence}` : ""].filter(Boolean).join(", ")],
  study_schedule: () => ["Checked the study plan", ""],
  recent_emails: () => ["Checked Gmail", ""],
  daily_brief: () => ["Read the daily brief", ""],
  save_note: (a) => ["Saved a note", a.text || ""],
  search_notes: (a) => ["Searched notes", a.query ? `for "${a.query}"` : ""],
};

function toolChip(tool) {
  const args = tool.args || {};
  const known = TOOL_LABELS[tool.name];
  const [label, detail] = known
    ? known(args)
    : [tool.name, Object.entries(args).map(([k, v]) => `${k}=${JSON.stringify(v)}`).join(", ")];
  const chip = el("span", "tool");
  chip.append(el("b", null, label));
  if (detail) chip.append(el("span", null, detail));
  chip.title = `${tool.name}(${JSON.stringify(args)})`;
  return chip;
}

function refreshSummary() {
  const real = turns.filter((t) => t.text);
  const voice = turns.filter((t) => t.source === "charm");
  const typed = turns.filter((t) => t.source === "dashboard");
  const answered = real.filter((t) => t.reply);
  const avg = answered.length ? answered.reduce((s, t) => s + (t.reply.ts - t.ts), 0) / answered.length : null;

  $("n-all").textContent = turns.length;
  $("n-charm").textContent = voice.length;
  $("n-dashboard").textContent = typed.length;
  $("req-meta").textContent = avg == null
    ? "Everything said to Alfred, newest first."
    : `${real.length} request${real.length === 1 ? "" : "s"} this session, ${avg.toFixed(1)} s average reply.`;

  const shown = filter === "all" ? turns.length : filter === "charm" ? voice.length : typed.length;
  const empty = $("empty");
  empty.hidden = shown > 0;
  if (!turns.length) {
    empty.replaceChildren(
      el("strong", null, "Nothing asked yet."),
      'Hold Alfred\'s button and say something, like "when should I study next?". It will show up here.'
    );
  } else {
    empty.replaceChildren(el("strong", null, "No requests in this view."), "Try the All filter.");
  }
}

document.querySelectorAll(".filters button").forEach((b) =>
  b.addEventListener("click", () => {
    filter = b.dataset.filter;
    list.dataset.filter = filter;
    document.querySelectorAll(".filters button").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
    refreshSummary();
  })
);

// ---------- Study plan ----------

const TILES = [
  ["pink", '<path d="M4 6a2 2 0 0 1 2-2h12v16H6a2 2 0 0 0-2 2z"/><path d="M8 8h6"/>'],
  ["blue", '<circle cx="12" cy="12" r="8"/><path d="M12 8v4l3 2"/>'],
  ["mint", '<path d="M5 12l4 4 10-10"/>'],
];
const STAR = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m12 2 3 6.5 7 .8-5.2 4.8 1.5 7L12 17.6 5.7 21l1.5-7L2 9.3l7-.8z"/></svg>';
const DUE_LABEL = { due: "Due now", soon: "Next 2 days", later: "Later" };

// Shown only while nothing is logged yet, and always flagged as example data.
function exampleStudy() {
  const days = [...Array(7)].map((_, i) => {
    const d = new Date(Date.now() - (6 - i) * 86400000);
    return { day: d.toLocaleDateString([], { weekday: "short" }).toUpperCase(), minutes: [30, 45, 0, 60, 25, 40, 20][i], sessions: [1, 2, 0, 2, 1, 1, 1][i] };
  });
  return {
    example: true,
    week: days,
    topics: [
      { topic: "Organic chemistry", sessions: 2, confidence: 2, status: "due", due_in: "due now", last_studied: null },
      { topic: "Calculus chapter 4", sessions: 1, confidence: 4, status: "soon", due_in: "tomorrow", last_studied: null },
      { topic: "Spanish vocabulary", sessions: 3, confidence: 5, status: "later", due_in: "in 6 days", last_studied: null },
    ],
  };
}

function lastStudied(iso) {
  if (!iso) return "example topic";
  const days = Math.round((new Date().setHours(0, 0, 0, 0) - new Date(iso).setHours(0, 0, 0, 0)) / 86400000);
  return days <= 0 ? "last studied today" : days === 1 ? "last studied yesterday" : `last studied ${days} days ago`;
}

const mins = (m) => (m >= 60 ? `${Math.floor(m / 60)} h ${m % 60 ? `${m % 60} min` : ""}`.trim() : `${m} min`);

function renderStudy(data) {
  const topics = data.topics;
  $("example-flag").hidden = !data.example;

  // Cards: the three topics that come back soonest.
  const cards = $("study-cards");
  cards.replaceChildren(
    ...topics.slice(0, 3).map((t, i) => {
      const card = el("article", "study");
      if (data.example) card.dataset.example = "";
      const [color, icon] = TILES[i % TILES.length];
      const tile = el("span", `tile ${color}`);
      tile.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true">${icon}</svg>`;
      const rating = el("div", "rating");
      rating.innerHTML = STAR;
      rating.append(`Confidence ${t.confidence}/5`);
      const due = el("span", "due", t.status === "due" ? "Review now" : `Review ${t.due_in}`);
      due.dataset.status = t.status;
      card.append(tile, el("h3", null, t.topic), rating, el("p", null, `Studied ${t.sessions} time${t.sessions === 1 ? "" : "s"}, ${lastStudied(t.last_studied)}.`), due);
      return card;
    })
  );

  // Study time chart.
  const max = Math.max(...data.week.map((d) => d.minutes), 1);
  const todayIdx = data.week.length - 1;
  $("week-chart").replaceChildren(
    ...data.week.map((d, i) => {
      const bar = el("div", "bar");
      if (i === todayIdx) bar.dataset.today = "";
      const track = el("div", "track");
      const fill = el("div", "fill");
      fill.style.height = d.minutes ? `${Math.max(12, (d.minutes / max) * 100)}%` : "0";
      track.append(fill);
      track.title = `${d.day}: ${mins(d.minutes)}`;
      bar.append(track, el("small", null, d.day));
      return bar;
    })
  );
  const total = data.week.reduce((s, d) => s + d.minutes, 0);
  $("week-chip").textContent = mins(total);
  $("stat-sessions").textContent = data.week.reduce((s, d) => s + d.sessions, 0);
  $("stat-conf").textContent = topics.length
    ? `${(topics.reduce((s, t) => s + t.confidence, 0) / topics.length).toFixed(1)} / 5`
    : "–";

  // Review load.
  const count = (s) => topics.filter((t) => t.status === s).length;
  const n = { due: count("due"), soon: count("soon"), later: count("later") };
  $("n-due").textContent = n.due;
  $("n-soon").textContent = n.soon;
  $("n-later").textContent = n.later;
  $("load-pct").textContent = topics.length ? `${Math.round(((topics.length - n.due) / topics.length) * 100)}%` : "–";
  const bar = $("load-bar");
  bar.className = topics.length ? "seg" : "seg empty";
  bar.replaceChildren(
    ...(topics.length
      ? ["due", "soon", "later"].filter((k) => n[k]).map((k) => {
          const seg = el("i");
          seg.style.flex = `${n[k]} 1 0`;
          seg.style.background = `var(--${k})`;
          return seg;
        })
      : [])
  );

  const first = topics[0];
  const next = $("load-next");
  next.replaceChildren();
  if (first) {
    next.append(first.status === "due" ? "Review now: " : "Next review: ", el("b", null, first.topic), first.status === "due" ? "" : `, ${first.due_in}`);
  } else {
    next.textContent = "Log a study session and Alfred will plan your next review.";
  }

  // Greeting line.
  $("greet-sub").textContent = data.example || !topics.length
    ? "Tell Alfred what you just studied, and it will schedule your next review."
    : topics[0].status === "due"
      ? `Time to review ${topics[0].topic}.`
      : `Next up: ${topics[0].topic}, ${topics[0].due_in}.`;
}

async function loadStudy() {
  try {
    const data = await (await fetch("/api/study")).json();
    renderStudy(data.topics.length ? data : exampleStudy());
  } catch {
    renderStudy(exampleStudy());
  }
}

// ---------- Gmail ----------

async function loadMail() {
  const box = $("mail-list");
  const note = $("mail-note");
  try {
    const mail = await (await fetch("/api/emails")).json();
    $("mail-count").textContent = mail.emails.length;
    note.hidden = mail.connected || !mail.note;
    note.textContent = mail.note;
    box.replaceChildren(
      ...mail.emails.map((m) => {
        const li = el("li");
        const from = el("div", `from${m.unread ? " unread" : ""}`, m.from.replace(/<.*>/, "").trim() || m.from);
        li.append(from, el("div", "subject", m.subject), el("div", "snippet", m.snippet));
        return li;
      })
    );
    if (!mail.emails.length && mail.connected) box.append(el("li", "empty-line", "Your inbox is empty."));
  } catch {
    note.hidden = false;
    note.textContent = "Could not load Gmail from the hub.";
  }
}

// ---------- Typing a request ----------

function ask(text) {
  if (!text || busy || !ws || ws.readyState !== WebSocket.OPEN) return;
  setBusy(true);
  ws.send(JSON.stringify({ type: "ask", text, speak: $("speak").checked }));
}

$("ask-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const input = $("ask-input");
  ask(input.value.trim());
  input.value = "";
});
document.querySelectorAll(".quick button").forEach((b) => b.addEventListener("click", () => ask(b.dataset.say)));

// ---------- Notes ----------

async function loadNotes() {
  const box = $("notes-list");
  try {
    const notes = await (await fetch("/api/notes")).json();
    $("notes-count").textContent = notes.length;
    box.replaceChildren();
    if (!notes.length) {
      box.append(el("li", "empty-line", 'No notes yet. Say "save a note" to Alfred.'));
      return;
    }
    for (const n of notes) {
      const li = el("li", null, n.text);
      li.append(el("time", null, n.saved.replace("T", " ")));
      box.append(li);
    }
  } catch {
    box.replaceChildren(el("li", "empty-line", "Could not load notes."));
  }
}
$("notes-refresh").addEventListener("click", loadNotes);
$("mail-refresh").addEventListener("click", loadMail);

// ---------- Rail: highlight the section in view ----------

const railLinks = [...document.querySelectorAll(".rail a")];
const sections = railLinks.map((a) => document.querySelector(a.getAttribute("href"))).filter(Boolean);
if ("IntersectionObserver" in window) {
  const io = new IntersectionObserver(
    (entries) => {
      const hit = entries.filter((e) => e.isIntersecting).sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top)[0];
      if (!hit) return;
      railLinks.forEach((a) => a.classList.toggle("active", a.getAttribute("href") === `#${hit.target.id}`));
    },
    { rootMargin: "-20% 0px -60% 0px" }
  );
  sections.forEach((s) => io.observe(s));
}

// ---------- Scroll transitions: fade a section away above, pop the next up from below ----------

(() => {
  const targets = [...document.querySelectorAll(".hero, #study, .duo, .split")];
  if (!targets.length || !("IntersectionObserver" in window)) return;
  document.documentElement.classList.add("reveal-on");
  targets.forEach((t) => { t.classList.add("rv"); t.dataset.pos = "in"; });
  const io = new IntersectionObserver(
    (entries) => {
      for (const e of entries) {
        const rootTop = e.rootBounds ? e.rootBounds.top : 0;
        e.target.dataset.pos = e.isIntersecting ? "in" : e.boundingClientRect.top < rootTop ? "above" : "below";
      }
    },
    { rootMargin: "-8% 0px -8% 0px" }
  );
  targets.forEach((t) => io.observe(t));
})();

// ---------- Rail buttons: sharp cut to the chosen section ----------

(() => {
  const root = document.documentElement;
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  let busy = false;
  const jump = (target) => {
    const top = target.id === "top" ? 0 : target.getBoundingClientRect().top + scrollY - 24;
    if (reduce || !root.classList.contains("reveal-on")) { scrollTo({ top, behavior: "instant" }); return; }
    if (busy) return;
    busy = true;
    root.dataset.jump = "out";                       // 1. current view fades out fast
    setTimeout(() => {
      root.dataset.jump = "pre";                     // 2. hide everything below the fold line
      scrollTo({ top, behavior: "instant" });        // 3. cut straight to the section
      requestAnimationFrame(() => requestAnimationFrame(() => {
        delete root.dataset.jump;                    // 4. sections in view pop up from below
        busy = false;
      }));
    }, 130);
  };
  document.querySelectorAll(".rail a").forEach((a) => {
    a.addEventListener("click", (e) => {
      const target = document.querySelector(a.getAttribute("href"));
      if (!target) return;
      e.preventDefault();
      jump(target);
    });
  });
})();

greet();
refreshSummary();
connect();
loadStudy();
loadMail();
loadNotes();
