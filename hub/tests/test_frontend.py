"""Frontend contracts; all browser network and audio interactions are mocked."""
import functools
import http.server
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import unittest

WEB = Path(__file__).resolve().parents[1] / "web"
MOCKS = r"""
window.__sent = []; window.__fetches = []; window.__audio = [];
window.Audio = class { pause() {} play() { __audio.push(this.src); return Promise.resolve(); } };
window.WebSocket = class {
  static OPEN = 1;
  constructor() { this.readyState = 1; window.__socket = this; }
  send(value) { __sent.push(value); }
};
window.fetch = async url => {
  __fetches.push(url);
  if (url !== '/api/notes') throw Error('Unexpected route: ' + url);
  return {ok:true, json:async()=>[{text:'Mock saved note',saved:'2026-11-30T10:00:00'}]};
};
"""
CHECKS = r"""
(async () => {
  const check = (value, label) => { if (!value) throw Error(label); };
  try {
    __socket.onopen();
    handle({type:'snapshot',state:{status:'Idle',charm_connected:true,lcd:['Ready','Mock device']},history:[
      {type:'heard',source:'charm',text:'Find my note',ts:1},
      {type:'tool',name:'search_notes',args:{query:'<b>bad</b>'},ts:2},
      {type:'reply',headline:'Found it',speech:'Your mock note',ts:3}
    ]});
    check(document.querySelectorAll('.turn').length === 1, 'snapshot grouped');
    check(document.querySelector('.answer').textContent.includes('Your mock note'), 'reply displayed');
    check($('lcd-2').textContent === 'Mock device', 'LCD mirrored');
    $('speak').checked = false;
    $('ask-input').value = 'Search Notion';
    $('ask-form').dispatchEvent(new Event('submit',{cancelable:true}));
    check(JSON.stringify(JSON.parse(__sent[0])) === JSON.stringify({type:'ask',text:'Search Notion',speak:false}), 'ask contract');
    handle({type:'status',text:'Idle'});
    handle({type:'heard',source:'typed',text:'<img src=x onerror=bad()>',ts:4});
    handle({type:'tool',name:'search_notion',args:{query:'project'},ts:5});
    handle({type:'reply',headline:'Notion',speech:'Mock page',ts:6});
    check(!document.querySelector('.said img'), 'untrusted text escaped');
    check(document.querySelector('.tools').textContent.includes('Searched Notion'), 'supported tool label');
    handle({type:'audio',id:'clip'}); check(__audio.length === 0, 'speech opt out');
    $('speak').checked = true; handle({type:'audio',id:'clip'});
    check(__audio[0] === '/api/audio/clip.wav', 'audio route');
    let stopped = false;
    mic = {ctx:{resume:async()=>{}},stream:{getTracks:()=>[{enabled:false}]},node:{port:{postMessage:()=>{}}},sending:false};
    await startTalk();
    check(JSON.parse(__sent[1]).type === 'start' && JSON.parse(__sent[1]).rate === 16000, '16k start');
    stopTalk(); check(JSON.parse(__sent[2]).type === 'end', 'mic end');
    handle({type:'error',text:'Mock failure',ts:7}); check(!$('ask-btn').disabled, 'error clears busy');
    handle({type:'snapshot',state:{status:'Idle',charm_connected:false,lcd:[]},history:[]});
    check(document.querySelectorAll('.turn').length === 0, 'reconnect resets history');
    await loadNotes(); check($('notes-list').textContent.includes('Mock saved note'), 'notes shown');
    check(__fetches.every(url => url === '/api/notes'), 'no cloud or unsupported routes');
    document.body.append(el('p',null,'FRONTEND_CHECKS_PASSED: snapshot, ask, tools, LCD, audio, microphone, reconnect, notes, escaping'));
  } catch (err) { document.body.append(el('p',null,'FRONTEND_CHECKS_FAILED: '+err.message)); }
})();
"""


class MockHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path == "/":
            html = (WEB / "index.html").read_text(encoding="utf-8")
            # Prevent even font requests from leaving this computer.
            html = "\n".join(line for line in html.splitlines() if 'https://' not in line)
            html = html.replace('<script src="app.js"></script>', '<script>' + MOCKS + '</script><script src="app.js"></script><script>' + CHECKS + '</script>')
            data = html.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        else:
            super().do_GET()


class FrontendTests(unittest.TestCase):
    def test_javascript_syntax(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("Node unavailable")
        result = subprocess.run([node, "--check", str(WEB / "app.js")], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_supported_routes_and_assets(self):
        js = (WEB / "app.js").read_text(encoding="utf-8")
        for route in ("/api/study", "/api/emails", "log_study_session", "study_schedule", "recent_emails"):
            self.assertNotIn(route, js)
        for asset in ("clouds.jpg", "mic-inverted.png"):
            self.assertTrue((WEB / "assets" / asset).is_file())

    def test_mocked_headless_browser(self):
        chrome = next((p for p in [shutil.which("chromium"), shutil.which("google-chrome"),
                      r"C:\Program Files\Google\Chrome\Application\chrome.exe"] if p and Path(p).exists()), None)
        if not chrome:
            self.skipTest("Headless Chrome unavailable")
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(MockHandler, directory=str(WEB)))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory(prefix="alfred-frontend-") as profile:
                result = subprocess.run([chrome, "--headless", "--disable-gpu", "--no-first-run", "--no-default-browser-check", "--disable-background-networking", "--dump-dom", "--virtual-time-budget=3000", "--user-data-dir=" + profile, f"http://127.0.0.1:{server.server_port}/"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=40)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("<p>FRONTEND_CHECKS_PASSED:", result.stdout, result.stdout[-5000:] + result.stderr)
                self.assertNotIn("<p>FRONTEND_CHECKS_FAILED:", result.stdout)
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
