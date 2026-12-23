# Kavach AI

Kavach AI is a privacy gateway that sits between users and a large language model (LLM).
Kavach finds sensitive data in a prompt, swaps it for tokens, and sends only the masked prompt to the LLM.
Then it puts the real values back into the reply, and writes a tamper-evident audit entry with no secrets in it.

```
"Email priya@example.com"                        "Email [EMAIL_1]"
User ──► Kavach: detect ─► mask ───────────────────────────► LLM provider
                                                               (Groq / Gemini / Ollama)
User ◄── Kavach: unmask ◄────────────────────────────────── "Dear [EMAIL_1], ..."
"Dear priya@example.com, ..."    │
                                 └─► audit log: time, provider, {"EMAIL": 1}, status
```

## Stages

| Stage | What it adds | Status |
|---|---|---|
| 1 | `POST /chat` forwards a prompt to an OpenAI-compatible LLM and returns the reply. The provider is chosen in `.env`, and errors such as rate limits (429) come back clearly. | done |
| 2 | Detection: finds sensitive data in prompts; `POST /detect` shows what is found | done |
| 3 | Crypto: replaces sensitive data with tokens before it reaches the LLM, keeps the real values encrypted, and restores them in the reply | done |
| 4 | Audit: a hash-chained log of every `/chat` request, with metadata only | done |
| 5 | Name detection (NER): finds people's names with spaCy and masks them as `[PERSON_1]` | done |
| 6 | Web chat UI at `http://127.0.0.1:8000/`: shows what you typed, what the LLM saw, and the reply with your values put back | done |
| 7 | **Public deployment on Vercel**, with a per-visitor rate limit to protect the API key | done |

## What detection finds

