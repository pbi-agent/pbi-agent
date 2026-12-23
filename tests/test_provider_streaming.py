from io import BytesIO

import pytest

from pbi_agent.providers.streaming import read_response


def _collect(events, on_text):
    collected = []
    for event in events:
        on_text(event["text"])
        collected.append(event)
    return {"events": collected}


def test_stream_framing_and_incremental_delivery():
    seen = []

    def lines():
        yield b"\xef\xbb\xbf: heartbeat\r\n"
        yield b"event: text\r\n"
        yield b'data: {"text":\r\n'
        yield 'data: "Olá"}\r\n'.encode()
        yield b"\r\n"
        assert seen == ["Olá"]
        yield b'data:{"text":"!"}\n'
        yield b"\n"
        yield b"data: [DONE]\n"
        yield b"\n"
        pytest.fail("read beyond DONE")

    result = read_response(lines(), _collect, seen.append)
    assert result == {"events": [{"type": "text", "text": "Olá"}, {"text": "!"}]}
    assert seen == ["Olá", "!"]


def test_stream_json_fallback():
    assert read_response(BytesIO(b'\n {\n "ok": true\n }'), _collect, pytest.fail) == {
        "ok": True
    }


@pytest.mark.parametrize("body", [b"", b'data: {"text":', b"data: \xc3"])
def test_truncated_response_is_retryable(body):
    with pytest.raises(ConnectionError):
        read_response(BytesIO(body), _collect, pytest.fail)
