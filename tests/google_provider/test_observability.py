from __future__ import annotations

import urllib.request
from unittest.mock import Mock

from pbi_agent.config import (
    DEFAULT_GOOGLE_INTERACTIONS_URL,
    DEFAULT_GOOGLE_MODEL,
)
from pbi_agent.models.messages import (
    TokenUsage,
)
from pbi_agent.providers.google_provider import GoogleProvider

from .helpers import _DisplayStub, _FakeHTTPResponse, _make_settings


def test_google_request_turn_records_observability(monkeypatch) -> None:
    tracer = Mock()

    def fake_urlopen(
        request: urllib.request.Request,
        timeout: float,
    ) -> _FakeHTTPResponse:
        del request, timeout
        return _FakeHTTPResponse(
            {
                "id": "resp_trace",
                "model": DEFAULT_GOOGLE_MODEL,
                "usage": {
                    "total_input_tokens": 7,
                    "total_output_tokens": 3,
                    "total_tokens": 10,
                },
                "outputs": [{"type": "text", "text": "Traced."}],
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    provider = GoogleProvider(_make_settings())
    provider.request_turn(
        user_message="hello",
        display=_DisplayStub(),
        session_usage=TokenUsage(model=DEFAULT_GOOGLE_MODEL),
        turn_usage=TokenUsage(model=DEFAULT_GOOGLE_MODEL),
        tracer=tracer,
    )

    tracer.log_model_call.assert_called_once()
    assert (
        tracer.log_model_call.call_args.kwargs["url"] == DEFAULT_GOOGLE_INTERACTIONS_URL
    )
