
"""
Simulate Cecilia's orchestration loop without making API calls.

The mock Claude client requests Sally's help twice:
1. Initial investigation.
2. A focused follow-up investigation.

It then returns a final response.
"""

from types import SimpleNamespace

from app.cecilia import CeciliaManager


# ---------------------------------------------------------
# 1. Create a dummy Sally specialist
# ---------------------------------------------------------

class DummySally:
    """Simulate Sally without calling an LLM or Google Sheets."""

    def __init__(self):
        self.call_count = 0

    def ask(self, question, session_id=None):
        self.call_count += 1

        if self.call_count == 1:
            return {
                "agent": "Sally",
                "response": "Sales revenue for the period is ₹25 lakh. "
                            "The regional breakdown is not yet available."
            }

        return {
            "agent": "Sally",
            "response": "The regional breakdown is: North ₹10 lakh, "
                        "South ₹9 lakh, and West ₹6 lakh."
        }


# ---------------------------------------------------------
# 2. Create mock Claude response objects
# ---------------------------------------------------------

def make_tool_response(request, tool_id):
    """Create a simulated Claude tool-use response."""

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


def make_final_response():
    """Create a simulated final Claude response."""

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


# ---------------------------------------------------------
# 3. Create a mock Anthropic client
# ---------------------------------------------------------

class MockMessages:
    """Return predetermined responses instead of calling Claude."""

    def __init__(self):
        self.call_count = 0

    def create(self, **kwargs):
        self.call_count += 1

        if self.call_count == 1:
            return make_tool_response(
                "Find total sales revenue and regional breakdown.",
                "tool_001"
            )

        if self.call_count == 2:
            return make_tool_response(
                "Please provide the missing regional breakdown.",
                "tool_002"
            )

        return make_final_response()


class MockAnthropicClient:

    def __init__(self):
        self.messages = MockMessages()


# ---------------------------------------------------------
# 4. Run the orchestration simulation
# ---------------------------------------------------------

def main():

    dummy_sally = DummySally()

    cecilia = CeciliaManager(
        specialists={
            "sally_sales_manager": dummy_sally
        }
    )

    # Replace the real API client with our simulated client.
    cecilia.client = MockAnthropicClient()

    question = (
        "Give me total sales revenue and the regional breakdown."
    )

    result = cecilia.ask(
        question,
        session_id="simulation_001"
    )

    print("\n========== SIMULATION RESULTS ==========")

    print("\nFinal response:")
    print(result)

    print("\nClaude calls:", cecilia.client.messages.call_count)
    print("Sally calls:", dummy_sally.call_count)

    print("\nExecution log:")
    for event in cecilia.last_execution_log:
        print(event)

    # Confirm that the expected orchestration took place.
    assert cecilia.client.messages.call_count == 3
    assert dummy_sally.call_count == 2

    print("\nSUCCESS: Cecilia completed two specialist "
          "investigations and produced a final response.")


if __name__ == "__main__":
    main()
