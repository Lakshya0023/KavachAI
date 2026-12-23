<div align="center">

<img src="https://capsule-render.vercel.app/api?type=waving&color=0:0b1020,55:1d3f99,100:2f5bd3&height=260&section=header&text=Kavach%20AI&fontSize=86&fontColor=ffffff&animation=fadeIn&fontAlignY=38&desc=Use%20any%20LLM.%20Keep%20your%20data%20private.&descAlignY=60&descSize=22" alt="Kavach AI banner: Use any LLM. Keep your data private." width="100%"/>

<img src="https://readme-typing-svg.demolab.com?font=JetBrains+Mono&weight=600&size=20&duration=2600&pause=900&color=2F5BD3&center=true&vCenter=true&width=900&lines=Find+personal+data+in+every+prompt;Swap+it+for+tokens+before+the+LLM+sees+it;Keep+the+real+values+encrypted+in+memory;Put+them+back+into+the+reply;Prove+it+with+a+tamper-evident+audit+log" alt="What Kavach AI does"/>

<br/>

**A privacy gateway that sits between you and a large language model. Kavach finds personal data in your prompt, swaps it for tokens, and sends only the masked version to the LLM. Then it puts the real values back into the reply. Every chat sent to the LLM leaves a tamper-evident audit entry with no personal data in it.**

<sub><i>Kavach</i> (कवच) means "armour" in Hindi.</sub>

<br/><br/>

<a href="https://kavachai-smoky.vercel.app"><img src="https://img.shields.io/badge/▶_Live_demo-kavachai--smoky.vercel.app-2F5BD3?style=for-the-badge" alt="Live demo"/></a>

<br/><br/>

