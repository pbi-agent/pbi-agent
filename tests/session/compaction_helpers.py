from __future__ import annotations

from pbi_agent.config import DEFAULT_MODEL
from pbi_agent.models.messages import CompletedResponse, TokenUsage, UserTurnInput

from .helpers import _ChatProviderStub


class _CompactProviderStub(_ChatProviderStub):
    def __init__(self) -> None:
        super().__init__()
        self.restored_messages = []
        self.restored_message_batches = []

    def restore_messages(self, messages) -> None:
        self.restored_messages = list(messages)
        self.restored_message_batches.append(list(messages))


class _CompactionSummaryProviderStub(_ChatProviderStub):
    def request_turn(
        self,
        *,
        user_message: str | None = None,
        user_input: UserTurnInput | None = None,
        tool_result_items: list[dict[str, object]] | None = None,
        instructions: str | None = None,
        session_id: str | None = None,
        display,
        session_usage: TokenUsage,
        turn_usage: TokenUsage,
        tracer=None,
    ) -> CompletedResponse:
        if user_input is not None and user_message is None:
            user_message = user_input.text
        self.request_messages.append(user_message)
        self.request_instructions.append(instructions)
        del display, tool_result_items, session_id
        response = CompletedResponse(
            response_id="resp_compact",
            text="Goal: continue implementing context compaction.",
            usage=TokenUsage(
                input_tokens=11,
                output_tokens=5,
                context_tokens=16,
                model=DEFAULT_MODEL,
            ),
        )
        session_usage.add(response.usage)
        turn_usage.add(response.usage)
        if tracer is not None:
            tracer.log_model_call(
                provider="openai",
                model=DEFAULT_MODEL,
                url="https://example.test/compact",
                request_config={"provider": "openai"},
                request_payload={"input": user_message},
                response_payload={"output": response.text},
                duration_ms=1,
                prompt_tokens=response.usage.input_tokens,
                completion_tokens=response.usage.output_tokens,
                total_tokens=response.usage.total_tokens,
                status_code=200,
                success=True,
                metadata={"stub": "compaction"},
            )
        return response