| Type | Example | How false matches are filtered out |
|---|---|---|
| `EMAIL` | `priya@example.com` | pattern only |
| `PHONE` | `98765 43210`, `+91-98765-43210` | Indian mobile: 10 digits starting 6-9 |
| `AADHAAR` | `2345 6789 0124` | 12 digits not starting with 0 or 1, and the **Verhoeff** checksum |
| `PAN` | `ABCPE1234F` | the 4th letter must be a valid holder type (P = person, C = company...) |
| `CREDIT_CARD` | `4111 1111 1111 1111` | 13-19 digits and the **Luhn** checksum |
| `IP_ADDRESS` | `192.168.1.10` | each part must be 0-255 |
| `PERSON` | `Rahul Verma`, `rahul verma` | found by a trained language model, not a pattern ([see below](#name-detection-ner)) |

When two pattern findings overlap, the longer one wins. For example, `9876543210@example.com` is one email, not an email plus a phone number.

**Limits** (good to know for questions):
- Street addresses are not detected: they have no fixed pattern, and the NER model does not label them reliably.
- Only Indian mobile numbers and IPv4 addresses are covered.
- Some false positives remain: any 10-digit number starting 6-9 looks like a phone number, and a version number like `1.2.3.4` looks like an IP address.

## Name detection (NER)

Names have no fixed pattern, so regular expressions cannot find them.
Kavach uses **named-entity recognition (NER)** from [spaCy](https://spacy.io).
spaCy's model was trained on a large hand-labelled collection of text to mark spans as PERSON, ORG, GPE (places) and so on.
It decides from the *context*, so it can recognise a name it has never seen: in "tell Rahul to call", the words around "Rahul" say it is a person.

- **Only people are masked.** Places and organisations are left alone on purpose.
  Masking them would break ordinary questions like "What is the capital of France?", and on their own they rarely identify anyone.
- **The model:** `en_core_web_md` (about 40 MB). On test sentences it found names the small model (`en_core_web_sm`, about 12 MB) missed, such as lowercase `rahul verma` and `I'm Priya`.
  To change the model, set `NER_MODEL` in `.env`.
- **Patterns beat names.** Checksummed patterns are more reliable than a statistical model.
  When the model runs a name into a number, the pattern keeps its type and the rest stays a name.
  For example, the model labels `Priya Sharma 9876543210` as one PERSON; Kavach turns it into `[PERSON_1] [PHONE_1]`.
  Dropping the whole span instead would have leaked the name.
- **Fail closed.** The model is loaded when the server starts. If it is missing, Kavach refuses to start, rather than quietly sending names unmasked.
- **Size limit.** Prompts are limited to 100,000 characters, which keeps name detection under about a second.

**Limits** (good to know for questions). The model is statistical, so it makes mistakes:
- **It misses some names**, often:
  - right after a command word ("Call Priya Sharma on…", "Remind Priya Sharma that…");
  - a lone first name ("Regards, Ananya", "…to call Deepika").

  These are recorded in [tests/test_ner.py](tests/test_ner.py) as expected failures (`xfail`).
- **It over-masks.** Public figures and fictional characters are masked too (`Mahatma Gandhi`, `Harry Potter`), because the model cannot know who is private.
  Sometimes a nearby word gets in: `Remind Rahul Verma` becomes one name, and in `ping 8.8.8.8` the word `ping` is masked.
- **The same person written two ways** (`Rahul Verma`, later `Rahul`) gets two different tokens.
- A larger model (`en_core_web_lg`, or the transformer-based `en_core_web_trf`) may find more names, but it is much bigger and slower. It has not been tested here.

## How masking works

1. **Mask.** Each detected value is replaced with a token such as `[EMAIL_1]` or `[PHONE_2]`.
   - If the same value appears twice, it gets the same token.
   - Numbering restarts with every request, so the provider cannot link two requests through their tokens.
   - If the user already typed a token, such as `[EMAIL_1]`, Kavach picks another number.
2. **Vault.** Kavach records which token stands for which value. Each value is stored **encrypted** with
   [Fernet](https://cryptography.io/en/latest/fernet/): AES-128 plus an HMAC-SHA256 tag, so any change to the
   ciphertext is detected.
3. **Send.** Only the masked prompt goes to the LLM. A system message tells the LLM to copy the tokens exactly.
4. **Unmask.** Kavach swaps the tokens in the reply back for the real values, in a single pass.

**About the key:** a new random key is made each time Kavach starts, and it is kept only in memory.
This works because a vault only lives for one request, and there is no key file to protect.
The downside is that a vault cannot survive a restart. Storing vaults (for example, for multi-turn chats) would need a key kept in `.env`.

**Limits** (good to know for questions):
- Anything detection misses, such as a name the model does not recognise, is sent as typed.
- Restoring a value depends on the LLM copying its token exactly. If it rewrites `[EMAIL_1]` as `EMAIL_1`, that token stays in the reply.

## The audit log

Every `/chat` request adds one line to `audit_log.jsonl`. That includes failed requests, such as rate limits.
You can change the file with `AUDIT_LOG_PATH` in `.env`.

```json
{"time": "2026-12-23T14:05:09.123+00:00", "event": "chat", "provider": "api.groq.com",
 "model": "openai/gpt-oss-120b", "detected": {"EMAIL": 1}, "status": 200,
 "duration_ms": 812, "prev_hash": "4e9b...", "hash": "4611..."}
```

- **Metadata only.** The log never stores the prompt, the masked prompt, the reply or any value.
  It leaves out even the masked prompt, because detection can miss things such as names.
  The code enforces this: the audit module refuses any field that is not on its allowlist.
- **Tamper-evident.** Each entry stores the SHA-256 hash of the entry before it, so the entries form a chain.
  Editing, deleting or reordering an entry breaks the chain at that line. Check the log with:

  ```bash
  python -m kavach.audit            # audit_log.jsonl: 12 entries, chain intact.
  ```
- **Fail-open.** If the log cannot be written (for example, the disk is full), the user still gets the answer.
  The error appears in the server log. The prompt was already masked, so privacy is not affected; only the record of the request is lost.
- `/detect` is not logged, because it sends nothing to the LLM.

**Limits:**
- Someone who can rewrite the *whole* file can recompute every hash.
- Cutting entries off the end is not detected.
- Stopping both needs a secret key (an HMAC chain) or copying the latest hash somewhere safe.
- The chain assumes one server process (the default). Several `--workers` would each write their own chain into the same file.

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt   # includes the spaCy model (~40 MB download)
cp .env.example .env              # then put your own key in .env
```

## Choosing a provider

All three providers offer the same OpenAI-style `/chat/completions` endpoint, so switching only means editing `.env`:

| Provider | LLM_BASE_URL | LLM_MODEL (example) | LLM_API_KEY |
|---|---|---|---|
| Groq | `https://api.groq.com/openai/v1` | `openai/gpt-oss-120b` | needed |
| Gemini | `https://generativelanguage.googleapis.com/v1beta/openai` | a current Flash model ([see below](#using-gemini)) | needed |
| Ollama | `http://localhost:11434/v1` | `llama3.2` | leave empty |

Optional:
- `LLM_TIMEOUT`: seconds to wait for the LLM (default 30).
- `RATE_LIMIT_PER_MINUTE` and `RATE_LIMIT_PER_DAY`: messages each visitor may send (defaults 10 and 100; 0 means no limit).
- `AUDIT_LOG_PATH`: where the audit log goes (default `audit_log.jsonl`, or `stdout` on Vercel).

### Using Gemini

1. Create a key at https://aistudio.google.com/apikey. It is free, and no billing account is needed.
2. Paste the key into `.env` after `LLM_API_KEY=`. Use no quotes and no spaces, and never share the key or put it in the chat.
3. Gemini model names change often, so list the ones your key can use:

   ```bash
   set -a; source .env; set +a
   curl -s -H "x-goog-api-key: $LLM_API_KEY" \
     "https://generativelanguage.googleapis.com/v1beta/models?pageSize=1000" | grep '"name": "models/gemini'
   ```

   Put one name after `LLM_MODEL=`, without the `models/` prefix. A "flash" model is fast and on the free tier.
4. Start Kavach and send a message. If a reply says the key was rejected, check step 2.
   If it reports HTTP 404, the model name is wrong (step 3).

**Privacy note (a good viva point):** Google's pricing page says that on the *free* tier, prompts and replies are
"used to improve our products"; on paid tiers they are not.
That is exactly the situation Kavach is for: only the masked prompt reaches Google.
But detection is not perfect (see the NER limits), so test with made-up data, not real personal details.

The free tier also has low request limits per minute and per day. When Gemini answers 429, Kavach shows the
rate-limit message. If Gemini sends no `Retry-After` time, the message says to wait a moment.

## Run

```bash
uvicorn kavach.main:app --reload
```

Open **http://127.0.0.1:8000/** to use the web chat, or call the API directly:

```bash
curl -X POST http://127.0.0.1:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"prompt": "Say hello in one sentence."}'
# {"reply": "Hello! ...", "model": "openai/gpt-oss-120b", "detected": {}, "masked_prompt": "Say hello in one sentence."}
```

With sensitive data:

```bash
curl -X POST http://127.0.0.1:8000/chat -H "Content-Type: application/json" \
  -d '{"prompt": "Write a one-line note to priya@example.com"}'
# {"reply": "Hi priya@example.com, ...",              <- real value put back
#  "model": "...",
#  "detected": {"EMAIL": 1},                          <- kinds and counts only
#  "masked_prompt": "Write a one-line note to [EMAIL_1]"}   <- exactly what the LLM saw
```

To see what is detected and masked, without calling the LLM (handy if you have no key or hit a rate limit):

```bash
curl -X POST http://127.0.0.1:8000/detect -H "Content-Type: application/json" \
  -d '{"text": "email priya@example.com"}'
# {"findings": [{"type": "EMAIL", "start": 6, "end": 23, "value": "priya@example.com"}],
#  "counts": {"EMAIL": 1},
#  "masked_text": "email [EMAIL_1]"}
```

The interactive API documentation is at http://127.0.0.1:8000/docs.

## The web chat

A single page served by Kavach itself. It is plain HTML, CSS and JavaScript, with no framework and no build step.

- **While you type,** a live preview shows what the LLM *will* see, before you press Send.
  It calls `/detect` 0.3 s after you stop typing.
- **Each message becomes a card** with three parts:
  1. what you wrote, with the private values in yellow;
  2. what the LLM saw, with the tokens in blue;
  3. the reply, with your values put back in green.

  A token the LLM changed, so it could not be put back, stays blue in the reply.
- **Errors appear in the card,** such as "Try again in 7 seconds" for a rate limit, and your text is put back in the box so you can resend it.
- **Each message is sent on its own.** Kavach keeps no chat history, and the page says so.
- **Light and dark mode** follow your system setting, and the layout works on a phone.

**Security:**
- **No XSS (cross-site scripting).** Text from you or the LLM is only ever inserted as text (`textContent`), never as HTML (`innerHTML`).
  A reply containing `<script>` is shown, not run. A test fails if `innerHTML` ever appears in `app.js`.
- **Content-Security-Policy** `default-src 'self'`: the browser runs only scripts and styles from Kavach itself.
  Inline scripts are not allowed, so even injected HTML could not run code.
  This is why all the JavaScript is in `app.js` and not inside the HTML.
- **No CORS needed.** The page and the API come from the same address, so no cross-origin access is opened up.
- The strict policy applies only to the chat page. `/docs` loads its scripts from a CDN, so it keeps working.
- Replies are shown as plain text. Markdown such as `**bold**` is not rendered, which keeps the page simple and safe.

**How it was checked:** besides the tests in `tests/test_ui.py`, the page was driven in Chrome (with Playwright) against a fake LLM.
27 checks passed, covering:
- the preview, highlights and badges;
- Enter and Shift+Enter;
- an XSS reply (shown as text, nothing ran);
- emoji before a name (highlight positions still correct);
- a token the LLM changed;
- rate-limit and too-long errors;
- dark mode and phone width.

That browser check is not part of `pytest`, because it needs Chrome.

## Errors

| Situation | Kavach returns |
|---|---|
| Provider rate limit (429) | **429**, a "try again in N seconds" message and the provider's `Retry-After` header |
| Wrong or missing API key (401/403) | 502, "Check LLM_API_KEY in .env" |
| Unknown or retired model (404) | 502, "Check LLM_MODEL in .env" |
| Provider overloaded (503, e.g. Gemini "high demand") | 503, "Try again in a moment" |
| Provider error or unreachable | 502 |
| Provider too slow | 504 |
| `LLM_BASE_URL` / `LLM_MODEL` missing | 500, which names the missing setting |
| Empty or missing `prompt` | 422 (checked automatically by FastAPI) |

## Tests

```bash
pytest
```

The tests replace the LLM with a fake (`httpx.MockTransport`), so they need no internet connection or API key.

## Deploying to Vercel

Vercel builds Kavach straight from the GitHub repository and gives it a public `https://….vercel.app` address.
After that, every `git push` to `main` deploys the new version automatically.

### One-time setup
1. Sign in at **https://vercel.com** with your GitHub account. The free Hobby plan is enough.
2. Click **Add New… → Project**, find **KavachAI** and click **Import**.
3. Open **Environment Variables** and add these three. Copy the values from your `.env`; for the key, tick **Sensitive**.

   | Name | Value |
   |---|---|
   | `LLM_BASE_URL` | `https://api.groq.com/openai/v1` |
   | `LLM_MODEL` | `openai/gpt-oss-120b` |
   | `LLM_API_KEY` | your Groq key |
4. Click **Deploy**. The first build takes a few minutes, because it installs spaCy and its model.
5. Open the address Vercel shows and send a test message.
6. **Recommended: add a firewall rule.** In the project, go to **Firewall → Configure → New Rule**:
   - **If:** Request Path, Equals, `/chat`.
   - **Then:** Rate Limit, 20 requests per 60 seconds, counted by IP address.
   - Save, then **Publish**.

### What changes on Vercel
- **Entry point.** Vercel looks for `app` in `app.py` at the top of the project. That file only imports `kavach.main:app`.
- **Python version.** It is pinned to 3.13 in `.python-version`, the same as local development.
- **Your keys.** They live in Vercel's environment variables, never in the repository.
  `.env` is in both `.gitignore` and `.vercelignore`.
- **Audit log.** The app's folder on Vercel is read-only, so entries go to the **Logs** tab instead of a file.
  Kavach detects this automatically from Vercel's `VERCEL=1` setting.
  Each running copy of the server starts its own hash chain, and Vercel keeps logs only for a limited time.
  A permanent audit trail would need a database.

### Protecting your API key
Every message anyone sends is paid for by **your** Groq key, so Kavach has two layers of protection:
1. **Kavach's own limit.** Each IP address may send 10 messages per minute and 100 per day.
   Vercel overwrites the `X-Forwarded-For` header with the visitor's real address, so visitors can't fake it.
   (When not on Vercel, that header is ignored.)
   Each running copy of the server counts separately, so this limit is a speed bump, not a wall.
2. **Vercel's firewall rule** (step 6 above) counts across all copies of the server.

People sharing one network, such as a college Wi-Fi, share one IP address and so one limit.
For a classroom demo, raise `RATE_LIMIT_PER_DAY` in Vercel's settings and redeploy.

**Privacy note (viva point):** on Vercel, a visitor's message reaches Kavach's server *before* masking, over HTTPS.
So visitors must trust whoever runs the server; the LLM provider still sees only tokens.
The page asks visitors to use made-up details.

## Project structure

```
app.py          entry point for Vercel (imports kavach.main:app)
.python-version Python version for Vercel (3.13)
.vercelignore   files never uploaded to Vercel (.env, .venv, tests...)
pytest.ini      test settings
kavach/
  main.py       FastAPI app: the chat page (GET /), POST /chat and POST /detect
  static/       the web chat: index.html (structure), style.css (look), app.js (behaviour)
  config.py     reads settings from .env
  gateway.py    talks to the LLM (the only file that does)
  detection.py  finds sensitive data (regex + checksums), and merges in names from ner.py
  ner.py        finds people's names with spaCy (NER)
  crypto.py     masks values as tokens, keeps them encrypted, restores the reply
  audit.py      hash-chained audit log; run `python -m kavach.audit` to verify it
  ratelimit.py  messages per visitor per minute and per day
tests/
  test_chat.py    endpoint tests with a fake LLM
  test_config.py  settings tests
  test_detection.py  detection tests (made-up numbers only)
  test_crypto.py     masking, encryption and restoring, end to end
  test_audit.py      what is (never) logged, the hash chain, tamper detection
  test_ner.py        names found and missed, patterns vs names, fail-closed startup
  test_ui.py         the page is served, security headers, no innerHTML in app.js
  test_ratelimit.py  per-visitor limits, and that refused messages never reach the LLM
  test_deploy.py     Vercel: entry point, audit to the Logs tab, visitor IP, ignored files
  conftest.py        gives every test a temporary audit log and no rate limit
```
