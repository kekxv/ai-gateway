# Mock upstream route verification

The E2E mock implements authenticated OpenAI and Claude upstreams with a deliberately strict
model list. It rejects the wrong provider credential with `401`, rejects a public alias that was
not rewritten with `404`, responds to chat completions with fixed usage, and records accepted
requests so tests can inspect their path, headers, model and body. The scope is every OpenAI and
Claude endpoint exposed by this gateway; it does not simulate unrelated provider product APIs.

| API | Mock behavior and real gateway coverage |
| --- | --- |
| OpenAI `GET /v1/models`, `GET /v1/models/{id}` | Catalog formats and public alias visibility; gateway serves the public catalog locally |
| `POST /v1/chat/completions` | Text, SSE, `tool_calls`, split JSON arguments, `tool` result follow-up |
| `POST /v1/responses` | Text, SSE events, `function_call`, argument deltas, `function_call_output` follow-up |
| `POST /v1/embeddings` | Deterministic 3-dimensional vectors for a string or list of strings |
| `POST /v1/completions` | Legacy text completion and SSE termination |
| `POST /v1/audio/speech` | Deterministic WAV fixture (test uses `response_format: wav`) |
| `POST /v1/audio/transcriptions`, `/v1/audio/translations` | Multipart upload, preserved file bytes and model rewrite, JSON transcript |
| `POST /v1/images/generations`, `/v1/images/edits`, `/v1/images/variations` | PNG base64 fixture; multipart edits/variations preserve file bytes |
| WebSocket `/v1/realtime` | Upstream `/realtime`; session update, function arguments, function output and second response |
| WebSocket `/v1/responses` | Upstream `/responses`; response events, function call and function output follow-up |
| Claude `POST /v1/messages`, `/anthropic/v1/messages` | Text, named SSE events, `tool_use`, `input_json_delta`, `tool_result` follow-up |
| Claude `POST /v1/messages/count_tokens`, `/anthropic/v1/messages/count_tokens` | Gateway-local estimate, checked without an upstream call; direct mock returns fixed estimate |
| Claude `GET /anthropic/v1/models`, `GET /anthropic/v1/models/{id}` | Claude catalog; legacy `/v1/models` list uses the `anthropic-version` header |

Tests also disable one provider protocol at a time to force OpenAI-to-Claude and Claude-to-OpenAI
conversion, checking tool names, IDs, schemas, tool result IDs/output and reconstruction of streamed JSON arguments.
The mock rejects invalid call references, missing upload files and incorrect authentication; all
four upload endpoints check filenames, MIME types and bytes. WebSocket tests reconstruct argument
deltas and complete a tool-result follow-up on the same socket.
These fixtures cover one deterministic function call at a time rather than executing actual tools
or generating real media.

For a manual local check, install frontend dependencies and start the service:

```bash
npm --prefix frontend ci
npm --prefix frontend run mock:upstream
```

It listens only on `127.0.0.1:19001`. Configure a local provider with base URL
`http://127.0.0.1:19001/v1`, provider API key `mock-upstream-secret`, and model
`mock-native-model`. Configure Claude with the same base URL and API key; Claude requests require
`x-api-key` and `anthropic-version: 2023-06-01`. For OpenAI WebSocket configuration use
`ws://127.0.0.1:19001/realtime` and `ws://127.0.0.1:19001/responses`.
`GET /__mock__/requests` returns the accepted HTTP request receipts. `MOCK_PORT`,
`MOCK_API_KEY`, `MOCK_MODEL`, and `MOCK_RESPONSE` can override the defaults.

To run the isolated end-to-end scenario:

```bash
bash scripts/run_mock_routing_e2e.sh
# Include the complete backend regression suite on its own empty gateway_test schema:
MOCK_E2E_BACKEND_TESTS=1 bash scripts/run_mock_routing_e2e.sh
```

The runner creates a disposable MySQL container with an ephemeral loopback port and random
credentials, migrates a separate browser-test schema, builds the console, starts the gateway, then
runs the mock contract and Playwright suite. Its trap stops the gateway, removes the container and
deletes the temporary Python environment/log directory. `MOCK_E2E_API_PORT` selects the local gateway port.
Install frontend dependencies and the Playwright Chromium runtime first (`npm --prefix frontend ci`
and `cd frontend && npx playwright install chromium`); Docker, uv, Node.js 22.18+ or 24, openssl, rg
and curl must be available.

The browser flow configures two providers through the UI, discovers upstream models, assigns
internal points, creates a public model/alias, and sets routes with weights 275 and 100. It sends
four real requests through `/v1/chat/completions`: the first binds a session to provider A, adding
provider B leaves that session on A, disabling A moves the session to B, and re-enabling A retains
the updated affinity on B. It verifies upstream receipts and persisted request logs, then reloads
the console pages to confirm the internal points and route weights survived navigation.

Latest full verification: 5 mock contracts, 1459 backend tests, 387 frontend unit tests and 11
Playwright tests passed. The protocol matrix exposed and fixed a Claude response conversion issue:
single text responses now use the required content block array.
