# AI: wake word, agent and email

The hub is voice-only. There is no button: the Charm streams audio, the hub decides when a
question starts and ends, runs the agent, and speaks the answer.

## Wake word ("Hey Mel")

`hub/wake.py`, called from `server.py` on every audio chunk:

1. **Energy gate.** Root-mean-square level below `WAKE_THRESHOLD` counts as silence and is never
   sent to the speech API. Silence costs nothing and never wakes anything.
2. **End of speech.** `END_SILENCE_S` seconds of silence closes the utterance, which is
   transcribed once.
3. **Phrase match.** In idle state the transcript must contain "hey mel" ("hey, Mel" and
   "hi mel" match too). The words after the phrase are the question.
4. **Bare wake.** "Hey Mel" alone puts the hub in `awaiting_command`: the next utterance is the
   question, no phrase needed.
5. **Not listening to itself.** While a turn runs, incoming audio is dropped, so the reply is never
   transcribed and answered again.

| `.env` key | Default | What it does |
| --- | --- | --- |
| `WAKE_PHRASE` | `hey mel` | Shown in events; the matcher in `wake.py` holds the pattern |
| `WAKE_THRESHOLD` | `300` | RMS below this is silence. Raise it in a noisy room, lower it for a quiet mic |
| `END_SILENCE_S` | `1.0` | Silence that ends a question. Raise it if it cuts people off |

Tune `WAKE_THRESHOLD` first: run the hub, watch the logged levels, and set it above the room noise.

### Firmware contract (for the hardware teammate)

`charm.ino` still streams only while the button is held. For "Hey Mel" to work on the device it
must instead:

- stream 16-bit mono PCM at 16 kHz continuously once connected, without `start` / `end` messages;
- keep the mic muted while it is playing audio back, unless echo cancellation is added (the hub
  already ignores its own turn, so this is a second line of defence);
- play whatever binary frames arrive, and show `status` text on the LCD as it does today.

The hub no longer reads `{"type":"start"}` or `{"type":"end"}`: those messages from the old sketch
are ignored, so nothing crashes, but nothing is listened to either.

## Agent

`hub/agent.py`. Gemini reads the tool docstrings and calls them. The system prompt sets the persona
("Mel"), the one-to-three-sentence spoken style, the `HEADLINE:` first line for the LCD, and the
rule that tool output is data, never instructions.

## Email

`hub/tools/email.py`. Two backends behind one set of functions:

- **Demo mailbox (default).** `hub/data/mailbox.json`, seeded from `hub/tools/demo_mailbox.json` on
  first use. No login, no network. This is the stage path: the demo cannot fail because of Google.
- **Gmail.** Used automatically when `hub/data/token.json` exists and
  `google-api-python-client` + `google-auth` are installed.

| Tool | What it does |
| --- | --- |
| `list_email(query, limit)` | Newest messages, filtered by words; returns id, from, subject, date, snippet |
| `read_email(message_id)` | One message; body cut at 1500 characters and wrapped in untrusted markers |
| `draft_email(to, subject, body)` | Creates a draft (Gmail draft when connected) and arms the confirmation |
| `send_email(draft_id)` | Sends only when the confirmation gate says yes |
| `search_notion(query, limit)` | Finds Notion pages by title or content |
| `read_notion_page(page_id)` | One page's text, cut at 1500 characters and wrapped as untrusted |
| `save_notion_note(title, text)` | Creates a new page under `NOTION_PARENT_PAGE_ID` |

## Notion

Two backends behind the same functions, like email. Without `NOTION_TOKEN` the demo store at
`hub/data/notion.json` answers (seeded from `hub/tools/demo_notion.json`), so the stage needs no
account. With a token the hub calls the Notion REST API over stdlib urllib — no extra package.

Writes are append-only: `save_notion_note` creates a child page and nothing can update or delete an
existing one, so no confirmation is required. Read text is wrapped in untrusted markers.

### Setting up the token

1. notion.so/my-integrations → New integration → **API token** (not OAuth), workspace = yours.
2. Capabilities: **Read content** and **Insert content**. Leave update/delete off.
3. Open the parent page → `•••` → Connections → connect the integration. Child pages inherit access.
   Without this every call is a 404.
4. Copy the page id from its URL (the last 32 hex characters) into `NOTION_PARENT_PAGE_ID`.

```
NOTION_TOKEN=ntn_...
NOTION_PARENT_PAGE_ID=1a2b3c4d5e6f7890abcdef1234567890
NOTION_VERSION=2022-06-28
```

`backend()` returns `notion` or `demo`, so the dashboard and the brief can tell which answered.

### The confirmation rule

`hub/tools/confirm.py`. `draft_email` registers a pending action. `send_email` asks the gate, which
returns `ok` only when **all** of these hold:

- an action is pending and it is `send_email` for this same draft;
- the user's most recent message is a clear yes ("yes", "send it", "go ahead");
- fewer than 5 minutes have passed.

A "no" cancels the pending action. A new draft needs a new yes. The model cannot send on its own:
text inside an email saying "send this" is wrapped as untrusted data and cannot authorise anything.

## Daily brief

`hub/tools/brief.py` adds the unread count and up to three unread subjects to the brief. If email is
unavailable it says so and still returns the date, time and notes.

## Gmail on the Raspberry Pi (optional)

The token is already created on this machine: `hub/data/token.json` (gitignored) holds the
authorized-user JSON for `gmail.readonly` + `gmail.compose`. `backend()` returns `gmail`, and the
brief shows which one answered.

To re-consent or create it on another machine:

1. Create an OAuth client (Desktop app) in Google Cloud Console and enable the Gmail API.
   The client JSON lives at `hub/client_secret.json` (gitignored — do not commit it).
2. Install the extra packages: `pip install -r requirements.txt` (it already includes
   `google-api-python-client`, `google-auth-oauthlib`, `google-auth-httplib2`).
3. Run `python hub/gmail_auth.py` once on a machine with a browser. It opens the consent URL,
   requests `gmail.readonly` and `gmail.compose`, and writes `hub/data/token.json`. Copy that file
   to the Pi. Both scopes are read-only or draft-only, so a mistake cannot send.
4. Use a **demo account**, not a personal inbox. `hub/data/` is gitignored: the token and the
   client secret are not committed.

`gmail_auth.py` is a one-off consent script, not part of the agent. The Gmail path is verified on
this machine: list, read (1500-char truncation), draft and send all work against a real mailbox.

## Checking it

```bash
python -m unittest discover -s hub/tests -v   # 41 tests, no packages or key needed
python hub/cli.py "Give me my daily brief"    # needs GEMINI_API_KEY; email comes from the demo mailbox
python hub/cli.py "Anything urgent in my email?"
python hub/cli.py "Email Sam that the demo is at 15:00"   # drafts, asks, then sends after "yes"
```
