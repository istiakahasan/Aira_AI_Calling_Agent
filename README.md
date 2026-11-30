# Aira AI Calling Agent

An AI voice and chat assistant for **upay** (a Bangladeshi mobile financial service app). It places **outbound phone calls** over a SIP trunk and talks to the person in natural Bengali, English, Spanish or Portuguese. Its subject is the **MTB Islamic DPS** savings scheme. The same "brain" also powers a text chat and a browser voice chat. An admin panel handles dialing, call history, summaries and usage and cost reports.

> Quick summary: **Asterisk** (the phone system) dials the customer → audio goes over **AudioSocket** to a Python **SIP bridge** → the bridge streams it to **Google Gemini Live** (speech-to-speech) → the reply goes back to the phone. After the call, a cheap text model summarizes it and saves the outcome, to-dos and cost.

---

## Table of contents

1. [What it does](#1-what-it-does)
2. [Technology stack](#2-technology-stack)
3. [Architecture](#3-architecture)
4. [How an outbound phone call works](#4-how-an-outbound-phone-call-works)
5. [How the text chat works (LangGraph)](#5-how-the-text-chat-works-langgraph)
6. [Knowledge base and RAG](#6-knowledge-base-and-rag)
7. [Project structure](#7-project-structure)
8. [Database](#8-database)
9. [HTTP API reference](#9-http-api-reference)
10. [Admin panel and public chat page](#10-admin-panel-and-public-chat-page)
11. [Configuration (.env)](#11-configuration-env)
12. [Installation and running](#12-installation-and-running)
13. [Cost control design](#13-cost-control-design)
14. [Security](#14-security)
15. [Scripts and tests](#15-scripts-and-tests)
16. [Troubleshooting](#16-troubleshooting)
17. [Related documents](#17-related-documents)

---

## 1. What it does

| Feature | Description |
|---|---|
| **Outbound AI calls** | Dials a Bangladeshi mobile number through a SIP trunk. The AI introduces itself, asks permission, pitches the MTB Islamic DPS and answers questions. |
| **Live speech-to-speech** | Uses Gemini Live, so there is no separate speech-to-text or text-to-speech step and the AI replies with low latency. |
| **Two-phase call (cost saver)** | A pre-recorded greeting plays first. The paid Gemini Live session opens only when the person actually speaks. |
| **Post-call analysis** | After each call a text model writes a summary, the outcome (`interested`, `not_interested`, `call_later` …), customer-service to-dos and the questions the AI could not answer. |
| **Bulk dialer** | The admin pastes up to 50 numbers. They are queued and dialed as lines become free. |
| **Text chat and web voice chat** | A LangGraph agent with tools: knowledge search, lead capture, email verification, human escalation. |
| **RAG knowledge base** | Hybrid search (BM25 plus vector) over uploaded documents with ChromaDB. |
| **Usage and billing** | Every model call is logged with tokens and USD cost. There are admin dashboards plus a key-protected API (`/api/ops`) for a central super-admin site. |
| **Multi-language** | Bengali (default), English, Spanish and Portuguese, chosen per call or from an admin setting. |

---

## 2. Technology stack

### Backend
| Area | Technology |
|---|---|
| Language | **Python 3.11** |
| Web framework | **FastAPI** + **Uvicorn** (REST and WebSocket) |
| Agent orchestration | **LangGraph** and **LangChain** (`langchain-core`, `langchain-community`, `langchain-text-splitters`) |
| LLM (text) | **Google Gemini** through `langchain-google-genai` (default `gemini-3.1-flash-lite`) |
| LLM (voice) | **Gemini Live API** (`BidiGenerateContent` WebSocket, default `gemini-3.1-flash-live-preview`) |
| Embeddings | `models/gemini-embedding-001` (Gemini Embeddings API) |
| Vector store | **ChromaDB** (`langchain-chroma`), persisted on disk |
| Keyword search | **BM25** (`rank_bm25`), combined with vector results (hybrid search) |
| Database | **MySQL 8.0** through **PyMySQL** |
| Validation | **Pydantic** |
| Email | **Resend** API (SMTP settings also supported) |
| Audio | Python `audioop`, custom resampler (`sipbridge/resample.py`) |
| Other libraries | `websockets`, `httpx`, `pypdf`, `python-multipart`, `python-dotenv`, `cryptography` |

### Telephony
| Area | Technology |
|---|---|
| PBX | **Asterisk** (container built from `sip/Dockerfile`) |
| SIP stack | **PJSIP**, trunk `adn` (ADN Telecom softswitch), codecs alaw/ulaw |
| Audio transport | Asterisk **AudioSocket** (TCP, 8 kHz 16-bit mono PCM) |
| Call initiation | Asterisk **call files** dropped in a shared spool volume |
| Call records | Asterisk CDR CSV, synced into MySQL |

### Frontend
| Area | Technology |
|---|---|
| Framework | **React 18** + **Vite 4** |
| UI libraries | `framer-motion`, `lucide-react`, `react-markdown`, `react-router-dom` (public chat) |
| Serving | **nginx** in each container, proxying `/api/` to the backend |

### Infrastructure
**Docker** and **Docker Compose** run everything. **Certbot** is included for TLS certificates.

---

## 3. Architecture

```mermaid
flowchart LR
    subgraph Phone["Phone network"]
        P[Customer phone]
        T[ADN SIP trunk]
    end

    subgraph Host["Docker host"]
        AST[Asterisk<br/>PJSIP + AudioSocket]
        BR["sip-bridge<br/>FastAPI :8093<br/>AudioSocket :8092"]
        API["api<br/>FastAPI :8002"]
        DB[(MySQL)]
        CH[(ChromaDB)]
        ADM["admin-frontend<br/>React :3006"]
        PUB["frontend (optional)<br/>React :3004"]
    end

    G["Google Gemini<br/>Live + Text + Embeddings"]

    P <--> T <--> AST
    AST <-->|"8 kHz PCM"| BR
    BR <-->|"WebSocket 16k in / 24k out"| G
    BR --> DB
    ADM -->|/api| API
    PUB -->|/api| API
    API --> DB
    API --> CH
    API <--> G
    API -->|"POST /call"| BR
    BR -->|"call file"| AST
```

### Docker services (`docker-compose.yml`)

| Service | Port | Purpose |
|---|---|---|
| `db` | none (private network) | MySQL 8.0, data in the `mysql_data` volume |
| `api` | 8002 | Main REST and WebSocket API (chat, admin, ops, dialer, documents) |
| `admin-frontend` | 3006 | Admin panel (nginx serving the React build) |
| `frontend` | 3004 | Public web chat page. **Off by default**; enable with `--profile public-chat` |
| `asterisk` | host network, SIP UDP 5062, RTP 10000–10400 | PBX that talks to the SIP trunk |
| `sip-bridge` | 8092 (localhost only, AudioSocket) and 8093 (call-control API) | Bridge between Asterisk audio and Gemini Live |

---

## 4. How an outbound phone call works

```
your system / admin panel ──POST /call──▶ sip-bridge (:8093)
                                             │ 1. validate token + number, write <call_id>.call
                                             ▼
                                         Asterisk ──PJSIP "adn"──▶ SIP trunk ──▶ customer's phone
                                             │ 2. customer answers
                                             ▼
                              AudioSocket TCP :8092 (8 kHz PCM, 20 ms frames)
                                             ▼
                              sip-bridge CallSession ⇄ Gemini Live (16 kHz in / 24 kHz out)
```

**Step by step**

1. **Request.** `POST /call` (header `X-API-Key`) with `number`, and optionally `name`, `purpose`, `language`. The number is normalised (`01XXXXXXXXX`, `8801…`, `+8801…`). The bridge enforces `SIP_MAX_CONCURRENT` (default 2) and answers `429` when full.
2. **Dial.** The bridge writes a call file into Asterisk's spool. Asterisk dials `PJSIP/<number>@adn` with caller ID "upay". The `ai-bridge` dialplan context sets a hard time limit (`SIP_MAX_CALL_SECONDS`, default 300 s) and starts `AudioSocket(...)`.
3. **Pickup, phase 1 (free).** The bridge plays a **pre-recorded greeting** (`data/prompts/*.pcm`). No Gemini session is open yet.
4. **First reply.** The bridge listens with a simple voice-activity detector. The first reply is classified by one cheap text-model call (`sipbridge/intent.py`) as `yes`, `no`, `later` or `unclear`. A clear yes plays the **recorded pitch**, and a clear no plays a **recorded apology**. Anything unclear falls back to the live agent, so a wrong guess is never worse than the normal path.
5. **Phase 2 (paid).** Only when the person really talks does the bridge open the **Gemini Live** WebSocket. The system prompt holds the call script and the knowledge file (inlined, so there is no search delay). The bridge keeps about 0.5 s of audio from before the speech started, so no first words are lost.
6. **Conversation.** Audio is resampled between 8 kHz (phone) and 16 kHz / 24 kHz (Gemini). The AI follows a fixed script: greet → ask permission → short pitch → answer from the facts → farewell. The bridge handles barge-in (the person interrupts), silence nudges ("are you there?", at most 2), a wrap-up warning about 45 s before the time limit, and hang-up about 3 s after the AI's farewell.
7. **Planned session restart.** Long calls rotate the Gemini session with a short recap so the context cost stays small.
8. **After the call.** `agent/post_call.py` sends the transcript to a cheap text model. It returns a summary, an **outcome** (`interested`, `not_interested`, `call_later`, `do_not_call`, `wrong_number`, `answered_questions`, `no_response`), to-dos and unanswered questions. These are saved in the `calls` table and the lead data. Asterisk's CDR is synced in for billing seconds.

The AI's rules (see `PHONE_PROMPT` in `sipbridge/session.py`): it says it is a virtual assistant, answers in one short sentence, never invents a profit rate, never asks for a PIN/OTP/password, and routes anything it cannot answer to customer service with a noted follow-up.

See [`SIP_CALL_API.md`](pabx-agent/SIP_CALL_API.md) for the full call-API contract.

---

## 5. How the text chat works (LangGraph)

`POST /api/chat/{conversation_id}/message` runs a LangGraph state machine (`agent/graph.py`, `agent/nodes.py`).

```mermaid
flowchart TD
    S((Start)) --> A[agent / call_model_node]
    A -->|tool call| T[execute_tool_node]
    A -->|escalate flag| E[escalate_to_human_node]
    A -->|plain answer| SUM[summarize_conversation_node]
    T --> F[format_response_node]
    F --> SUM
    E --> SUM
    SUM --> X((END))
```

| Node | Job |
|---|---|
| `call_model_node` | Tool-bound Gemini decides what to do: answer, search, save data or escalate. |
| `execute_tool_node` | Runs the chosen tool (see below). |
| `format_response_node` | A plain LLM turns raw tool output into a friendly reply. |
| `escalate_to_human_node` | Hands the conversation to a human. |
| `summarize_conversation_node` | Compresses older messages into a rolling `session_summary` to save tokens. |

**Tools** (`agent/tools.py`): `search_knowledge_base`, `save_collected_information` (lead data), `note_customer_query` (unanswered question or complaint), `send_verification_email`, `escalate`, `write_to_chat`, `end_call`.

**State** (`agent/state.py`): `conversation_id`, `messages`, `intent`, `extracted_params`, `missing_fields`, `tool_result`, `final_response`, `escalate`, `session_summary`.

The **browser voice chat** (`/api/voice/ws/{conversation_id}`) proxies microphone audio from the web page straight to Gemini Live, with the same tools declared in `agent/live_tools.py`.

---

## 6. Knowledge base and RAG

- **Phone agent:** the small file `knowledge/upay_dps_phone.md` is **inlined in the prompt**, so answers need no lookup.
- **Chat agent:** `knowledge/upay_dps.md` and uploaded documents go into **ChromaDB**. Search is **hybrid**: vector similarity (Gemini embeddings) plus **BM25** keyword matching (`agent/rag.py`).
- `fetch_upay_kb.py` rebuilds the knowledge file from the public upay page. `reingest_kb.py` re-embeds it. `list_docs.py` lists the stored documents.
- Documents can be added, listed and deleted through `/api/ops/documents`.

---

## 7. Project structure

```
pabx-agent/
├── agent/                 # AI brain
│   ├── graph.py           #   LangGraph workflow
│   ├── nodes.py           #   graph nodes + system prompt
│   ├── state.py           #   AgentState
│   ├── tools.py           #   chat tools
│   ├── live_tools.py      #   tools for Gemini Live (web voice)
│   ├── rag.py             #   ChromaDB + BM25 hybrid search
│   ├── post_call.py       #   post-call summary/outcome/to-dos
│   ├── usage.py           #   token + cost accounting
│   ├── upay.py            #   loads knowledge facts
│   ├── db.py, config.py   #   MySQL connection, env config
├── api/                   # FastAPI backend (port 8002)
│   ├── main.py            #   app, CORS, router wiring
│   ├── auth.py            #   admin login (signed expiring token)
│   ├── ops_auth.py        #   X-Ops-Key check for /api/ops
│   ├── service.py, store.py, admin_store.py, call_store.py, schemas.py
│   └── routers/           #   chat, voice, voice_stream, admin, dialer,
│                          #   usage, billing (ops), documents, upload
├── sipbridge/             # Phone-call bridge (ports 8092/8093)
│   ├── app.py             #   POST /call, GET /call/{id}, AudioSocket server
│   ├── session.py         #   one call: audio <-> Gemini Live, VAD, prompts
│   ├── intent.py          #   classify first reply (yes/no/later)
│   └── resample.py        #   8k <-> 16k/24k resampling
├── sip/                   # Asterisk container
│   ├── Dockerfile, entrypoint.sh
│   └── conf/              #   pjsip.conf, extensions.conf, rtp.conf, ...
├── frontend/              # Public chat page (React + Vite)
├── admin-frontend/        # Admin panel (React + Vite)
├── knowledge/             # Source documents for the agent
├── sql/schema.sql         # MySQL schema (applied at API start)
├── data/                  # greetings.json, recorded prompts, settings
├── scripts/               # tests, audio generation, data tools
├── certbot/, certs/       # TLS helpers
├── docker-compose.yml, Dockerfile, requirements.txt, .env.example
└── *.md                   # api.md, SIP_CALL_API.md, architecture_api_costs.md
```

---

## 8. Database

MySQL 8 (utf8mb4). The schema in `sql/schema.sql` is applied automatically when the API starts.

| Table | Purpose |
|---|---|
| `conversations` | Every chat or call message (role, content, intent, escalate flag) |
| `collected_data` | Lead data per session (key/value), including call outcome and follow-ups |
| `session_summaries` | Rolling summary per session |
| `user_auth_codes` | Email verification codes |
| `global_settings` | Admin settings (for example agent language) |
| `token_usage` | Early token log |
| `usage_events` | One row per model call or Live turn: tokens and a USD cost snapshot |
| `calls` | One row per phone call: number, status, timings, CDR, outcome, summary, to-dos, analysis JSON |
| `price_rates` | Effective-dated model prices (USD per 1M tokens) |

---

## 9. HTTP API reference

### Chat API (port 8002, prefix `/api`)
| Method | Path | Notes |
|---|---|---|
| POST | `/chat/{conversation_id}/message` | Send a message, get one assistant reply |
| GET | `/chat/{conversation_id}/history` | Conversation history |
| POST | `/voice/transcribe` | Speech to text for an audio file |
| WS | `/voice/ws/{conversation_id}` | Live browser voice chat |

Chat, voice and upload routes are mounted only if public chat or uploads are enabled (`ENABLE_PUBLIC_CHAT`, `ENABLE_UPLOADS`).

### Admin API (needs the admin bearer token)
| Method | Path | Notes |
|---|---|---|
| POST | `/admin/login` | Password to a signed 12-hour token |
| GET | `/admin/me`, `/admin/conversations/stats`, `/admin/collected_data`, `/admin/auth_codes` | Dashboard data |
| GET/POST | `/admin/settings` | Agent language and other settings |
| POST | `/admin/dial` | Start a batch of up to 50 numbers |
| GET | `/admin/dial/{batch_id}` | Batch progress |
| POST | `/admin/dial/{batch_id}/cancel` | Cancel a batch |
| GET | `/admin/usage/summary`, `/daily`, `/calls`, `/calls.csv`, `/calls/{id}` | Minutes and summaries, no money |

### Ops API (needs header `X-Ops-Key: <OPS_API_TOKEN>`)
For a central super-admin site. Disabled if `OPS_API_TOKEN` is empty. Caller numbers are masked unless `OPS_SHARE_DETAILS=1`.

`GET /api/ops/summary`, `/daily`, `/calls`, `/call_ids`, `/calls.csv`, `/calls/{id}`, `/prices`, `/health`, `/settings`, `/usage_daily`; `POST /api/ops/calls/{id}/analyze`, `/prices`, `/recompute`, `/settings`; documents under `/api/ops/documents`.

### Call API (sip-bridge, port 8093, header `X-API-Key: <SIP_API_TOKEN>`)
| Method | Path | Notes |
|---|---|---|
| POST | `/call` | Start a call, returns `202` and a `call_id` |
| GET | `/call/{call_id}` | Call status |
| GET | `/health` | Open health check |

Errors: `401` bad key, `422` bad number, `429` too many concurrent calls, `500` call file failed, `503` token not configured.

Interactive docs are served at `/docs` only when `API_DOCS=1` (development).

---

## 10. Admin panel and public chat page

**Admin panel** (`admin-frontend`, port 3006): login, dashboard (conversations, collected leads), **Dialer** (paste numbers, watch the queue, cancel), **Usage** (minutes, outcomes, call details and summaries, CSV export) and settings such as agent language.

**Public chat** (`frontend`, port 3004): optional web chat with voice. It has a CAPTCHA gate and an audio queue for smooth playback. Start it with:

```bash
docker compose --profile public-chat up -d frontend
```

---

## 11. Configuration (.env)

Copy `.env.example` to `.env` and fill in the values. **Never commit `.env`.**

| Variable | Meaning |
|---|---|
| `MYSQL_ROOT_PASSWORD`, `MYSQL_PASSWORD`, `DATABASE_URL` | MySQL credentials and connection string |
| `GEMINI_API_KEY` | Google Gemini API key (**required**) |
| `GEMINI_MODEL`, `GEMINI_LIVE_MODEL`, `POST_CALL_MODEL`, `SIP_INTENT_MODEL` | Model names for chat, live voice, post-call analysis and first-reply classification |
| `RESEND_API_KEY`, `RESEND_FROM_EMAIL`, `SMTP_*` | Email sending |
| `ADMIN_PASSWORD`, `ADMIN_TOKEN_SECRET` | Admin login and token signing |
| `OPS_API_TOKEN`, `OPS_SHARE_DETAILS` | Central ops API key and number masking |
| `SIP_USER`, `SIP_PASSWORD`, `SIP_HOST`, `SIP_PORT`, `SIP_LOCAL_PORT`, `SIP_RTP_START`, `SIP_RTP_END` | SIP trunk credentials and ports |
| `SIP_API_TOKEN` | Key for `POST /call` |
| `SIP_MAX_CALL_SECONDS` (300), `SIP_MAX_CONCURRENT` (2), `SIP_CALLER_ID`, `SIP_DIAL_FORMAT` (`local`/`intl`/`e164`), `SIP_ALLOW_INTERNATIONAL` | Call limits and dial format |
| `SIP_CANNED_AUDIO` | `1` (default) = recorded greeting and lazy Gemini session. `0` = the model speaks the greeting |
| `SIP_LAZY_*`, `SIP_NO_SPEECH_CAP_S`, `SIP_PREROLL_FRAMES`, `SIP_CATCHUP_SPEED` | Two-phase call tuning |
| `SIP_START_SENS`, `SIP_END_SENS`, `SIP_SILENCE_MS`, `SIP_SILENCE_NUDGE_S`, `SIP_MAX_NUDGES`, `SIP_WRAPUP_BEFORE_S`, `SIP_CLOSING_HANGUP_S`, `SIP_VOICE_RMS`, `SIP_BARGE_*` | Voice detection, silence and barge-in tuning |
| `DIAL_START_GAP_S`, `DIAL_SLOT_POLL_S`, `DIAL_QUEUE_TIMEOUT_S` | Bulk dialer pacing |
| `ENABLE_PUBLIC_CHAT`, `ENABLE_UPLOADS`, `MAX_UPLOAD_MB`, `UPLOAD_DIR`, `ALLOWED_ORIGINS` | Public chat, uploads, CORS |
| `API_DOCS` | `1` serves `/docs` (development only) |

Most `SIP_*` tuning values have working defaults. See the code and `SIP_CALL_API.md` for the full list.

---

## 12. Installation and running

### Requirements
Docker and Docker Compose, a Gemini API key, a SIP trunk account (for phone calls), and a server where UDP ports 5062 and 10000–10400 are reachable by the trunk.

### Run everything with Docker
```bash
git clone https://github.com/istiakahasan/Aira_AI_Calling_Agent.git
cd Aira_AI_Calling_Agent/pabx-agent
cp .env.example .env          # then edit it: DB passwords, GEMINI_API_KEY, ADMIN_PASSWORD, SIP_*, tokens
docker compose up -d --build
```

Then open:
- Admin panel: `http://<server>:3006`
- API: `http://<server>:8002`
- Call API: `http://<server>:8093`

Optional public chat: `docker compose --profile public-chat up -d frontend`

### Generate the recorded prompts (once)
The two-phase call needs the pre-recorded audio in `data/prompts/`:
```bash
python scripts/generate_canned_audio.py
python scripts/generate_greetings.py
```

### Local development (API only, no phone)
```bash
python -m venv .venv
.venv\Scripts\activate           # Windows (Linux/macOS: source .venv/bin/activate)
pip install -r requirements.txt
cp .env.example .env             # set DATABASE_URL, MYSQL_PASSWORD, GEMINI_API_KEY
uvicorn api.main:app --reload --port 8002
```
Frontends:
```bash
cd admin-frontend && npm install && npm run dev
```

### Make a test call
```bash
curl -X POST http://localhost:8093/call \
  -H "X-API-Key: $SIP_API_TOKEN" -H "Content-Type: application/json" \
  -d '{"number":"01711234567","name":"Rahim","language":"Bengali"}'
```

---

## 13. Cost control design

Voice AI is billed by audio and tokens, so the code is built to avoid waste:

- **Recorded greeting, pitch and apology** cost nothing. Gemini Live opens only when the person talks.
- **No tools inside the paid Live session.** Each tool call re-bills the whole context, so notes, outcomes and to-dos come from the cheap **post-call analysis** instead.
- **Knowledge inlined in the prompt** instead of a search step.
- **Short-answer prompt:** one sentence per reply, because speaking time costs money.
- **Session rotation** with a short recap keeps long calls from growing the context.
- **Hard limits:** per-call time cap, 60 s no-speech cap, silence hang-up, concurrency cap.
- **Cost tracking:** every model call is stored in `usage_events` with tokens and a cost snapshot, so you can see cost per call and per day. Prices are editable and effective-dated (`price_rates`).

---

## 14. Security

- **Admin:** one password gives a signed, expiring token (12 h), with failed-attempt throttling. The company admin can never open the ops API.
- **Ops API:** needs a separate secret key (`X-Ops-Key`). It is off when the key is empty. Phone numbers are masked by default.
- **Call API:** needs `X-API-Key`. Only Bangladeshi numbers are accepted unless `SIP_ALLOW_INTERNATIONAL=1`.
- **Network:** the MySQL container publishes no host port. The AudioSocket port is bound to localhost only. The inbound SIP context rejects all inbound calls (outbound-only).
- **AI safety rules:** the agent never accepts a PIN, OTP, password, card or full ID number, and never promises returns.
- **API docs hidden** unless `API_DOCS=1`.
- **Secrets:** keep `.env` out of git (already in `.gitignore`). The 8093 call API is plain HTTP and publicly reachable, so put HTTPS in front of it and keep `SIP_API_TOKEN` secret.
- **Data at rest:** MySQL data lives in the `mysql_data` Docker volume. Encrypt the host disk if you need encryption at rest.

---

## 15. Scripts and tests

| Script | Purpose |
|---|---|
| `scripts/generate_canned_audio.py`, `generate_greetings.py` | Create the recorded prompts |
| `scripts/test_scripted_call.py`, `test_live_handshake.py` | Simulated call and Gemini Live handshake checks |
| `scripts/test_db_connection.py`, `test_crud.py` | Database checks |
| `scripts/test_upay_prompt.py`, `test_company_split.py`, `test_usage_probe.py`, `test_duration_metrics.py` | Prompt, usage and metric checks |
| `scripts/compare_postcall_models.py` | Compare post-call analysis models |
| `scripts/transcribe_call_audio.py` | Transcribe recorded call audio |
| `scripts/import_legacy_usage.py`, `cleanup_chats.py` | Data maintenance |
| `test_llm.py`, `test_ws.py`, `test_mail.py`, `test_clean_response.py` | Quick manual checks in the project root |

---

## 16. Troubleshooting

| Symptom | Check |
|---|---|
| `POST /call` returns `503` | `SIP_API_TOKEN` is not set in `.env` |
| `429` on `/call` | `SIP_MAX_CONCURRENT` calls are already active |
| Call never rings | Asterisk logs (`docker compose logs asterisk`), trunk credentials, `SIP_DIAL_FORMAT`, and whether UDP 5062 and the RTP range are open |
| Call connects but no audio | RTP port range blocked, or a NAT problem. Asterisk uses `rtp_symmetric` and `force_rport` |
| AI is silent after pickup | Missing recorded prompts in `data/prompts/` (run the generate scripts), or an invalid `GEMINI_API_KEY` |
| Agent cuts itself off | Lower `SIP_PREROLL_FRAMES` (long pre-roll made Gemini cut its first answer) |
| API will not start | Check `DATABASE_URL` and that the `db` container is healthy |
| Costs show as empty | Add a row for the model in `price_rates` (Ops → prices) |

---

## 17. Related documents

- [`SIP_CALL_API.md`](pabx-agent/SIP_CALL_API.md): full outbound call API and tuning variables
- [`api.md`](pabx-agent/api.md): chat API contract
- [`architecture_api_costs.md`](pabx-agent/architecture_api_costs.md): where each external API is billed
