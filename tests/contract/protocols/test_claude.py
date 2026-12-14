from __future__ import annotations

import pytest

from ai_gateway.protocols.base import UnsupportedFeatureError
from ai_gateway.protocols.claude import ClaudeAdapter
from ai_gateway.protocols.openai import OpenAIAdapter
from ai_gateway.protocols.types import (
    CanonicalMessage,
    CanonicalRequest,
    CanonicalUsage,
    TextPart,
    ToolResultPart,
)


def test_claude_golden_request_round_trips(load_fixture) -> None:
    adapter = ClaudeAdapter()
    canonical = adapter.decode_request(load_fixture("claude", "request.json"))
    decoded_again = adapter.decode_request(adapter.encode_request(canonical))

    assert decoded_again == canonical
    assert canonical.max_output_tokens == 128
    assert canonical.metadata["vendor_extensions"]["claude"]["service_tier"] == "auto"


def test_cross_protocol_request_without_limit_uses_configured_claude_default() -> None:
    canonical = OpenAIAdapter().decode_request(
        {
            "model": "model",
            "messages": [{"role": "user", "content": "hello"}],
        }
    )

    encoded = ClaudeAdapter(default_max_output_tokens=3072).encode_request(canonical)

    assert encoded["max_tokens"] == 3072


def test_converted_plain_text_response_uses_claude_content_blocks() -> None:
    response = OpenAIAdapter().decode_response(
        {
            "id": "chatcmpl-tool-followup",
            "model": "upstream",
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": "The tool says rainy."},
                    "finish_reason": "stop",
                }
            ],
            "usage": {"prompt_tokens": 3, "completion_tokens": 2},
        }
    )

    assert ClaudeAdapter().encode_response(response)["content"] == [
        {"type": "text", "text": "The tool says rainy."}
    ]


@pytest.mark.parametrize(
    ("native", "canonical"),
    [
        ("end_turn", "stop"),
        ("max_tokens", "length"),
        ("tool_use", "tool_call"),
        ("refusal", "content_filter"),
    ],
)
def test_claude_finish_reasons(native: str, canonical: str, load_fixture) -> None:
    payload = load_fixture("claude", "response.json")
    payload["stop_reason"] = native
    assert ClaudeAdapter().decode_response(payload).finish_reason == canonical


def test_claude_golden_response_and_stream(load_fixture, load_bytes) -> None:
    adapter = ClaudeAdapter()
    response = adapter.decode_response(load_fixture("claude", "response.json"))
    events = adapter.decode_stream_event(load_bytes("claude", "stream.sse"))

    assert response.finish_reason == "tool_call"
    assert response.usage is not None
    assert response.usage.input_tokens == 42
    content = next(event for event in events if event.type == "content_delta")
    assert content.text == "Hello"
    encoded = adapter.create_stream_encoder().encode(content)
    decoder = adapter.create_stream_decoder()
    decoded = tuple(item for frame in encoded for item in decoder.decode(frame))
    assert next(event for event in decoded if event.type == "content_delta").text == "Hello"


def test_claude_response_preserves_mutually_exclusive_cache_usage(load_fixture) -> None:
    payload = load_fixture("claude", "response.json")
    payload["usage"] = {
        "input_tokens": 6,
        "output_tokens": 7,
        "cache_read_input_tokens": 10,
        "cache_creation_input_tokens": 4,
    }

    response = ClaudeAdapter().decode_response(payload)

    assert response.usage == CanonicalUsage(6, 7, 10, 4)
    assert ClaudeAdapter().encode_response(response)["usage"] == payload["usage"]


def test_claude_cache_creation_usage_keeps_five_minute_and_one_hour_lifetimes(load_fixture) -> None:
    payload = load_fixture("claude", "response.json")
    payload["usage"] = {
        "input_tokens": 6,
        "output_tokens": 7,
        "cache_read_input_tokens": 10,
        "cache_creation_input_tokens": 9,
        "cache_creation": {
            "ephemeral_5m_input_tokens": 4,
            "ephemeral_1h_input_tokens": 5,
        },
    }

    response = ClaudeAdapter().decode_response(payload)

    assert response.usage == CanonicalUsage(
        6, 7, 10, 9, cache_write_tokens_30m=4, cache_write_tokens_12h=5
    )


def test_impossible_tool_result_conversion_is_422_and_names_field() -> None:
    request = CanonicalRequest(
        model="model",
        messages=(
            CanonicalMessage(
                role="user",
                content=(ToolResultPart(tool_call_id=None, name=None, content=(TextPart("x"),)),),
            ),
        ),
        system=(),
        tools=(),
        tool_choice=None,
        temperature=None,
        top_p=None,
        max_output_tokens=1,
        stop_sequences=(),
        stream=False,
        metadata={},
    )

    with pytest.raises(UnsupportedFeatureError) as exc_info:
        ClaudeAdapter().encode_request(request)

    assert exc_info.value.status_code == 422
    assert exc_info.value.code == "unsupported_feature"
    assert "tool_call_id" in exc_info.value.message