[![Python](https://img.shields.io/badge/Python-3.13-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-API-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![spaCy](https://img.shields.io/badge/spaCy-NER-09A3D5?style=for-the-badge&logo=spacy&logoColor=white)](https://spacy.io/)
[![Fernet](https://img.shields.io/badge/Fernet-AES--128_+_HMAC-1D3F99?style=for-the-badge)](https://cryptography.io/en/latest/fernet/)
[![JavaScript](https://img.shields.io/badge/Vanilla_JS-no_build_step-F7DF1E?style=for-the-badge&logo=javascript&logoColor=black)](kavach/static/app.js)
[![Vercel](https://img.shields.io/badge/Deployed_on-Vercel-000000?style=for-the-badge&logo=vercel&logoColor=white)](https://kavachai-smoky.vercel.app)

<br/>

[![Detection](https://img.shields.io/badge/Detection-regex_·_checksums_·_NER-2F5BD3?style=flat-square)](#-what-it-detects)
[![Providers](https://img.shields.io/badge/LLMs-Groq_·_Gemini_·_Ollama-2F5BD3?style=flat-square)](#-choosing-an-llm)
[![Audit](https://img.shields.io/badge/Audit-SHA--256_hash_chain-111111?style=flat-square)](#-the-audit-log)
[![Web security](https://img.shields.io/badge/Web-strict_CSP-111111?style=flat-square)](#-security-model)
[![Tests](https://img.shields.io/badge/Tests-155_passing-16A34A?style=flat-square&logo=pytest&logoColor=white)](#-testing)

<br/>

<a href="#-overview">Overview</a> &nbsp;·&nbsp;
<a href="#-screenshots">Screenshots</a> &nbsp;·&nbsp;
<a href="#-features">Features</a> &nbsp;·&nbsp;
<a href="#-what-it-detects">Detection</a> &nbsp;·&nbsp;
<a href="#-how-masking-works">Masking</a> &nbsp;·&nbsp;
<a href="#-architecture">Architecture</a> &nbsp;·&nbsp;
<a href="#-security-model">Security</a> &nbsp;·&nbsp;
<a href="#-quick-start">Quick start</a> &nbsp;·&nbsp;
<a href="#-api-reference">API</a> &nbsp;·&nbsp;
<a href="#-known-limits">Limits</a>

<br/><br/>

<a href="https://kavachai-smoky.vercel.app"><img src="docs/screenshots/chat-dark.png" alt="Kavach AI chat: the name and email you wrote, the tokens the LLM saw instead, and the reply with the name put back" width="100%"/></a>

</div>

<br/>

## ✦ At a glance

<div align="center">

| 🔍 **7** | 🧮 **2** | 🤖 **3** | 🔐 **128-bit** | 🧾 **0** | ✅ **155** |
|:---:|:---:|:---:|:---:|:---:|:---:|
| Types of personal data detected | Checksum algorithms (Luhn, Verhoeff) | LLM providers, switched in `.env` | AES encryption for held values | Prompts, replies or values in the audit log | Tests passing |

</div>

<br/>

## ✦ Overview

People paste names, phone numbers and ID numbers into AI chats every day, and all of it reaches the provider. **Kavach lets you keep using the LLM without handing over the personal data it finds.**

<div align="center">

| | What it looks like |
|:---|:---|
| ✍️ **You write** | `Write a reminder to Rahul Verma (rahul.verma@example.com). My phone is 98765 43210.` |
| 🤖 **The LLM sees** | `Write a reminder to [PERSON_1] ([EMAIL_1]). My phone is [PHONE_1].` |
| 💬 **The LLM answers** | `Hi [PERSON_1], just a quick reminder…` |
| ✅ **You read** | `Hi Rahul Verma, just a quick reminder…` |

</div>

```mermaid
flowchart LR
    U(["👤 Your prompt"]) --> D["🔍 Detect<br/>regex · checksums · NER"]
    D --> M["🎭 Mask<br/>values become tokens"]
    M --> L["🤖 LLM<br/>sees tokens only"]
    L --> R["🔓 Unmask<br/>tokens become values"]
    R --> O(["💬 Your reply"])
    M -. "real values, encrypted" .-> V[("🔐 Vault<br/>in memory, one request")]
    V -.-> R
    L -.-> A["🧾 Audit log<br/>metadata only"]

    classDef user fill:#fde7b0,stroke:#5c4200,color:#5c4200
    classDef work fill:#1d3f99,stroke:#0b1020,color:#fff
    classDef out fill:#d4f1de,stroke:#145c2e,color:#145c2e
    classDef ext fill:#111,stroke:#111,color:#fff
    class U user
    class D,M,R,V,A work
    class L ext
    class O out
```

<br/>

## ✦ Screenshots

<div align="center">

<table>
  <tr>
    <td width="69%"><img src="docs/screenshots/live-preview.png" alt="Live preview: the PAN and phone number are already masked before the message is sent"/></td>
    <td width="31%" rowspan="2"><img src="docs/screenshots/mobile.png" alt="Kavach AI on a phone in dark mode"/></td>
  </tr>
  <tr>
    <td><img src="docs/screenshots/chat-light.png" alt="A finished chat in light mode"/></td>
  </tr>
</table>

<sub>Captured from the live site with made-up details. 🟨 found in your message &nbsp;·&nbsp; 🟦 what the LLM saw &nbsp;·&nbsp; 🟩 put back in the reply</sub>

</div>

<br/>

## ✦ Features

<div align="center">

| 🔍 Detect | 🎭 Protect | 🧾 Prove |
|:---|:---|:---|
| Emails, phones, Aadhaar, PAN, cards, IPs and names | Only the masked prompt goes to the LLM | One audit entry for every request sent to the LLM |
| Luhn and Verhoeff checksums reject look-alike numbers | Real values are encrypted with Fernet, in memory only | SHA-256 hash chain shows edits, deletions and reordering |
| spaCy NER finds names from context | A fresh key every start, never written to disk | A field allowlist keeps prompts and values out of the log |
| Live preview shows the masked text as you type | Token numbers restart on every request | One command verifies the whole chain |
| `/detect` tests detection without calling an LLM | Refuses to start if the name model is missing | The reply card shows exactly what the LLM saw |

</div>

<details>
<summary><b>More about the web chat</b></summary>
<br/>

A single page served by Kavach itself: plain HTML, CSS and JavaScript, with no framework and no build step.

- **Live preview:** 0.3 s after you stop typing, it shows what the LLM *will* see, before you press Send.
- **Three-part cards:** what you wrote (yellow), what the LLM saw (blue), and the reply with your values put back (green). A token the LLM changed stays blue.
- **Clear errors:** messages such as "Try again in 7 seconds" appear in the card, and your text goes back in the box so you can resend it.
- **No chat history:** each message is sent on its own, and the page says so.
- **Light and dark mode** follow your system setting, and the layout works on a phone.
- **Plain-text replies:** Markdown such as `**bold**` is not rendered, which keeps the page simple and safe.

</details>

<br/>

## ✦ What it detects

<div align="center">

| Type | Example | How it is checked |
|:---|:---|:---|
| 📧 `EMAIL` | `priya@example.com` | Pattern |
| 📱 `PHONE` | `98765 43210`, `+91-98765-43210` | Indian mobile: 10 digits starting 6–9 |
| 🪪 `AADHAAR` | `2345 6789 0124` | 12 digits, not starting with 0 or 1, and the **Verhoeff** checksum |
| 🧾 `PAN` | `ABCPE1234F` | The 4th letter must be a valid holder type (P = person, C = company…) |
| 💳 `CREDIT_CARD` | `4111 1111 1111 1111` | 13–19 digits and the **Luhn** checksum |
| 🌐 `IP_ADDRESS` | `192.168.1.10` | IPv4, each part 0–255 |
| 👤 `PERSON` | `Rahul Verma`, `rahul verma` | spaCy named-entity recognition |

</div>

When two patterns overlap, the longer one wins: `9876543210@example.com` is one email, not an email plus a phone number.

### Finding names

Names have no fixed pattern, so a regular expression can't find them. Kavach uses **named-entity recognition (NER)** from [spaCy](https://spacy.io), which decides from context. In "tell Rahul to call", the words around "Rahul" say it is a person, even if the model has never seen that name.

- **Only people are masked.** Masking places and organisations would break ordinary questions like "What is the capital of France?".
- **Patterns beat names.** If the model labels `Priya Sharma 9876543210` as one person, Kavach turns it into `[PERSON_1] [PHONE_1]`, so neither part leaks.
- **Fail closed.** If the model is missing, Kavach refuses to start instead of quietly sending names unmasked.

<details>
<summary><b>Which model, and why</b></summary>
<br/>

The default is `en_core_web_md` (about 40 MB). On test sentences it found names that the small model, `en_core_web_sm` (about 12 MB), missed, such as lowercase `rahul verma` and `I'm Priya`. Set `NER_MODEL` in `.env` to change it.

A larger model (`en_core_web_lg`, or the transformer-based `en_core_web_trf`) may find more names, but it is much bigger and slower. It has not been tested here.

Prompts are limited to 100,000 characters, which keeps name detection under about a second.

</details>

<br/>

## ✦ How masking works

```mermaid
sequenceDiagram
    autonumber
    actor U as You
    participant K as Kavach
    participant V as Vault (encrypted)
    participant L as LLM provider
    participant A as Audit log

    U->>K: Email priya@example.com
    K->>K: Detect: 1 EMAIL
    K->>V: Store EMAIL_1 = encrypted value
    K->>L: Email [EMAIL_1]
    L-->>K: Dear [EMAIL_1], ...
    K->>A: Time, model, EMAIL x 1, status 200
    K->>V: Look up EMAIL_1
    V-->>K: priya@example.com
    K-->>U: Dear priya@example.com, ...
```

1. **Mask.** Each value becomes a token such as `[EMAIL_1]`. The same value always gets the same token, and if you already typed `[EMAIL_1]` yourself, Kavach picks another number.
2. **Vault.** The real values are held **encrypted** with [Fernet](https://cryptography.io/en/latest/fernet/): AES-128 plus an HMAC-SHA256 tag, so any change to the ciphertext is detected.
3. **Send.** Only the masked prompt goes to the LLM, with a system message telling it to copy the tokens exactly.
4. **Unmask.** Tokens in the reply are swapped back in a single pass.

> [!NOTE]
> The encryption key is random, made at every start and kept only in memory. That is enough because a vault lives for one request, and it means there is no key file to protect.

<br/>

## ✦ The audit log

Every `/chat` request that reaches the LLM step adds one line to `audit_log.jsonl`, including ones the provider refused or that timed out:

```json
{"time": "2026-12-23T14:05:09.123+00:00", "event": "chat", "provider": "api.groq.com",
 "model": "openai/gpt-oss-120b", "detected": {"EMAIL": 1}, "status": 200,
 "duration_ms": 812, "prev_hash": "4e9b...", "hash": "4611..."}
```

Each entry stores the hash of the one before it, so changing the past breaks the chain:

```mermaid
flowchart LR
    G["Genesis<br/>000…0"] --> E1["Entry 1<br/>hash = H(entry 1)"]
    E1 -- "prev_hash" --> E2["Entry 2<br/>hash = H(entry 2)"]
    E2 -- "prev_hash" --> E3["Entry 3<br/>hash = H(entry 3)"]

    classDef link fill:#1d3f99,stroke:#0b1020,color:#fff
    class G,E1,E2,E3 link
```

```bash
python -m kavach.audit      # audit_log.jsonl: 12 entries, chain intact.
```

- **Metadata only.** The prompt, the masked prompt, the reply and the values are never stored. The code refuses any field that is not on its allowlist.
- **Fail open.** If the log can't be written, you still get your answer and the error goes to the server log. The prompt was already masked, so only the record is lost.
- **`/detect` is not logged,** because it sends nothing to the LLM.

<br/>

## ✦ Architecture

```mermaid
flowchart TB
    subgraph Browser["🌐 Browser"]
        P["Web chat<br/>HTML · CSS · vanilla JS"]
    end

    subgraph Kavach["🛡️ Kavach (FastAPI)"]
        MAIN["main.py<br/>GET / · POST /detect · POST /chat"]
        RL["ratelimit.py<br/>per-visitor limits, /chat only"]
        DET["detection.py<br/>regex + checksums"]
        NER["ner.py<br/>spaCy names"]
        CR["crypto.py<br/>mask · vault · unmask"]
        GW["gateway.py<br/>the only file that calls the LLM"]
        AU["audit.py<br/>hash-chained log"]
    end

    LLM["🤖 Groq / Gemini / Ollama"]

    P <--> MAIN
    MAIN --> RL
    MAIN --> DET
    DET --> NER
    MAIN --> CR
    MAIN --> GW
    MAIN --> AU
    GW -- "masked prompt" --> LLM

    classDef blue fill:#1d3f99,stroke:#0b1020,color:#fff
    classDef ext fill:#111,stroke:#111,color:#fff
    class GW,CR blue
    class LLM ext
```

<div align="center">

| Layer | Technology | Responsibility |
|:---|:---|:---|
| 🎨 **Web chat** | HTML, CSS, JavaScript | Live preview, colour-coded cards, errors |
| ⚙️ **API** | FastAPI, Pydantic | Endpoints, input validation, security headers |
| 🔍 **Detection** | Python `re`, Luhn, Verhoeff, spaCy | Finds personal data and resolves overlaps |
| 🎭 **Crypto** | `cryptography` (Fernet) | Tokens, encrypted vault, restoring the reply |
| 🤖 **Gateway** | httpx | Calls any OpenAI-compatible provider and maps its errors |
| 🧾 **Audit** | SHA-256, JSON Lines | Records metadata and verifies the chain |
| ☁️ **Hosting** | Vercel | Deploys `main` on every push |

</div>

<br/>

## ✦ Security model

<div align="center">

| # | Layer | What it does |
|:---:|:---|:---|
| 1 | **Masking** | Detected values never reach the LLM provider |
| 2 | **Encrypted vault** | A vault that gets printed or logged shows tokens, never values |
| 3 | **Unlinkable tokens** | Numbering restarts each request, so the provider can't link two requests through their tokens |
| 4 | **Fail-closed startup** | No name model means no server, so names are never skipped silently |
| 5 | **Audit allowlist** | Prompts, replies and values can't be logged by mistake |
| 6 | **No `innerHTML`** | Text is only inserted as text, so a reply containing `<script>` is shown, not run. A test enforces this |
| 7 | **Content-Security-Policy** | `default-src 'self'`: the chat page runs only Kavach's own scripts and can't be framed |
| 8 | **Rate limits** | 10 messages a minute and 100 a day per visitor, to protect the owner's API key |

</div>

> [!IMPORTANT]
> On the hosted demo, your message reaches Kavach's server over HTTPS *before* it is masked, so you are trusting whoever runs that server. Please use made-up details there. For real data, run Kavach on your own machine.

<br/>

## ✦ Quick start

**Prerequisites:** Python 3.13 (the version used in development and on Vercel), and either a free [Groq](https://console.groq.com) or [Gemini](https://aistudio.google.com/apikey) key, or [Ollama](https://ollama.com) installed locally.

```bash
# 1. Clone
git clone https://github.com/Lakshya0023/KavachAI.git
cd KavachAI

# 2. Install (includes the spaCy model, about 40 MB)
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 3. Add your settings, then put your own key in .env
cp .env.example .env

# 4. Start
uvicorn kavach.main:app --reload      # → http://127.0.0.1:8000
```

> [!WARNING]
> Never commit `.env` or share your key. `.env` is already in `.gitignore` and `.vercelignore`; keep it that way.

### Try it without an API key

`/detect` shows what would be masked, without calling an LLM:

```bash
curl -X POST http://127.0.0.1:8000/detect \
  -H "Content-Type: application/json" \
  -d '{"text": "email priya@example.com"}'
```

```json
{"findings": [{"type": "EMAIL", "start": 6, "end": 23, "value": "priya@example.com"}],
 "counts": {"EMAIL": 1},
 "masked_text": "email [EMAIL_1]"}
```

The server still needs to be running, but `LLM_API_KEY` can stay unset.

<br/>

## ✦ Choosing an LLM

All three providers offer the same OpenAI-style endpoint, so switching only means editing `.env`:

<div align="center">

| Provider | `LLM_BASE_URL` | `LLM_MODEL` (example) | `LLM_API_KEY` |
|:---|:---|:---|:---|
| **Groq** | `https://api.groq.com/openai/v1` | `openai/gpt-oss-120b` | Needed |
| **Gemini** | `https://generativelanguage.googleapis.com/v1beta/openai` | A current Flash model | Needed |
| **Ollama** | `http://localhost:11434/v1` | `llama3.2` | Leave empty |

</div>

With Ollama, nothing leaves your machine at all.

<details>
<summary><b>Optional settings</b></summary>
<br/>

| Variable | Default | Purpose |
|:---|:---|:---|
| `LLM_TIMEOUT` | `30` | Seconds to wait for the LLM |
| `RATE_LIMIT_PER_MINUTE` | `10` | Messages per visitor per minute (0 = no limit) |
| `RATE_LIMIT_PER_DAY` | `100` | Messages per visitor per day (0 = no limit) |
| `AUDIT_LOG_PATH` | `audit_log.jsonl` | Where the audit log goes (`stdout` on Vercel) |
| `NER_MODEL` | `en_core_web_md` | spaCy model used to find names |

</details>

<details>
<summary><b>Setting up Gemini, step by step</b></summary>
<br/>

1. Create a key at [aistudio.google.com/apikey](https://aistudio.google.com/apikey). It is free, and no billing account is needed.
2. Paste it into `.env` after `LLM_API_KEY=`, with no quotes and no spaces.
3. Gemini model names change often, so list the ones your key can use:

   ```bash
   set -a; source .env; set +a
   curl -s -H "x-goog-api-key: $LLM_API_KEY" \
     "https://generativelanguage.googleapis.com/v1beta/models?pageSize=1000" | grep '"name": "models/gemini'
   ```

   Put one name after `LLM_MODEL=`, without the `models/` prefix. A "flash" model is fast and on the free tier.
4. Start Kavach and send a message. If the key is rejected, check step 2. If the model is not offered, check step 3.

**Privacy note:** Google's pricing page says that free-tier prompts and replies are "used to improve our products", while paid-tier ones are not. That is exactly the situation Kavach is for: only the masked prompt reaches Google. Detection is not perfect, though, so test with made-up data.

The free tier also has low request limits per minute and per day. When Gemini answers 429, Kavach shows the rate-limit message.

</details>

<br/>

## ✦ API reference

| Method | Endpoint | Purpose |
|:---|:---|:---|
| `GET` | `/` | The web chat |
| `POST` | `/chat` | Mask the prompt, ask the LLM, restore the reply |
| `POST` | `/detect` | Show what would be found and masked, without calling the LLM |
| `GET` | `/docs` | Interactive API documentation |

```bash
curl -X POST http://127.0.0.1:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"prompt": "Write a one-line note to priya@example.com"}'
```

```jsonc
{
  "reply": "Hi priya@example.com, ...",                        // real value put back
  "model": "openai/gpt-oss-120b",
  "detected": {"EMAIL": 1},                                    // kinds and counts only
  "masked_prompt": "Write a one-line note to [EMAIL_1]"        // exactly what the LLM saw
}
```

<details>
<summary><b>Error responses</b></summary>
<br/>

| Situation | Kavach returns |
|:---|:---|
| Too many messages from one visitor | **429** with the seconds to wait and a `Retry-After` header |
| Provider rate limit (429) | **429**, a "try again" message and the provider's `Retry-After` header, if it sent one |
| Wrong or missing API key (401/403) | **502**, "Check LLM_API_KEY in .env" |
| Unknown or retired model (404) | **502**, "Check LLM_MODEL in .env" |
| Provider overloaded (503) | **503**, "Try again in a moment" |
| Other provider error, or unreachable | **502** |
| Provider too slow | **504** |
| `LLM_BASE_URL` or `LLM_MODEL` missing | **500**, naming the missing setting |
| Empty, missing or too-long `prompt` | **422**, checked by FastAPI |

</details>

<br/>

## ✦ Deploy to Vercel

1. Import the repository at [vercel.com/new](https://vercel.com/new). The free Hobby plan is enough.
2. Under **Environment Variables**, add `LLM_BASE_URL`, `LLM_MODEL` and `LLM_API_KEY`. Tick **Sensitive** for the key.
3. Click **Deploy**. The first build takes a few minutes, because it installs spaCy and its model.
4. **Recommended:** go to **Firewall → Configure → New Rule**. If *Request Path* equals `/chat`, then *Rate Limit* to 20 requests per 60 seconds by IP address. Save, then **Publish**.

Every push to `main` redeploys automatically.

<details>
<summary><b>What changes on Vercel</b></summary>
<br/>

- **Entry point.** Vercel looks for `app` in `app.py`. That file only imports `kavach.main:app`.
- **Python version.** Pinned to 3.13 in `.python-version`.
- **Audit log.** The app's folder is read-only there, so entries go to the **Logs** tab instead of a file. Each running copy of the server starts its own hash chain, and Vercel keeps logs only for a limited time. A permanent audit trail would need a database.
- **Rate limits.** Vercel overwrites `X-Forwarded-For` with the visitor's real address, so visitors can't fake it. Anywhere else, Kavach ignores that header. Each running copy counts separately, so Kavach's own limit is a speed bump, not a wall. The firewall rule counts across all copies.
- **Shared networks.** People on one network, such as a college Wi-Fi, share one IP address and so one limit. For a classroom demo, raise `RATE_LIMIT_PER_DAY` and redeploy.

</details>

<br/>

## ✦ Project structure

```text
KavachAI/
├── app.py                  # Entry point for Vercel (imports kavach.main:app)
├── kavach/
│   ├── main.py             # FastAPI app: chat page, /chat, /detect
│   ├── detection.py        # Regex + checksums, merged with names from ner.py
│   ├── ner.py              # Finds people's names with spaCy
│   ├── crypto.py           # Tokens, encrypted vault, restoring the reply
│   ├── gateway.py          # Talks to the LLM (the only file that does)
│   ├── audit.py            # Hash-chained log, plus the verify command
│   ├── ratelimit.py        # Messages per visitor per minute and per day
│   ├── config.py           # Reads settings from .env
│   └── static/             # Web chat: index.html · style.css · app.js
├── tests/                  # 9 test files, all using a fake LLM
├── docs/screenshots/       # Images used in this README
├── .env.example            # Settings template for all three providers
└── requirements.txt        # Dependencies, including the spaCy model
```

<br/>

## ✦ Testing

```bash
pytest      # 155 passed, 3 xfailed
```

The tests replace the LLM with a fake, so they need no internet connection and no API key. The 3 expected failures are names the model is known to miss, recorded on purpose so the limit stays visible.

| Suite | Covers |
|:---|:---|
| `test_detection` | Every pattern, both checksums, overlaps (made-up numbers only) |
| `test_ner` | Names found and missed, patterns vs names, fail-closed startup |
| `test_crypto` | Masking, encryption and restoring, end to end |
| `test_audit` | What is never logged, the hash chain, tamper detection |
| `test_chat` · `test_config` | Endpoints with a fake LLM, provider errors, settings |
| `test_ui` | Security headers, no `innerHTML` in `app.js` |
| `test_ratelimit` · `test_deploy` | Per-visitor limits, Vercel entry point, visitor IP |

The chat page was also driven in Chrome with Playwright against a fake LLM. 27 checks passed, including an XSS reply, emoji before a name, dark mode and phone width. That check is not part of `pytest`, because it needs Chrome.

<br/>

## ✦ Known limits

A privacy tool should be honest about what it can't do.

- **Detection is not perfect.** Anything it misses is sent as typed. It often misses a lone first name ("Regards, Ananya") or a name right after a command word ("Call Priya Sharma on…").
- **It does not detect** street addresses, passwords, API keys, non-Indian phone numbers or IPv6 addresses.
- **It sometimes masks too much.** Public figures are masked too, any 10-digit number starting 6–9 looks like a phone, and a version number like `1.2.3.4` looks like an IP address.
- **One person, two tokens.** `Rahul Verma` and a later `Rahul` get different tokens.
- **Restoring depends on the LLM.** If it rewrites `[EMAIL_1]` as `EMAIL_1`, that token stays in the reply.
- **The audit chain has no secret key.** Someone who can rewrite the *whole* file can recompute every hash, and cutting entries off the end is not detected. It also assumes one server process per log file.

<br/>

## ✦ Roadmap

- [x] Gateway for any OpenAI-compatible LLM
- [x] Pattern detection with checksums
- [x] Token masking with an encrypted vault
- [x] Hash-chained audit log
- [x] Name detection with spaCy
- [x] Web chat with live preview
- [x] Public deployment with rate limits
- [ ] Detect API keys and passwords
- [ ] Detect street addresses and international phone numbers
- [ ] Multi-turn chats with stored, encrypted vaults
- [ ] HMAC-signed audit chain, saved in a database

<br/>

<div align="center">

**Built by [Lakshya Gupta](https://github.com/Lakshya0023)**

If Kavach AI helped you, consider giving it a ⭐

<img src="https://capsule-render.vercel.app/api?type=waving&color=0:2f5bd3,45:1d3f99,100:0b1020&height=120&section=footer" alt="" width="100%"/>

</div>
