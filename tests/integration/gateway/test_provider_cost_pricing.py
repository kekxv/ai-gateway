"""Actual HTTP and streaming settlements use the selected supplier's quote."""

from datetime import UTC, datetime
from decimal import Decimal
from hashlib import sha256
from uuid import uuid4

import httpx
import orjson
import pytest
from cryptography.fernet import Fernet
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from ai_gateway.audit.service import AuditService
from ai_gateway.billing.service import BillingService
from ai_gateway.core.config import Settings
from ai_gateway.core.enums import ApiKeyScope, LedgerKind, Protocol
from ai_gateway.core.security import encrypt_secret
from ai_gateway.db.models import (
    Account,
    ApiKey,
    LedgerEntry,
    Model,
    ModelRoute,
    Provider,
    ProviderModel,
    ProviderProtocol,
    RequestLog,
    User,
)
from ai_gateway.gateway.dependencies import get_gateway_service
from ai_gateway.gateway.openai import router as openai_router
from ai_gateway.gateway.service import GatewayService
from ai_gateway.routing.service import Router


class Clients:
    def __init__(self, client):
        self.client = client

    async def client_for(self, *_args, **_kwargs):
        return self.client


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("failover", [False, True])
async def test_selected_provider_quote_reaches_ledger_and_audit(
    test_engine: AsyncEngine, stream, failover
):
    suffix = uuid4().hex
    raw_key = f"sk-gw-cost-{suffix}"
    settings = Settings(
        environment="test",
        jwt_secret="provider-cost-tests-secret-at-least-32-bytes",
        encryption_key=Fernet.generate_key().decode(),
    )
    sessions = async_sessionmaker(test_engine, expire_on_commit=False)
    async with sessions() as session:
        user = User(
            email=f"cost-{suffix}@example.com",
            password_hash="unused",
            account=Account(balance=Decimal("10")),
        )
        user.api_keys.append(
            ApiKey(
                name="cost",
                key_prefix=raw_key[:12],
                key_hash=sha256(raw_key.encode()).digest(),
                scope=ApiKeyScope.ALL,
            )
        )
        public = Model(
            canonical_name=f"cost-{suffix}",
            display_name="Cost",
            input_price_per_million=Decimal("10"),
            output_price_per_million=Decimal("20"),
            price_multiplier=Decimal("3"),
        )
        provider = Provider(
            name=f"cost-{suffix}",
            credential_encrypted=encrypt_secret('{"api_key":"upstream"}', settings=settings),
            cost_multiplier=Decimal("0.5"),
            public_multiplier=Decimal("2"),
        )
        provider.protocols.append(
            ProviderProtocol(protocol=Protocol.OPENAI, base_url="https://cost.example/v1")
        )
        native = ProviderModel(
            provider=provider,
            upstream_name="native",
            input_price_per_million=Decimal("2"),
            output_price_per_million=Decimal("4"),
            short_context_max_tokens=5,
            long_context_input_price_per_million=Decimal("6"),
            long_context_output_price_per_million=Decimal("8"),
            pricing_multiplier=Decimal("1.5"),
            peak_start_hour=9,
            peak_end_hour=18,
            pricing_timezone="UTC",
            long_context_peak_input_price_per_million=Decimal("60"),
            long_context_peak_output_price_per_million=Decimal("80"),
        )
        route = ModelRoute(
            model=public,
            provider=provider,
            provider_model=native,
            upstream_model="native",
            weight=100,
        )
        session.add_all([user, route])
        first_provider_id = None
        if failover:
            failing_provider = Provider(
                name=f"failing-{suffix}",
                credential_encrypted=provider.credential_encrypted,
                cost_multiplier=Decimal("9"),
            )
            failing_provider.protocols.append(
                ProviderProtocol(protocol=Protocol.OPENAI, base_url="https://fail.example/v1")
            )
            failing_native = ProviderModel(
                provider=failing_provider,
                upstream_name="wrong-quote",
                input_price_per_million=Decimal("99"),
                output_price_per_million=Decimal("99"),
            )
            session.add(
                ModelRoute(
                    model=public,
                    provider=failing_provider,
                    provider_model=failing_native,
                    upstream_model="wrong-quote",
                    weight=100,
                )
            )
            await session.flush()
            first_provider_id = failing_provider.id
        await session.commit()
        account_id = user.account.id
        user_id = user.id
        model_name = public.canonical_name

    upstream_hosts = []

    async def upstream(request):
        upstream_hosts.append(request.url.host)
        if request.url.host == "fail.example":
            return httpx.Response(503, json={"error": {"message": "unavailable"}})
        body = {
            "id": "completion-cost",
            "object": "chat.completion",
            "model": "native",
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": "ok"},
                    "finish_reason": "stop",
                }
            ],
            "usage": {"prompt_tokens": 10, "completion_tokens": 10},
        }
        if not stream:
            return httpx.Response(200, json=body)
        chunk = {
            "id": "completion-cost",
            "object": "chat.completion.chunk",
            "model": "native",
            "choices": [
                {"index": 0, "delta": {"role": "assistant", "content": "ok"}, "finish_reason": None}
            ],
        }
        finish = {
            "id": "completion-cost",
            "object": "chat.completion.chunk",
            "model": "native",
            "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
            "usage": body["usage"],
        }
        content = (
            b"data: "
            + orjson.dumps(chunk)
            + b"\n\ndata: "
            + orjson.dumps(finish)
            + b"\n\ndata: [DONE]\n\n"
        )
        return httpx.Response(200, content=content, headers={"content-type": "text/event-stream"})

    class FirstFailingRouter(Router):
        async def select_route(self, *args, **kwargs):
            kwargs["preferred_provider_id"] = first_provider_id
            return await super().select_route(*args, **kwargs)

    class FixedTimeBilling(BillingService):
        async def reserve_balance(self, **kwargs):
            return await super().reserve_balance(
                **kwargs, pricing_at=datetime(2026, 12, 13, 10, tzinfo=UTC)
            )

        async def update_reservation_recovery(self, **kwargs):
            recovery = kwargs["recovery"]
            if recovery.usage.input_tokens == recovery.usage.output_tokens == 10:
                assert recovery.cost_amount == Decimal("0.00105")
            return await super().update_reservation_recovery(**kwargs)

    async with httpx.AsyncClient(transport=httpx.MockTransport(upstream)) as upstream_client:
        async with sessions() as session:
            service = GatewayService(
                session=session,
                settings=settings,
                billing_service=FixedTimeBilling(sessions),
                router_factory=FirstFailingRouter,
                audit_service=AuditService(sessions),
                http_client_factory=Clients(upstream_client),
            )
            app = FastAPI()
            app.include_router(openai_router)
            app.dependency_overrides[get_gateway_service] = lambda: service
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                response = await client.post(
                    "/v1/chat/completions",
                    headers={"authorization": f"Bearer {raw_key}"},
                    json={
                        "model": model_name,
                        "messages": [{"role": "user", "content": "hello"}],
                        "max_tokens": 16,
                        "stream": stream,
                    },
                )
                assert response.status_code == 200, response.text
    async with sessions() as session:
        log = await session.scalar(select(RequestLog).where(RequestLog.user_id == user_id))
        assert log is not None
        assert log.cost == Decimal("0.00180000")
        assert log.cost_amount == Decimal("0.00105000")
        entry = await session.scalar(
            select(LedgerEntry).where(
                LedgerEntry.account_id == account_id, LedgerEntry.kind == LedgerKind.USAGE
            )
        )
        assert entry is not None
        assert Decimal(entry.metadata_json["cost_amount"]) == Decimal("0.00105000")

    assert upstream_hosts == (["fail.example", "cost.example"] if failover else ["cost.example"])
