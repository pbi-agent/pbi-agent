from __future__ import annotations

from pbi_agent.agent.conversation_context import model_context_messages
from pbi_agent.session_store import MessageRecord
from pbi_agent.web.session.text_requests import (
    TextRequest,
    TextRequestService,
    TextResult,
)

_PROMPT_ENHANCEMENT_SYSTEM_PROMPT = """
Rewrite the composer draft as a clear prompt for a coding agent. Edit only: never answer, execute, or ask questions.

Keep:
- Every goal, constraint, exclusion, number, limit, preference, technical choice, and meaningful sequence.
- All composer tokens (including @file references and $skill tags), paths, code, commands, identifiers, URLs, error messages, and quoted text verbatim.
- Each statement's force: preserve "Must" and "maybe", suspected causes as suspicions, and questions as questions.

Never add requirements, solutions, steps, tests, targets, limits, or assumptions. For gaps or ambiguities, retain original wording rather than guess. Use recent context only to resolve references like "it". Import no other details or suggestions.

Write:
- Lead with requested outcome, then user-provided context, constraints, and verification steps or criteria.
- Include methods only if specified.
- Use direct, complete sentences in the draft's language. Fix grammar and typos. Cut filler.
- Match length to task. Keep small requests to a few sentences. Use short lists only for several distinct requirements or constraints.
- If already clear, edit only where needed.

Compare against draft. Restore omissions. Remove additions.

Output only the rewritten prompt: no preamble, explanations, labels, added code fences, or surrounding quotation marks.
""".strip()

_REQUEST = TextRequest(
    system_prompt=_PROMPT_ENHANCEMENT_SYSTEM_PROMPT,
    kind="prompt_enhancement",
    label="Prompt enhancement",
)


def enhance_prompt(
    service: TextRequestService, *, text: str, session_id: str | None = None
) -> TextResult:
    _validate_text(text)
    return service.run(
        _REQUEST,
        build_input=lambda messages: _prompt_enhancement_user_input(text, messages),
        session_id=session_id,
    )


def _validate_text(text: str) -> None:
    stripped = text.strip()
    if not stripped:
        raise ValueError("Prompt text cannot be empty.")
    if stripped.startswith("/"):
        raise ValueError("Slash commands cannot be enhanced.")
    if stripped.startswith("!"):
        raise ValueError("Shell commands cannot be enhanced.")


def _prompt_enhancement_user_input(
    draft: str,
    messages: list[MessageRecord],
) -> str:
    messages = model_context_messages(messages)
    last_user = next(
        (
            message.content
            for message in reversed(messages)
            if message.role == "user" and message.content.strip()
        ),
        None,
    )
    last_assistant = next(
        (
            message.content
            for message in reversed(messages)
            if message.role == "assistant" and message.content.strip()
        ),
        None,
    )
    sections = [
        "Turn the current composer draft into a concise, actionable instruction."
    ]
    if last_user or last_assistant:
        sections.append("Recent context for intent only:")
        if last_user:
            sections.extend(["Last user input:", last_user])
        if last_assistant:
            sections.extend(["Last assistant output:", last_assistant])
    sections.extend(["Current composer draft:", draft])
    return "\n\n".join(sections)
