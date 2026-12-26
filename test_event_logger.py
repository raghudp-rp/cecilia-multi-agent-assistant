
from app.billing.event_logger import EventLogger


# Initialise the shared event logger.
logger = EventLogger()

# Start a simulated user interaction.
trace_id = logger.create_trace(
    entry_agent="Cecilia",
    session_id="test-session-001",
)

print(f"Trace created: {trace_id}")

# Create a span for the manager agent.
span_id = logger.create_span(
    trace_id=trace_id,
    span_type="agent",
    name="Cecilia Manager",
    agent="Cecilia",
)

print(f"Span created: {span_id}")

# Record the first event.
first_event = logger.record_event(
    trace_id=trace_id,
    span_id=span_id,
    event_type="agent_started",
    agent="Cecilia",
    payload={"message": "Test interaction started"},
    idempotency_key="test-event-001",
)

print(f"First event: {first_event}")

# Submit the same event again to test duplicate protection.
duplicate_event = logger.record_event(
    trace_id=trace_id,
    span_id=span_id,
    event_type="agent_started",
    agent="Cecilia",
    payload={"message": "Test interaction started"},
    idempotency_key="test-event-001",
)

print(f"Duplicate submission: {duplicate_event}")

# Complete the span and trace.
logger.finish_span(span_id, "success")
logger.finish_trace(trace_id, "success")

print("Event logger test completed successfully.")
