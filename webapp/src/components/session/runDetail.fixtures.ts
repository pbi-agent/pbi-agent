import type { ObservabilityEvent, ObservabilityEventSummary, RunSession } from "../../types";

export function makeRun(overrides: Partial<RunSession> = {}): RunSession {
  return {
    run_session_id: "run-1",
    session_id: "session-1",
    parent_run_session_id: null,
    agent_name: "Agent",
    agent_type: "agent",
    provider: "openai",
    provider_id: "openai-main",
    profile_id: null,
    model: "gpt-5.4",
    reasoning_effort: null,
    status: "completed",
    started_at: "2026-04-27T10:00:00Z",
    ended_at: "2026-04-27T10:00:01Z",
    total_duration_ms: 1000,
    input_tokens: 1,
    cached_input_tokens: 0,
    cache_write_tokens: 0,
    cache_write_1h_tokens: 0,
    output_tokens: 2,
    reasoning_tokens: 0,
    provider_total_tokens: 3,
    estimated_cost_usd: 0,
    total_tool_calls: 0,
    total_api_calls: 1,
    error_count: 0,
    metadata: null,
    ...overrides,
  };
}

export function makeEvent(overrides: Partial<ObservabilityEventSummary>): ObservabilityEventSummary {
  return {
    run_session_id: "run-1",
    session_id: "session-1",
    step_index: 1,
    event_type: "run_end",
    timestamp: "2026-04-27T10:00:01Z",
    duration_ms: 1000,
    provider: "openai",
    model: "gpt-5.4",
    url: null,
    tool_name: null,
    tool_call_id: null,
    tool_duration_ms: null,
    prompt_tokens: null,
    completion_tokens: null,
    total_tokens: 3,
    cached_input_tokens: null,
    reasoning_tokens: null,
    status_code: null,
    success: true,
    error_message: null,
    has_payload: false,
    ...overrides,
  };
}

/** The full event the payload endpoint returns for a listed event. */
export function withPayloads(
  event: ObservabilityEventSummary,
  payloads: Partial<ObservabilityEvent>,
): ObservabilityEvent {
  return {
    ...event,
    request_config: null,
    request_payload: null,
    response_payload: null,
    tool_input: null,
    tool_output: null,
    metadata: null,
    ...payloads,
  };
}
