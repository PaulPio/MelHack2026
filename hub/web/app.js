// Alfred dashboard uses the hub's existing /ui event stream.
const $ = (id) => document.getElementById(id);
let ws, busy = false, recording = false, mic = null, current = null;
let turns = [], filter = 'all';
const player = new Audio();
const IDLE_HINT = 'Ask Alfred about your notes, email, or Notion pages.';
function el(tag, cls, text) {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text != null) n.textContent = text;
  return n;
}
function applyTheme(theme) {
  if (theme) document.documentElement.dataset.theme = theme;
  const dark = theme ? theme === 'dark' : matchMedia('(prefers-color-scheme: dark)').matches;
  for (const t of ['light', 'dark']) $(`theme-${t}`).setAttribute('aria-pressed', String((t === 'dark') === dark));
}
try { applyTheme(localStorage.getItem('muse-theme')); } catch { applyTheme(null); }
for (const t of ['light', 'dark']) $(`theme-${t}`).addEventListener('click', () => {
  applyTheme(t);
  try { localStorage.setItem('muse-theme', t); } catch {}
});
function setPill(id, on, yes, no) {
  const n = $(id);
  n.textContent = on ? yes : no;
  n.hidden = false;
  n.classList.toggle('on', on);
  n.classList.toggle('off', !on);
}
function setBusy(value) {
  busy = value;
  const offline = !ws || ws.readyState !== WebSocket.OPEN;
  $('ask-btn').disabled = value || offline;
  $('talk').disabled = (!recording && value) || offline || !window.isSecureContext || !navigator.mediaDevices;
  document.querySelectorAll('[data-say]').forEach(b => { b.disabled = value || offline; });
}
function setStatus(text = 'Idle') {
  const mode = /listen/i.test(text) ? 'listening' : /hearing|thinking|transcrib/i.test(text) ? 'thinking' : /speak/i.test(text) ? 'speaking' : 'idle';
  $('orb').dataset.mode = mode;
  $('state').textContent = text === 'Idle' ? 'Ready' : text;
  $('hint').textContent = mode === 'idle' ? IDLE_HINT : text;
}
function setLcd(lines = []) {
  $('lcd-1').textContent = (lines[0] || '').slice(0, 16);
  $('lcd-2').textContent = (lines[1] || '').slice(0, 16);
}
function connect() {
  ws = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ui`);
  ws.onopen = () => { setPill('hub-pill', true, 'Hub online', 'Hub offline'); setBusy(busy); };
  ws.onclose = () => {
    recording = false;
    if (mic) { mic.sending = false; mic.stream.getTracks().forEach(t => { t.enabled = false; }); }
    $('talk').textContent = 'Hold to talk';
    $('talk').classList.remove('live');
    player.pause();
    setPill('hub-pill', false, 'Hub online', 'Hub offline');
    setPill('charm-pill', false, 'Alfred connected', 'Alfred disconnected');
    setStatus('Disconnected');
    setBusy(false);
    setTimeout(connect, 2000);
  };
  ws.onmessage = e => {
    try { handle(JSON.parse(e.data)); } catch (err) { console.warn('Invalid hub event', err); }
  };
  setBusy(busy);
}
function handle(msg) {
  switch (msg.type) {
    case 'snapshot':
      turns = []; current = null; $('requests').replaceChildren();
      setPill('charm-pill', msg.state.charm_connected, 'Alfred connected', 'Alfred disconnected');
      setStatus(msg.state.status); setLcd(msg.state.lcd);
      (msg.history || []).forEach(onEvent);
      setBusy(msg.state.status !== 'Idle'); refreshSummary(); break;
    case 'charm': setPill('charm-pill', msg.connected, 'Alfred connected', 'Alfred disconnected'); break;
    case 'status': setStatus(msg.text); setBusy(msg.text !== 'Idle'); if (msg.text === 'Idle') wakeResumeSoon(); break;
    case 'lcd': setLcd(msg.lines); break;
    case 'audio':
      if ($('speak').checked) { player.src = `/api/audio/${encodeURIComponent(msg.id)}.wav`; player.play().catch(() => {}); }
      break;
    case 'tool': onEvent(msg); if (msg.name === 'save_note') loadNotes(); break;
    case 'heard': case 'reply': case 'error':
      onEvent(msg); if (msg.type === 'error') setBusy(false); break;
  }
}
const TOOL_LABELS = {
  save_note: 'Saved a note', search_notes: 'Searched notes', daily_brief: 'Read the daily brief',
  list_email: 'Listed email', read_email: 'Read email', draft_email: 'Prepared an email draft',
  send_email: 'Email send tool (confirmation required)', search_notion: 'Searched Notion',
  read_notion_page: 'Read a Notion page', save_notion_note: 'Saved a Notion note',
  web_search: 'Searched the web'
};
function onEvent(msg) {
  if (msg.type === 'heard' || (!current && ['reply', 'error', 'tool'].includes(msg.type))) {
    current = { source: msg.source === 'charm' ? 'charm' : 'dashboard', text: msg.type === 'heard' ? msg.text : '', ts: msg.ts, tools: [], node: el('li', 'turn') };
    turns.push(current); $('requests').prepend(current.node);
  }
  if (!current) return;
  if (msg.type === 'tool') current.tools.push(msg);
  if (msg.type === 'reply') current.reply = msg;
  if (msg.type === 'error') current.error = msg;
  render(current); refreshSummary();
}
function render(t) {
  const n = t.node;
  n.dataset.source = t.source;
  n.dataset.state = t.error ? 'error' : t.reply ? 'done' : 'pending';
  const meta = el('div', 'turn-meta');
  meta.append(el('span', 'source', t.source === 'charm' ? 'Spoken to Alfred' : 'From dashboard'), el('time', null, new Date((t.ts || Date.now()/1000)*1000).toLocaleTimeString()));
  const tools = el('div', 'tools');
  for (const tool of t.tools) {
    const chip = el('span', 'tool', TOOL_LABELS[tool.name] || tool.name);
    chip.title = JSON.stringify(tool.args || {}); tools.append(chip);
  }
  const answer = el('div', t.reply || t.error ? 'answer' : 'pending');
  if (t.reply) answer.append(el('span', 'label', 'Alfred said'), el('p', 'headline', t.reply.headline), el('p', 'speech', t.reply.speech));
  else answer.append(el('p', 'speech', t.error ? t.error.text : 'Working on it…'));
  n.replaceChildren(meta, el('p', 'said', t.text), tools, answer);
}
function refreshSummary() {
  const voice = turns.filter(t => t.source === 'charm').length;
  $('n-all').textContent = turns.length; $('n-charm').textContent = voice; $('n-dashboard').textContent = turns.length - voice;
  $('empty').hidden = turns.some(t => filter === 'all' || t.source === filter);
}
for (const b of document.querySelectorAll('.filters button')) b.addEventListener('click', () => {
  filter = b.dataset.filter; $('requests').dataset.filter = filter;
  document.querySelectorAll('.filters button').forEach(x => x.setAttribute('aria-pressed', String(x === b)));
  refreshSummary();
});
function ask(text, voice = false) {
  // A wake-word command arrives while the hub shows "Listening...", which marks the page busy.
  const listening = voice && $('state').textContent.startsWith('Listening');
  if (!text || (busy && !listening) || !ws || ws.readyState !== WebSocket.OPEN) return false;
  ws.send(JSON.stringify({ type: 'ask', text, speak: $('speak').checked, voice }));
  setBusy(true); return true;
}
$('ask-form').addEventListener('submit', e => {
  e.preventDefault(); if (ask($('ask-input').value.trim())) $('ask-input').value = '';
});
for (const b of document.querySelectorAll('[data-say]')) b.addEventListener('click', () => ask(b.dataset.say));
async function loadNotes() {
  const box = $('notes-list');
  try {
    const response = await fetch('/api/notes');
    if (!response.ok) throw new Error('Notes unavailable');
    const notes = await response.json();
    $('notes-count').textContent = notes.length;
    box.replaceChildren(...notes.map(n => {
      const li = el('li', null, n.text); li.append(el('time', null, n.saved.replace('T', ' '))); return li;
    }));
    if (!notes.length) box.append(el('li', 'empty-line', 'No notes yet. Ask Alfred to save a note.'));
  } catch { box.replaceChildren(el('li', 'empty-line', 'Could not load notes.')); }
}
$('notes-refresh').addEventListener('click', loadNotes);
const WORKLET = `
class PcmCapture extends AudioWorkletProcessor {
  constructor() { super(); this.active = false; this.port.onmessage = e => { this.active = e.data; }; }
  process(inputs) {
    const ch = inputs[0][0];
    if (this.active && ch) {
      const pcm = new Int16Array(ch.length);
      for (let i=0;i<ch.length;i++) { const s=Math.max(-1,Math.min(1,ch[i])); pcm[i]=s<0?s*32768:s*32767; }
      this.port.postMessage(pcm.buffer, [pcm.buffer]);
    }
    return true;
  }
}
registerProcessor('pcm-capture', PcmCapture);`;
async function openMic() {
  const stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true } });
  let ctx;
  const url = URL.createObjectURL(new Blob([WORKLET], { type: 'application/javascript' }));
  try {
    ctx = new AudioContext({ sampleRate: 16000 });
    if (ctx.sampleRate !== 16000) throw new Error('16 kHz audio capture is not supported by this browser');
    await ctx.audioWorklet.addModule(url);
    const node = new AudioWorkletNode(ctx, 'pcm-capture');
    const mute = ctx.createGain(); mute.gain.value = 0;
    ctx.createMediaStreamSource(stream).connect(node).connect(mute).connect(ctx.destination);
    const m = { ctx, stream, node, sending: false };
    node.port.onmessage = e => { if (m.sending && ws.readyState === WebSocket.OPEN) ws.send(e.data); };
    stream.getTracks().forEach(t => { t.enabled = false; });
    return m;
  } catch (err) { stream.getTracks().forEach(t => t.stop()); if (ctx) await ctx.close(); throw err; }
  finally { URL.revokeObjectURL(url); }
}
async function startTalk() {
  if (recording || busy || !ws || ws.readyState !== WebSocket.OPEN) return;
  recording = true;
  try {
    if (!mic) mic = await openMic();
    await mic.ctx.resume();
    if (!recording || ws.readyState !== WebSocket.OPEN) return;
    player.pause();
    ws.send(JSON.stringify({ type: 'start', rate: 16000 }));
    mic.sending = true; mic.stream.getTracks().forEach(t => { t.enabled = true; }); mic.node.port.postMessage(true);
    $('talk').classList.add('live'); $('talk').textContent = 'Listening… release to send';
  } catch (err) { recording = false; onEvent({type:'error', text:`Microphone unavailable: ${err.message}`}); }
}
function stopTalk() {
  if (!recording) return;
  recording = false; $('talk').classList.remove('live'); $('talk').textContent = 'Hold to talk';
  if (!mic || !mic.sending) return;
  mic.sending = false; mic.node.port.postMessage(false); mic.stream.getTracks().forEach(t => { t.enabled = false; });
  if (ws.readyState === WebSocket.OPEN) { ws.send(JSON.stringify({ type:'end', speak:$('speak').checked })); setBusy(true); }
}
const talk = $('talk');
if (!window.isSecureContext || !navigator.mediaDevices) $('talk-hint').textContent = 'Microphone needs localhost or HTTPS. Typing still works.';
else {
  talk.addEventListener('pointerdown', e => { talk.setPointerCapture(e.pointerId); startTalk(); });
  for (const event of ['pointerup','pointercancel','lostpointercapture']) talk.addEventListener(event, stopTalk);
  talk.addEventListener('keydown', e => { if (['Enter',' '].includes(e.key)) { e.preventDefault(); if (!e.repeat) startTalk(); } });
  talk.addEventListener('keyup', e => { if (['Enter',' '].includes(e.key)) { e.preventDefault(); stopTalk(); } });
  window.addEventListener('blur', stopTalk);
}
// ---------- Wake word: "Alfred, …" ----------
// The browser's speech recognition listens continuously (free; no Gemini call per utterance).
// Only the command after "Alfred" goes to the agent. Listening pauses while Alfred thinks and
// speaks, so it does not wake itself by saying its own name.
const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
const WAKE_RE = /\b(?:hey|hi|ok|okay)?[\s,]*(?:alfred|alfredo|al fred|elfred|alfrid)\b[\s,.!?:;-]*/i;
const COMMAND_WAIT_MS = 8000;
let wakeOn = false, wakePaused = false, awaitingCommand = false, wakeTimer = null, rec = null;

function wakeHint(text) { $('wake-hint').textContent = text; }

function wakeButton() {
  const b = $('wake');
  b.setAttribute('aria-pressed', String(wakeOn));
  b.textContent = wakeOn ? 'Stop listening for "Alfred"' : 'Start listening for "Alfred"';
  b.classList.toggle('live', wakeOn);
}

function wakeStart() {
  if (!wakeOn || wakePaused || busy || recording || !rec) return;
  try { rec.start(); } catch { /* already running */ }
}

function wakePause() {
  wakePaused = true;
  if (rec) { try { rec.abort(); } catch {} }
}

function wakeResumeSoon() {
  if (!wakeOn || !wakePaused) return;
  const resume = () => setTimeout(() => { wakePaused = false; wakeStart(); }, 700);
  // If the reply is playing in this browser, wait for it to finish so Alfred does not hear itself.
  setTimeout(() => {
    if (!player.paused && !player.ended) player.addEventListener('ended', resume, { once: true });
    else resume();
  }, 1200);
}

function cancelCommandWait() {
  awaitingCommand = false;
  clearTimeout(wakeTimer);
  if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ type: 'wake_cancel' }));
  wakeHint('Didn\'t hear a question. Say "Alfred, …" again.');
}

function sendCommand(text) {
  awaitingCommand = false;
  clearTimeout(wakeTimer);
  wakePause();
  if (!ask(text, true)) { wakePaused = false; wakeStart(); return; }
  wakeHint(`Heard: "${text}"`);
}

function onSpeech(text, isFinal) {
  const match = WAKE_RE.exec(text);
  if (!awaitingCommand && match && ws && ws.readyState === WebSocket.OPEN) {
    // Show "Listening..." on the dashboard and LCD as soon as the name is heard.
    awaitingCommand = true;
    ws.send(JSON.stringify({ type: 'wake' }));
    clearTimeout(wakeTimer);
    wakeTimer = setTimeout(cancelCommandWait, COMMAND_WAIT_MS);
    wakeHint('Listening… ask your question.');
  }
  if (!isFinal || !awaitingCommand) return;
  const command = (match ? text.slice(match.index + match[0].length) : text).trim();
  if (command) sendCommand(command);
  // A bare "Alfred": wait for the next sentence, which arrives as its own final result.
}

function setupWake() {
  const b = $('wake');
  if (!Recognition) {
    b.disabled = true;
    wakeHint('Voice wake needs Chrome or Safari. Hold to talk still works.');
    return;
  }
  rec = new Recognition();
  rec.continuous = true;
  rec.interimResults = true;
  rec.lang = 'en-US';
  rec.onresult = e => {
    for (let i = e.resultIndex; i < e.results.length; i++) {
      onSpeech(e.results[i][0].transcript, e.results[i].isFinal);
    }
  };
  rec.onend = () => { if (wakeOn && !wakePaused && !busy && !recording) setTimeout(wakeStart, 250); };
  rec.onerror = e => {
    if (e.error === 'not-allowed' || e.error === 'service-not-allowed') {
      wakeOn = false; wakeButton();
      wakeHint('Microphone or speech recognition was blocked. Allow it in the browser and try again.');
    } else if (e.error === 'network') {
      wakeHint('Speech recognition needs internet. Retrying…');
    }
  };
  b.addEventListener('click', () => {
    wakeOn = !wakeOn;
    wakePaused = false;
    awaitingCommand = false;
    wakeButton();
    if (wakeOn) { wakeHint('Listening for "Alfred"…'); wakeStart(); }
    else { wakePause(); wakePaused = false; wakeHint('Say "Alfred, …" and your question. Uses the browser\'s speech recognition.'); }
  });
  // Hold to talk takes the mic; wake listening resumes when the turn ends.
  $('talk').addEventListener('pointerdown', () => { if (wakeOn) wakePause(); });
}
setupWake();

const h = new Date().getHours();
$('greeting').textContent = h < 12 ? 'Good morning!' : h < 18 ? 'Good afternoon!' : 'Good evening!';
refreshSummary(); connect(); loadNotes();
