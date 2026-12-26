"""
Controlled integration test for Cecilia and Sally observability.

The test uses mocked Anthropic and OpenAI responses, so it makes no
external model API calls. It writes a real execution trace to PostgreSQL
and verifies the parent-child span hierarchy.
"""

from types import SimpleNamespace
from uuid import uuid4

from app.billing.db import get_connection
from app.cecilia import CeciliaManager
from app.sally import SallySalesManager


# ---------------------------------------------------------
# 1. Mock Sally's OpenAI Responses API
# ---------------------------------------------------------

class MockOpenAIResponses:
    """Return one tool request followed by a final answer per Sally call."""

    def __init__(self):
        self.call_count = 0

    def create(self, **kwargs):
        self.call_count += 1

        # Odd calls ask for the sales-data tool.
        if self.call_count % 2 == 1:
            return SimpleNamespace(
                id=f"mock_sally_response_{self.call_count}",
                output=[
                    SimpleNamespace(
                        type="function_call",
                        id=f"mock_function_{self.call_count}",
                        call_id=f"mock_call_{self.call_count}",
                        name="get_sales_records",
                        arguments="{}"
                    )
                ],
                output_text="",
                usage=SimpleNamespace(
                    input_tokens=120,
                    output_tokens=25,
                    total_tokens=145,
                    input_tokens_details=SimpleNamespace(cached_tokens=0)
                )
            )

        # Even calls return Sally's completed analysis.
        return SimpleNamespace(
            id=f"mock_sally_response_{self.call_count}",
            output=[
                SimpleNamespace(type="message")
            ],
            output_text=(
                "Sales revenue for the period is ₹25 lakh. "
                "The regional breakdown is North ₹10 lakh, "
                "South ₹9 lakh, and West ₹6 lakh."
            ),
            usage=SimpleNamespace(
                input_tokens=160,
                output_tokens=45,
                total_tokens=205,
                input_tokens_details=SimpleNamespace(cached_tokens=0)
            )
        )


class MockOpenAIClient:
    def __init__(self):
        self.responses = MockOpenAIResponses()


# ---------------------------------------------------------
# 2. Mock Cecilia's Anthropic Messages API
# ---------------------------------------------------------

def make_cecilia_tool_response(request, tool_id):
    return SimpleNamespace(
        content=[
            SimpleNamespace(
                type="tool_use",
                id=tool_id,
                name="sally_sales_manager",
                input={"request": request}
            )
        ],
        stop_reason="tool_use",
        usage=SimpleNamespace(input_tokens=100, output_tokens=30)
    )


def make_cecilia_final_response():
    return SimpleNamespace(
        content=[
            SimpleNamespace(
                type="text",
                text=(
                    "Sales revenue was ₹25 lakh. "
                    "The regional breakdown is North ₹10 lakh, "
                    "South ₹9 lakh, and West ₹6 lakh."
                )
            )
        ],
        stop_reason="end_turn",
        usage=SimpleNamespace(input_tokens=150, output_tokens=50)
    )


class MockAnthropicMessages:
    def __init__(self):
        self.call_count = 0

    def create(self, **kwargs):
        self.call_count += 1

        if self.call_count == 1:
            return make_cecilia_tool_response(
                "Find total sales revenue and regional breakdown.",
                "cecilia_tool_001"
            )

        if self.call_count == 2:
            return make_cecilia_tool_response(
                "Please verify and provide the regional breakdown.",
                "cecilia_tool_002"
            )

        return make_cecilia_final_response()


class MockAnthropicClient:
    def __init__(self):
        self.messages = MockAnthropicMessages()


# ---------------------------------------------------------
# 3. Read the persisted trace from PostgreSQL
# ---------------------------------------------------------

