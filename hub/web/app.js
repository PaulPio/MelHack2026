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
    case "audio":
      if ($("speak").checked) playClip(msg.id);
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
  $("talk").disabled = value && !recording;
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
    const how = { charm: "Spoken on Charm", mic: "Spoken", typed: "Typed" }[msg.source] || "Typed";
    meta.textContent = `${how} · ${time(msg.ts)}`;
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

// ---------- Computer mic: hold to talk ----------
// Captures 16 kHz mono 16-bit PCM (the same format as the Charm) and streams it
// over the /ui socket. Browsers allow the mic only on localhost or HTTPS.

let recording = false;
let mic = null;
const player = new Audio();

const WORKLET = `
class PcmCapture extends AudioWorkletProcessor {
  constructor() { super(); this.buf = new Int16Array(1024); this.n = 0; }
  process(inputs) {
    const ch = inputs[0][0];
    if (ch) for (let i = 0; i < ch.length; i++) {
      const s = Math.max(-1, Math.min(1, ch[i]));
      this.buf[this.n++] = s < 0 ? s * 0x8000 : s * 0x7fff;
      if (this.n === this.buf.length) { this.port.postMessage(this.buf.slice().buffer); this.n = 0; }
    }
    return true;
  }
}
registerProcessor("pcm-capture", PcmCapture);`;

async function openMic() {
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
  });
  const url = URL.createObjectURL(new Blob([WORKLET], { type: "application/javascript" }));
  const build = async (opts) => {
    const ctx = new AudioContext(opts);
    await ctx.audioWorklet.addModule(url);
    const src = ctx.createMediaStreamSource(stream); // throws in Firefox if rates differ
    const node = new AudioWorkletNode(ctx, "pcm-capture");
    const mute = ctx.createGain();
    mute.gain.value = 0;
    src.connect(node).connect(mute).connect(ctx.destination); // keeps the worklet running, silently
    return { ctx, node };
  };
  let m;
  try {
    m = await build({ sampleRate: 16000 });
  } catch {
    m = await build({}); // fall back to the device rate; the hub handles any rate
  }
  m.sending = false;
  m.node.port.onmessage = (e) => {
    if (m.sending && ws.readyState === WebSocket.OPEN) ws.send(e.data);
  };
  return m;
}

async function startTalk() {
  if (recording || busy || !ws || ws.readyState !== WebSocket.OPEN) return;
  recording = true; // set first so a quick release during mic setup is handled
  const talk = $("talk");
  try {
    if (!mic) mic = await openMic();
    await mic.ctx.resume();
  } catch (err) {
    recording = false;
    addToFeed({ type: "error", ts: Date.now() / 1000, text: `Microphone unavailable: ${err.message}` });
    return;
  }
  if (!recording) return; // released before the mic was ready
  player.pause();
  ws.send(JSON.stringify({ type: "start", rate: mic.ctx.sampleRate }));
  mic.sending = true;
  talk.classList.add("live");
  talk.textContent = "Listening… release to send";
}

function stopTalk() {
  if (!recording) return;
  recording = false;
  const talk = $("talk");
  talk.classList.remove("live");
  talk.textContent = "Hold to talk";
  if (!mic || !mic.sending) return;
  mic.sending = false;
  ws.send(JSON.stringify({ type: "end", speak: $("speak").checked }));
  setBusy(true);
}

function playClip(id) {
  player.src = `/api/audio/${id}.wav`;
  player.play().catch(() => {}); // autoplay can be blocked until the page is clicked once
}

const talkBtn = $("talk");
if (!window.isSecureContext || !navigator.mediaDevices) {
  talkBtn.disabled = true;
  $("talk-hint").textContent = "Mic needs http://localhost or HTTPS. Typing still works.";
} else {
  talkBtn.addEventListener("pointerdown", (e) => {
    talkBtn.setPointerCapture(e.pointerId);
    startTalk();
  });
  talkBtn.addEventListener("pointerup", stopTalk);
  talkBtn.addEventListener("pointercancel", stopTalk);
  talkBtn.addEventListener("keydown", (e) => {
    if ((e.key === "Enter" || e.key === " ") && !e.repeat) { e.preventDefault(); startTalk(); }
  });
  talkBtn.addEventListener("keyup", (e) => {
    if (e.key === "Enter" || e.key === " ") { e.preventDefault(); stopTalk(); }
  });
  const typing = (el) => el && (el.tagName === "INPUT" || el.tagName === "TEXTAREA" || el.tagName === "BUTTON");
  document.addEventListener("keydown", (e) => {
    if (e.code === "Space" && !e.repeat && !typing(document.activeElement)) { e.preventDefault(); startTalk(); }
  });
  document.addEventListener("keyup", (e) => {
    if (e.code === "Space" && !typing(document.activeElement)) { e.preventDefault(); stopTalk(); }
  });
}

// ---------- Typed prompts ----------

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
