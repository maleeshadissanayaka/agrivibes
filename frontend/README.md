# AgriVibe frontend

The frontend is a Gradio server that talks to AgriVibe Backend only over HTTP. It never imports Backend code and holds no OpenAI, Pinecone, Copernicus or Langfuse credentials.

```text
browser -> Gradio :7860 -> FastAPI Backend :8000
```

Gradio makes Backend calls from server-side Python rather than directly from the browser.

## Compatible backend mode

The current Backend requires `user_id` on `POST /chat` and does not implement conversation list/open/delete routes. Run the UI with `AGRIVIBE_BACKEND_MODE=lesson2`; this hides unsupported conversation controls while retaining chat, evidence display, Case 5 status handling, thread continuity and New Chat.

Use `fullstack` only with a future Backend that implements those routes. It is not the selected assessment configuration.

## Session identity

`session.py` uses UUID4 to generate an opaque farmer ID when each Gradio browser session loads. `gr.State` keeps it stable across clarification turns and New Chat. New Chat clears the active thread but preserves the farmer ID, allowing saved-field reuse. Independent sessions receive different identities.

The ID contains no phone, NIC, IP address or other personal data. It is a client-supplied continuity identifier, not authentication. Backend thread ownership checks reduce accidental cross-session reuse but do not establish a security identity boundary.

## Setup and run

```bash
uv sync
```

Relevant variables:

| Variable | Default | Purpose |
|---|---|---|
| `AGRIVIBE_API` | `http://127.0.0.1:8000` | Backend URL |
| `AGRIVIBE_BACKEND_MODE` | `fullstack` locally | Set `lesson2` for the current Backend |
| `AGRIVIBE_TIMEOUT` | `180` | Maximum seconds for a chat turn |
| `FARMER_NAME` | `Nimal Perera` | Non-personal display label |
| `GRADIO_SERVER_NAME` | `127.0.0.1` | Set to `0.0.0.0` in a container |

PowerShell development startup:

```powershell
$env:AGRIVIBE_BACKEND_MODE = "lesson2"
$env:AGRIVIBE_API = "http://127.0.0.1:8000"
uv run python app.py
```

Open <http://127.0.0.1:7860>. Use `uv run gradio app.py` only for development auto-reload; the Docker image uses `python app.py` without reload.

## User experience

- Questions appear immediately with a pending indicator while Backend works.
- `needs_clarification` and `answered` responses render through the normal assistant-message path.
- The active thread ID is retained across clarification turns.
- New Chat clears the thread and visible turns but preserves session farmer identity.
- Evidence thoughts show tool trajectory, specialist findings, no-data status and cited passages.
- Backend citations become numbered links matching displayed sources.
- Backend errors become farmer-readable messages without crashing the page.
- Feedback is sent to `/feedback` when a turn has a trace ID.
- HTML from agents/documents is sanitized by `gr.Chatbot`.

## Code layout

```text
frontend/
├── app.py                  page layout, Gradio state and event wiring
├── session.py              per-browser UUID farmer identity
├── settings.py             environment configuration and suggestions
├── api/
│   ├── client.py           Backend HTTP client and compatibility behavior
│   └── models.py           response contracts used by the UI
├── handlers/
│   ├── chat.py             ask, answer, feedback and sanitized turn logging
│   └── conversations.py    open/new/delete behavior and lesson2 compatibility
├── contracts/              response-to-Markdown presentation
├── theme/                  theme, CSS and avatar
└── tests/                  deterministic client, handler, presenter and session tests
```

Imports flow `app -> handlers -> api/contracts`. Only `api/client.py` makes Backend HTTP calls.

## Verification

```bash
uv run pytest -q -p no:cacheprovider
uvx ruff check .
```

The repaired branch contains 50 passing frontend tests locally, including independent sessions, identity stability, New Chat behavior, clarification continuity and backward-compatible status parsing.

## Limitations

- Refreshing the page creates a new Gradio session identity.
- In `lesson2` mode, conversation list/open/delete controls are intentionally unavailable.
- Identity continuity is not authentication.
- Backend state is single-worker and in-process, so server restarts lose conversations and saved fields.