def read_trace_from_database(trace_id):
    """Return the trace, spans and events recorded for this test."""

    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT status
                FROM execution_traces
                WHERE trace_id = %s
                """,
                (trace_id,)
            )
            trace_row = cursor.fetchone()

            cursor.execute(
                """
                SELECT
                    span_id,
                    parent_span_id,
                    span_type,
                    name,
                    agent,
                    status
                FROM execution_spans
                WHERE trace_id = %s
                """,
                (trace_id,)
            )
            span_rows = cursor.fetchall()

            cursor.execute(
                """
                SELECT sequence_number, event_type, agent
                FROM interaction_events
                WHERE trace_id = %s
                ORDER BY sequence_number
                """,
                (trace_id,)
            )
            event_rows = cursor.fetchall()

    if trace_row is None:
        raise AssertionError("The execution trace was not found in PostgreSQL.")

    spans = [
        {
            "span_id": row[0],
            "parent_span_id": row[1],
            "span_type": row[2],
            "name": row[3],
            "agent": row[4],
            "status": row[5]
        }
        for row in span_rows
    ]

    events = [
        {
            "sequence_number": row[0],
            "event_type": row[1],
            "agent": row[2]
        }
        for row in event_rows
    ]

    return trace_row[0], spans, events


# ---------------------------------------------------------
# 4. Run the controlled integration test
# ---------------------------------------------------------

def main():
    # Use the real Sally class and real PostgreSQL EventLogger.
    sally = SallySalesManager()

    # Replace only the external model client and sales-data operation.
    sally.client = MockOpenAIClient()
    sally.execute_tool = lambda tool_name, arguments: [
        {"region": "North", "sales": 1000000},
        {"region": "South", "sales": 900000},
        {"region": "West", "sales": 600000}
    ]

    cecilia = CeciliaManager(
        specialists={"sally_sales_manager": sally}
    )
    cecilia.client = MockAnthropicClient()

    unique_session = f"trace_test_{uuid4()}"

    result = cecilia.ask(
        "Give me total sales revenue and the regional breakdown.",
        session_id=unique_session
    )

    trace_id = result["trace_id"]
    trace_status, spans, events = read_trace_from_database(trace_id)

    # Find the relevant spans by their type, name and agent.
    root_spans = [
        span for span in spans
        if span["span_type"] == "agent"
        and span["name"] == "Cecilia request"
    ]

    cecilia_specialist_spans = [
        span for span in spans
        if span["span_type"] == "tool"
        and span["name"] == "sally_sales_manager"
        and span["agent"] == "sally_sales_manager"
    ]

    sally_agent_spans = [
        span for span in spans
        if span["span_type"] == "agent"
        and span["name"] == "Sally request"
        and span["agent"] == "Sally"
    ]

    sally_model_spans = [
        span for span in spans
        if span["span_type"] == "model"
        and span["agent"] == "Sally"
    ]

    sally_tool_spans = [
        span for span in spans
        if span["span_type"] == "tool"
        and span["agent"] == "Sally"
    ]

    # Cecilia should call Sally twice, creating two separate branches.
    assert len(root_spans) == 1, "Expected one Cecilia root span."
    assert len(cecilia_specialist_spans) == 2, (
        "Expected two Cecilia specialist-invocation spans."
    )
    assert len(sally_agent_spans) == 2, (
        "Expected a separate Sally agent span for each invocation."
    )
    assert len(sally_model_spans) == 4, (
        "Expected two model calls for each Sally invocation."
    )
    assert len(sally_tool_spans) == 2, (
        "Expected one Sally tool span for each invocation."
    )

    root_span_id = root_spans[0]["span_id"]

    # Each Cecilia specialist span must be a direct child of Cecilia.
    for span in cecilia_specialist_spans:
        assert span["parent_span_id"] == root_span_id, (
            "A Cecilia specialist span has an incorrect parent."
        )

    # Each Sally agent span must be a child of its matching Cecilia span.
    specialist_parent_ids = {
        span["span_id"] for span in cecilia_specialist_spans
    }
    for span in sally_agent_spans:
        assert span["parent_span_id"] in specialist_parent_ids, (
            "A Sally agent span is not attached to Cecilia's invocation span."
        )

    # Sally's model and tool spans must be children of a Sally agent span.
    sally_agent_ids = {
        span["span_id"] for span in sally_agent_spans
    }
    for span in sally_model_spans + sally_tool_spans:
        assert span["parent_span_id"] in sally_agent_ids, (
            "A Sally activity is not attached to a Sally agent span."
        )

    # Every span and the overall trace should have completed successfully.
    assert trace_status == "success", (
        f"Expected trace status 'success', received {trace_status!r}."
    )
    assert all(span["status"] == "success" for span in spans), (
        "At least one execution span did not finish successfully."
    )

    # Verify both mock clients were used, with no live API calls.
    assert cecilia.client.messages.call_count == 3
    assert sally.client.responses.call_count == 4

    # Verify events were persisted and have sequential numbering.
    assert events, "No interaction events were persisted."
    sequence_numbers = [event["sequence_number"] for event in events]
    assert sequence_numbers == list(
        range(sequence_numbers[0], sequence_numbers[0] + len(sequence_numbers))
    ), "Event sequence numbers are not continuous."

    print("\n========== TRACE INTEGRATION TEST ==========")
    print("Result:", result["response"])
    print("Trace ID:", trace_id)
    print("Trace status:", trace_status)
    print("Cecilia model calls:", cecilia.client.messages.call_count)
    print("Sally model calls:", sally.client.responses.call_count)
    print("Cecilia specialist spans:", len(cecilia_specialist_spans))
    print("Sally agent spans:", len(sally_agent_spans))
    print("Sally model spans:", len(sally_model_spans))
    print("Sally tool spans:", len(sally_tool_spans))
    print("Persisted events:", len(events))

    print("\nVerified span hierarchy:")
    print("Cecilia root")
    print("  └── Cecilia specialist invocation")
    print("        └── Sally agent")
    print("              ├── Sally model calls")
    print("              └── Sally tool call")

    print("\nSUCCESS: Cecilia and Sally share one PostgreSQL trace,")
    print("and all tested parent-child span relationships are correct.")
    print("No external model API calls were made.")


if __name__ == "__main__":
    main()
