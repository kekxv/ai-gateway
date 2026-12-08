from hashlib import sha256

import pytest
from cryptography.fernet import Fernet

from ai_gateway.core.config import Settings
from ai_gateway.gateway.service import _session_affinity_status
from ai_gateway.routing.affinity import client_session_affinity_hash, session_affinity_hash


def test_default_route_affinity_covers_multi_hour_cli_sessions() -> None:
    settings = Settings(
        _env_file=None,
        environment="test",
        jwt_secret="affinity-test-secret",
        encryption_key=Fernet.generate_key().decode(),
    )

    assert settings.route_affinity_ttl_seconds == 3 * 60 * 60


@pytest.mark.parametrize(
    ("affinity_hash", "preferred", "selected", "failed", "expected"),
    [
        (None, None, 1, False, "no_affinity_key"),
        (b"hash", None, 1, False, "no_binding_or_expired"),
        (b"hash", 1, 1, False, "matched"),
        (b"hash", 1, 2, False, "bound_provider_unavailable"),
        (b"hash", None, 1, True, "lookup_failed"),
    ],
)
def test_session_affinity_status_is_safe_and_diagnostic(
    affinity_hash: bytes | None,
    preferred: int | None,
    selected: int,
    failed: bool,
    expected: str,
) -> None:
    assert (
        _session_affinity_status(
            affinity_hash=affinity_hash,
            preferred_provider_id=preferred,
            selected_provider_id=selected,
            lookup_failed=failed,
        )
        == expected
    )


@pytest.mark.parametrize(
    ("headers", "payload", "identifier"),
    [
        ({"x-claude-code-session-id": "claude-session"}, {}, "claude-session"),
        ({"session-id": "codex-session", "thread-id": "thread"}, {}, "codex-session"),
        ({"thread-id": "codex-thread"}, {}, "codex-thread"),
        ({"x-opencode-session": "opencode-session"}, {}, "opencode-session"),
        (
            {"x-deepseek-harness-session-id": "be408c87-4336-4700-8af9-2ef1983b9205"},
            {},
            "be408c87-4336-4700-8af9-2ef1983b9205",
        ),
        ({}, {"prompt_cache_key": "prompt-session"}, "prompt-session"),
        (
            {"x-codex-turn-metadata": '{"session_id":"metadata-session"}'},
            {},
            "metadata-session",
        ),
    ],
)
def test_native_client_session_identifiers_are_hashed(
    headers: dict[str, str],
    payload: dict[str, str],
    identifier: str,
) -> None:
    assert session_affinity_hash(headers, payload) == sha256(f"id:{identifier}".encode()).digest()


def test_explicit_header_wins_over_body_and_prompt_fingerprint() -> None:
    result = session_affinity_hash(
        {"x-claude-code-session-id": "header-session"},
        {
            "prompt_cache_key": "body-session",
            "messages": [{"role": "user", "content": "first prompt"}],
        },
    )

    assert result == sha256(b"id:header-session").digest()


def test_first_user_message_fingerprint_survives_later_turns() -> None:
    first = {
        "messages": [{"role": "user", "content": "fix the failing test"}],
    }
    later = {
        "messages": [
            {"role": "user", "content": "fix the failing test"},
            {"role": "assistant", "content": "I inspected it."},
            {"role": "user", "content": "continue"},
        ],
    }

    assert session_affinity_hash({}, first) == session_affinity_hash({}, later)


def test_request_without_session_or_user_message_has_no_affinity() -> None:
    assert session_affinity_hash({}, {"model": "gpt"}) is None
    assert session_affinity_hash({}, {"messages": []}) is None


def test_client_fingerprint_fallback_is_limited_to_supported_cli_clients() -> None:
    payload = {"messages": [{"role": "user", "content": "first prompt"}]}

    assert client_session_affinity_hash({"user-agent": "python-httpx/0.28"}, payload) is None
    assert client_session_affinity_hash(
        {"user-agent": "pi-coding-agent/0.82.1"}, payload
    ) == session_affinity_hash({}, payload)


def test_native_session_identifier_does_not_require_known_user_agent() -> None:
    assert (
        client_session_affinity_hash({"thread-id": "codex-thread", "user-agent": "unknown"}, {})
        == sha256(b"id:codex-thread").digest()
    )


def test_codex_turn_metadata_hashes_stable_session_not_per_turn_metadata() -> None:
    first = {"x-codex-turn-metadata": '{"session_id":"session-1","turn_id":"turn-1"}'}
    resumed = {"x-codex-turn-metadata": '{"session_id":"session-1","turn_id":"turn-9"}'}

    assert client_session_affinity_hash(first, {}) == client_session_affinity_hash(resumed, {})


@pytest.mark.parametrize(
    ("headers", "payload", "session_id"),
    [
        ({"x-codex-session-id": "codex-1"}, {}, "codex-1"),
        ({"x-session-id": "generic-1"}, {}, "generic-1"),
        ({}, {"session_id": "body-1"}, "body-1"),
        ({}, {"thread_id": "thread-2"}, "thread-2"),
        ({}, {"metadata": {"session_id": "metadata-3"}}, "metadata-3"),
    ],
)
def test_common_session_id_locations_are_used_for_client_affinity(
    headers: dict[str, str], payload: dict[str, object], session_id: str
) -> None:
    assert (
        client_session_affinity_hash(headers, payload)
        == sha256(f"id:{session_id}".encode()).digest()
    )
