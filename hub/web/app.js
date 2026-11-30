// Charm Hub dashboard: live view of the hub over ws://<host>/ui.
const $ = (id) => document.getElementById(id);
const feed = $("feed");
let ws;
let busy = false;

function connect() {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  ws = new WebSocket(`${proto}://${location.host}/ui`);
  ws.onopen = () => setPill("hub-pill", true, "Hub online", "Hub offline");
  ws.onclose = () => {
    setPill("hub-pill", false, "Hub online", "Hub offline");
    setPill("charm-pill", false, "Charm connected", "Charm not connected");
    setTimeout(connect, 2000);
  };
  ws.onmessage = (e) => handle(JSON.parse(e.data));
}

function setPill(id, on, onText, offText) {
  const el = $(id);
  el.classList.toggle("on", on);
  el.classList.toggle("off", !on);
  el.textContent = on ? onText : offText;
}

function handle(msg) {
  switch (msg.type) {
    case "snapshot":
      applyState(msg.state);
      msg.history.forEach(addToFeed);
      break;
    case "charm":
      setPill("charm-pill", msg.connected, "Charm connected", "Charm not connected");
      break;
    case "status":
      $("state").textContent = msg.text;
      setBusy(msg.text !== "Idle");
      break;
    case "lcd":
      setLcd(msg.lines);
      break;
    case "tool":
      addToFeed(msg);
      if (msg.name === "save_note") loadNotes();
      break;
    case "heard":
    case "reply":
    case "error":
      addToFeed(msg);
      if (msg.type === "error") setBusy(false);
      break;
  }
}

function applyState(state) {
  setPill("charm-pill", state.charm_connected, "Charm connected", "Charm not connected");
  $("state").textContent = state.status;
  setLcd(state.lcd);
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

function time(ts) {
  return new Date(ts * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function addToFeed(msg) {
  feed.querySelector(".empty")?.remove();
  const li = document.createElement("li");
  const meta = document.createElement("span");
  meta.className = "meta";

  if (msg.type === "heard") {
    li.className = "you";
    meta.textContent = `${msg.source === "charm" ? "Spoken" : "Typed"} · ${time(msg.ts)}`;
    li.append(meta, msg.text);
  } else if (msg.type === "reply") {
    li.className = "charm";
    meta.textContent = `Charm · ${time(msg.ts)}`;
    const head = document.createElement("span");
    head.className = "headline";
    head.textContent = msg.headline;
    li.append(meta, head, msg.speech);
  } else if (msg.type === "tool") {
    li.className = "tool";
    const args = Object.entries(msg.args || {}).map(([k, v]) => `${k}=${JSON.stringify(v)}`).join(", ");
    li.textContent = `⚙ ${msg.name}(${args})`;
  } else if (msg.type === "error") {
    li.className = "error";
    meta.textContent = `Error · ${time(msg.ts)}`;
    li.append(meta, msg.text);
  } else {
    return;
  }
  feed.append(li);
  feed.scrollTop = feed.scrollHeight;
}

function ask(text) {
  if (!text || busy || !ws || ws.readyState !== WebSocket.OPEN) return;
  setBusy(true);
  ws.send(JSON.stringify({ type: "ask", text, speak: $("speak").checked }));
}

async function loadNotes() {
  const list = $("notes");
  try {
    const notes = await (await fetch("/api/notes")).json();
    list.replaceChildren();
    if (!notes.length) {
      list.innerHTML = '<li class="empty">No notes yet.</li>';
      return;
    }
    for (const n of notes) {
      const li = document.createElement("li");
      const t = document.createElement("time");
      t.textContent = n.saved.replace("T", " ");
      li.append(n.text, t);
      list.append(li);
    }
  } catch {
    list.innerHTML = '<li class="empty">Could not load notes.</li>';
  }
}

$("ask-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const input = $("ask-input");
  ask(input.value.trim());
  input.value = "";
});
document.querySelectorAll(".quick button").forEach((b) => b.addEventListener("click", () => ask(b.dataset.say)));
$("notes-refresh").addEventListener("click", loadNotes);

connect();
loadNotes();
