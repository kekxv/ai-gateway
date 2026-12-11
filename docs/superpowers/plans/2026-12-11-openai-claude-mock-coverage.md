# OpenAI and Claude mock protocol coverage implementation plan

**Goal:** Extend the local mock to every OpenAI/Claude endpoint exposed by this gateway, including tool-call round trips and streaming, and verify actual routing.

**Scope:** OpenAI models list/detail, Chat Completions, Responses, Embeddings, Legacy Completions, audio speech/transcriptions/translations, image generations/edits/variations, Realtime and Responses WebSockets. Claude models list/detail, Messages and count_tokens, including `/anthropic` and legacy gateway paths. This is a deterministic mock of the gateway-supported API surface, not the complete upstream provider product APIs.

**Architecture:** Shared deterministic protocol fixtures, loopback HTTP/WebSocket mock servers with strict model/credential checks and request receipts, Node contract tests, and Playwright tests that configure providers then issue actual gateway requests. Keep test-only behavior outside production gateway code.

1. Write and run failing contract tests for new HTTP endpoints, streaming and function/tool calls.
2. Implement endpoint-specific JSON/binary/SSE fixtures, multipart parsing, tool result continuation, protocol-specific authentication and errors. Add WebSocket mocks for both OpenAI protocols.
3. Exercise all HTTP/WS endpoints through the real gateway configured from the console. Check model rewrite, credentials, file preservation, tool arguments/IDs/results, and stream termination. Retain existing routing/session and price-isolation tests.
4. Run contract, typecheck, lint, unit, build and isolated full E2E checks; fix demonstrated integration failures; document endpoint coverage, commands and limitations.

**Review focus:** Tool fragments must reconstruct valid JSON and preserve call IDs; tool result follow-up must produce final text rather than looping into another call; streaming usage/termination must be valid; multipart files must survive alias rewriting; WebSocket frame/query models must match the route and sockets must close on cleanup. Model listing is served from the gateway catalog and should not leak upstream model names.

## Verified result

- All listed gateway OpenAI/Claude endpoints now have deterministic mock responses. Added JSON/text/SSE/tool fixtures, multipart file receipts, native credential enforcement, OpenAI Realtime/Responses WebSocket mocks, and a real gateway protocol-matrix Playwright test.
- Independent review identified four test reliability gaps: permissive tool-result references/content, OpenAI operation paths accepting Claude auth, unverified WS argument deltas, and incomplete upload receipt checks. Reproduced the credential and call-ID defects with failing contract tests, then fixed all four and strengthened streamed text checks. Native and converted follow-ups now require valid call IDs and return actual supplied output.
- The stronger real-gateway test found an existing Claude response encoding bug: single text content was emitted as a string. Added a failing Python regression, fixed response-only encoding to use Claude content block arrays, and passed 245 protocol tests. Request compact text behavior is preserved.
- Final isolated runner (`MOCK_E2E_BACKEND_TESTS=1 bash scripts/run_mock_routing_e2e.sh`): mock contracts 5/5; backend 1459/1459; migrations and production build successful; Playwright 11/11. Frontend Vitest 387/387, typecheck and lint passed.
- Fixtures cover one deterministic function at a time, WAV speech and PNG image outputs. They do not execute tools or generate media. Gateway model listing and Claude count_tokens stay local and are tested for no upstream side effect.
