# Mock service routing validation implementation plan

**Goal:** Verify console configuration against real HTTP traffic through the gateway to local mock upstreams.

**Architecture:** Run two loopback HTTP mock providers, the unmodified gateway and MySQL, and a real Chromium browser. Configure catalog records through the console; use upstream receipts, persisted configuration and gateway audit logs as independent evidence. A runner owns an ephemeral Docker database and all test processes.

**Scope:** OpenAI Chat Completions, public aliases, provider-model association, route weight persistence, session affinity, disabling routes, public pricing independence. Do not infer statistical weight distribution from a small random sample.

1. Add configurable mock upstreams with model discovery, strict upstream authentication/model validation, request receipts, and a standalone command.
2. Extend the browser journey to configure two providers, check values after reload, send requests, adjust routes through the page, and verify session affinity and switching with actual receipts and audit records. Revoke test credentials and disable created records on exit. Do not persist secrets in Playwright artifacts.
3. Add an isolated runner that creates a disposable Docker MySQL instance, generates temporary credentials, runs migrations/build/E2E, and cleans up owned processes and volumes on success or failure.
4. Run the mock service contract checks, full frontend test/type/lint/build checks, complete browser suite in a new database, and backend regression suite. Document commands and concrete results.

**Review focus:** A wrong public-to-upstream rewrite must fail strict mock model validation; wrong provider credentials must fail authentication; a route disabled in the console must stop receiving requests; an existing session must retain its provider after another route is enabled; internal points must never change public charges. The repeatable runner must never reuse a deployment database or leave test credentials active.

## Implementation and verification record

- Added `frontend/e2e/support/mock-upstream-service.ts`, an authenticated OpenAI-compatible service exposing `/v1/models`, `/v1/chat/completions` and `/__mock__/requests`. Invalid credentials return 401; an unrevised public model name returns 404.
- Added `frontend/e2e/provider-model-routing.spec.ts`: configures two providers through the UI, discovers both models, configures internal points, creates a public priced alias, configures weights 275/100, creates a scoped user API key, makes four real gateway requests with the same session ID, disables/re-enables a route through the UI, checks mock receipts and request-log route/affinity fields, and reloads the pages to check persisted prices and weights.
- Added `scripts/run_mock_routing_e2e.sh` and `docs/mock-upstream-testing.md` for a disposable MySQL/database/API process and a loopback-only service. The runner generates throwaway credentials, uses a temporary Python venv, checks the API port, and removes only its own container and temporary files on exit.
- Successful isolated runner output: mock contract `1/1`, complete Playwright suite `10/10`, migrations and production build passed. The new two-provider journey passed end to end and asserted the four affinity states and both upstream request receipts.
- Added final assertions for exact public charges (`0.00002800` across four responses) and disabling of created resources in `finally`. `npm run typecheck`, `npm run lint`, shell syntax, and `git diff --check` passed after these additions. A final rerun was attempted twice but automatic approval review timed out before Docker access, so these last extra assertions have not been exercised in a fresh runner invocation.

Follow-up verification supersedes the earlier temporary approval limitation: the complete isolated
runner subsequently passed with exact-charge and cleanup assertions enabled, followed by all
OpenAI/Claude protocol coverage. Final counts: backend 1459, mock contracts 5, frontend units 387,
Playwright 11. See `2026-12-11-openai-claude-mock-coverage.md` for independent review fixes and the
Claude response compatibility regression caught by the full protocol matrix.
