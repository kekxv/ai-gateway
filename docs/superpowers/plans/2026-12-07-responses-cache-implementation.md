# Responses WebSocket and Cache Write Implementation Plan

**Goal:** Implement OpenAI Responses WebSocket transport and distinct 30-minute/12-hour cache-write parsing, prices, charges, logs, and statistics.

**Architecture:** Reuse the existing API-key WebSocket billing pipeline at `/v1/responses`, with a provider-specific Responses WebSocket URL. Extend canonical usage with lifetime-specific counters and carry configured prices through catalog selection, settlement recovery, request logs, and statistics.

**Tech Stack:** FastAPI/Starlette WebSockets, SQLAlchemy, Alembic, Pydantic, Vue, pytest, Vitest.

**Spec:** `docs/openai-websocket-cache-support.md`

## Global Constraints

- Responses WebSocket stays distinct from `/v1/realtime` and HTTP `POST /v1/responses`.
- Mixed cache write lifetimes are priced independently at configured per-million rates; defaults follow OpenAI's 1.25× and 2.5× input multipliers.
- Keep legacy aggregate cache-write pricing and historical log rows readable.
- Preserve provider/session affinity and deduplicate WebSocket usage by response ID.

## Review Focus

- Mixed/omitted/inconsistent upstream TTL counters.
- Unconfigured rates, tier/time-rule selection, and old persisted recovery metadata.
- WebSocket route coexistence with HTTP POST; model rewrite on initial and subsequent frames.
- Provider errors/close during completed and in-flight responses.
- Statistics filters and historical aggregate-only cache writes.

## Tasks

1. Extend usage, native OpenAI parsing, validation, and deterministic pricing; add failing unit tests first.
2. Add tier/model/time-rule prices, provider Responses URL, request-log counters, ledger recovery fields, migrations, admin schemas, management UI, public/admin/user statistics; verify each contract.
3. Add `/v1/responses` WebSocket handling with route selection, usage settlement, audit, and upstream URL; add protocol/contract integration tests.
4. Run focused plus full backend/frontend suites, linters, type checks, migration upgrade/downgrade, then reconcile changes into the current workspace.
