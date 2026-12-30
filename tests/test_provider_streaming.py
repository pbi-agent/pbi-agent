from io import BytesIO

import pytest

from pbi_agent.providers.streaming import response_data


def _collect(events, on_text):
    collected = []
    for event in events:
        on_text(event["text"])
        collected.append(event)
    return {"events": collected}


def _read(response, on_text):
    body, events = response_data(response)
    return body if body is not None else _collect(events, on_text)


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

    result = _read(lines(), seen.append)
    assert result == {"events": [{"type": "text", "text": "Olá"}, {"text": "!"}]}
    assert seen == ["Olá", "!"]


def test_stream_json_fallback():
    assert _read(BytesIO(b'\n {\n "ok": true\n }'), pytest.fail) == {"ok": True}


@pytest.mark.parametrize("body", [b"", b'data: {"text":', b"data: \xc3"])
def test_truncated_response_is_retryable(body):
    with pytest.raises(ConnectionError):
        _read(BytesIO(body), pytest.fail)
