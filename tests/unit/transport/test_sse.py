from __future__ import annotations

import orjson
import pytest

from ai_gateway.core.enums import Protocol
from ai_gateway.protocols.types import CanonicalUsage
from ai_gateway.transport.sse import GatewayContext, IncompleteStreamError, SSEDecoder, SSEEvent


def test_unterminated_sse_frame_has_a_size_limit() -> None:
    decoder = SSEDecoder(max_frame_bytes=32)
    assert decoder.feed(b"data: " + b"x" * 26) == []
    with pytest.raises(IncompleteStreamError, match="frame.*limit"):
        decoder.feed(b"x")


def test_size_limit_applies_to_each_frame_not_the_whole_chunk() -> None:
    decoder = SSEDecoder(max_frame_bytes=16)
    assert len(decoder.feed(b"data: ok\n\n" * 10)) == 10
    with pytest.raises(IncompleteStreamError, match="frame.*limit"):
        decoder.feed(b"data: " + b"x" * 20 + b"\n\n")


def test_decodes_lf_and_crlf_frames_and_preserves_raw_bytes() -> None:
    decoder = SSEDecoder()

    events = decoder.feed(b"data: one\n\ndata: two\r\n\r\n")

    assert events == [
        SSEEvent(data=b"one", raw=b"data: one\n\n"),
        SSEEvent(data=b"two", raw=b"data: two\r\n\r\n"),
    ]


@pytest.mark.parametrize("split", range(1, len("data: café\n\n".encode())))
def test_event_and_utf8_codepoint_may_be_split_at_every_byte(split: int) -> None:
    wire = "data: café\n\n".encode()
    decoder = SSEDecoder()

    assert decoder.feed(wire[:split]) == []
    assert decoder.feed(wire[split:]) == [SSEEvent(data="café".encode(), raw=wire)]


def test_multiline_data_named_event_and_empty_data() -> None:
    decoder = SSEDecoder()

    events = decoder.feed(
        b"event: content_block_delta\ndata: first\ndata: second\n\nevent: empty\ndata\n\n"
    )

    assert events[0].event == "content_block_delta"
    assert events[0].data == b"first\nsecond"
    assert events[1].event == "empty"
    assert events[1].data == b""


def test_comment_only_frames_are_heartbeats() -> None:
    decoder = SSEDecoder()

    events = decoder.feed(b": keep-alive\n\n: ping\r\n\r\n")

    assert [event.is_heartbeat for event in events] == [True, True]
    assert [event.comment for event in events] == [b"keep-alive", b"ping"]


@pytest.mark.parametrize(
    ("wire", "event_name", "data"),
    [
        (b"data: [DONE]\n\n", None, b"[DONE]"),
        (
            b'event: message_start\ndata: {"type":"message_start"}\n\n',
            "message_start",
            b'{"type":"message_start"}',
        ),
        (
            b'data: {"candidates":[{"content":{"parts":[{"text":"hi"}]}}]}\n\n',
            None,
            b'{"candidates":[{"content":{"parts":[{"text":"hi"}]}}]}',
        ),
    ],
)
def test_protocol_native_frames_are_returned_without_interpretation(
    wire: bytes,
    event_name: str | None,
    data: bytes,
) -> None:
    assert SSEDecoder().feed(wire) == [SSEEvent(data=data, event=event_name, raw=wire)]


def test_ignores_unknown_fields_and_utf8_bom() -> None:
    wire = b"\xef\xbb\xbfignored: value\nid: 7\ndata: ok\n\n"

    assert SSEDecoder().feed(wire) == [SSEEvent(data=b"ok", event_id="7", raw=wire)]


def test_native_responses_terminal_event_supplies_usage_and_completion() -> None:
    context = GatewayContext(
        Protocol.OPENAI,
        Protocol.OPENAI,
        endpoint_path="/v1/responses",
        openai_operation="responses",
        native_openai_passthrough=True,
    )
    context.observe_passthrough(
        SSEEvent(
            data=orjson.dumps(
                {
                    "type": "response.output_text.delta",
                    "response_id": "resp_123",
                    "item_id": "msg_123",
                    "output_index": 0,
                    "content_index": 0,
                    "delta": "hello",
                    "sequence_number": 3,
                }
            ),
            raw=b"",
        )
    )
    context.observe_passthrough(
        SSEEvent(
            data=orjson.dumps(
                {
                    "type": "response.completed",
                    "response": {
                        "id": "resp_123",
                        "object": "response",
                        "status": "completed",
                        "usage": {
                            "input_tokens": 8,
                            "output_tokens": 3,
                            "total_tokens": 11,
                        },
                    },
                    "sequence_number": 4,
                }
            ),
            raw=b"",
        )
    )

    assert context.semantic_finish_observed is True
    assert context.terminal_done_observed is True
    assert context.provider_usage_complete is True
    assert context.observed_usage == CanonicalUsage(8, 3)
    assert context.estimated_output_tokens == 2


def test_native_responses_final_usage_keeps_lifetime_breakdown() -> None:
    context = GatewayContext(
        Protocol.OPENAI,
        Protocol.OPENAI,
        endpoint_path="/v1/responses",
        openai_operation="responses",
        native_openai_passthrough=True,
    )
    for event_type, details, output in (
        ("response.in_progress", {"cache_write_tokens": 10}, 0),
        (
            "response.completed",
            {"cache_write_tokens_details": {"ttl_30m_tokens": 3, "ttl_12h_tokens": 7}},
            15,
        ),
    ):
        context.observe_passthrough(
            SSEEvent(
                data=orjson.dumps(
                    {
                        "type": event_type,
                        "response": {
                            "id": "resp_123",
                            "usage": {
                                "input_tokens": 12,
                                "output_tokens": output,
                                "input_tokens_details": details,
                            },
                        },
                    }
                ),
                raw=b"",
            )
        )
        assert context.observed_usage is not None
        assert context.estimated_usage().cache_write_tokens == 10

    assert context.observed_usage == CanonicalUsage(2, 15, 0, 10, 3, 7)
