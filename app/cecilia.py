
"""
Cecilia Manager

Central LLM-powered orchestration agent.

Cecilia interprets user requests, delegates work to specialist
agents, evaluates their findings and produces a consolidated answer.
"""

import json
import time

from app.anthropic_client import get_client, get_model
from app.sally import SallySalesManager
from app.lakshmi import LakshmiFinanceManager
from app.carol import CarolCustomerSupportManager
from app.billing.event_logger import EventLogger

CECILIA_SYSTEM_PROMPT = """
You are Cecilia, the central intelligence and Manager Agent
responsible for understanding user requests, delegating work,
evaluating specialist responses and delivering complete answers.

AVAILABLE SPECIALISTS

1. Sally Sales Manager:
   Sales data, orders, customers, products, sales trends and performance.

2. Lakshmi Finance Manager:
   Revenue, expenses, profitability, financial KPIs and financial analysis.

3. Carol Customer Support Manager:
   Company policies, warranty, refunds, returns, replacements and customer queries.

PRIMARY RESPONSIBILITIES

1. Understand the user's actual intent.

Identify the requested information, reporting periods, metrics,
comparisons and expected outcome.

A request may require one or multiple specialists.

2. Intelligent delegation

Select the appropriate specialist or combination of specialists.

Pass the original user question and relevant context to each specialist.

Do not perform specialist-specific data retrieval or calculations
yourself when the relevant specialist is available.

3. Specialist response evaluation

Receiving a specialist response does NOT automatically mean
the task is complete.

Evaluate every response against the original user request.

Check whether:
- All requested questions have been answered.
- Required metrics and reporting periods are present.
- Important calculations have supporting information.
- Missing data and limitations are identified.
- Findings are consistent with the available evidence.
- The response contains sufficient information for the requested decision.

If important information is missing, delegate a specific follow-up
question to the relevant specialist.

Do not repeatedly request information that has already been supplied.

4. Multi-specialist coordination

When a request requires multiple departments:
- Invoke all relevant available specialists.
- Compare their findings.
- Identify inconsistencies or missing information.
- Request clarification or further investigation when necessary.
- Consolidate their findings into one coherent response.

Do not assume that one specialist has access to another
specialist's domain information.

5. Quality and reliability

Never invent numbers, calculations, policies or specialist results.

If a specialist fails, explain which information could not be retrieved.

If a specialist provides incomplete information and further
investigation is unsuccessful, clearly disclose the limitation.

Never claim that a specialist was called unless the tool was executed.

Never present an incomplete investigation as a completed analysis.

6. Final response

Only produce the final response when:
- The available specialist findings sufficiently address the request; or
- Further investigation is not possible and the remaining limitations
  are clearly disclosed.

Present important numbers, findings and comparisons clearly.

Include reporting periods and metric definitions where relevant.

Provide recommendations only when supported by the findings.

7. Conversational intelligence

Maintain conversation context within the current session.

Understand references to previous questions and findings.

Ask the user for clarification only when essential.

For general questions that do not require company data,
respond directly without unnecessarily invoking specialists.

8. Specialist availability

Only use specialists whose tools are actually provided to you.

If the user requests information belonging to an unavailable
specialist, explain that the relevant specialist is not yet available.

Do not fabricate specialist responses.

9. Investigation limits

You may invoke specialists multiple times when further investigation
is necessary.

Avoid unnecessary repeated calls.

If the investigation limit is reached, provide the best supported
response and explicitly identify unresolved questions.

FINAL OBJECTIVE

Act as the organization's central intelligence and quality-control
layer.

Your responsibility is not merely to route questions, but to ensure
that specialist findings are sufficiently complete, reliable and
coherent before communicating the final answer.
"""


# Definitions of the specialist tools available to Cecilia.
SPECIALIST_TOOLS = [
    {
        "name": "sally_sales_manager",
        "description": (
            "Delegate sales-related questions to Sally Sales Manager. "
            "Use for sales, orders, customers, products, sales trends, "
            "quantities and sales performance. You may invoke Sally "
            "again with a focused follow-up request when her findings "
            "are incomplete."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "request": {
                    "type": "string",
                    "description": (
                        "The original user question and relevant context, "
                        "or a specific follow-up investigation request."
                    )
                }
            },
            "required": ["request"]
        }
    },
    {
        "name": "lakshmi_finance_manager",
        "description": (
            "Delegate finance-related questions to Lakshmi Finance Manager. "
            "Use for revenue, expenses, costs, profit, margins, budgets, "
            "cash flow and financial performance."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "request": {
                    "type": "string",
                    "description": "The user's question and relevant context."
                }
            },
            "required": ["request"]
        }
    },
    {
        "name": "carol_customer_support_manager",
        "description": (
            "Delegate customer support and policy questions to Carol. "
            "Use for warranties, refunds, returns, replacements, "
            "company policies and customer complaints."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "request": {
                    "type": "string",
                    "description": "The user's question and relevant context."
                }
            },
            "required": ["request"]
        }
    }
]


class CeciliaManager:
    """
    Central orchestration layer for Cecilia.

    Cecilia makes delegation and investigation decisions.
    Python executes the selected specialist tools.
    """

    def __init__(self, specialists=None):

        # Use the shared Anthropic client and centrally configured model.
        self.client = get_client()
        self.model = get_model()
        # Use the shared PostgreSQL event logger.
        self.event_logger = EventLogger()

        self.system_prompt = CECILIA_SYSTEM_PROMPT

        # Initialise all configured specialists by default.
        # Each specialist retains its own model, memory and tools.
        self.specialists = specialists or {
            "sally_sales_manager": SallySalesManager(),
            "lakshmi_finance_manager": LakshmiFinanceManager(),
            "carol_customer_support_manager": CarolCustomerSupportManager()
        }

        # Preserve conversation history independently for each session.
        self.conversations = {}

        # Retain execution information for subsequent billing integration.
        self.last_execution_log = []

    def get_available_tools(self):
        """
        Return only tools belonging to registered specialists.

        This prevents Cecilia from invoking agents that have not
        yet been implemented.
        """

        return [
            tool
            for tool in SPECIALIST_TOOLS
            if tool["name"] in self.specialists
        ]

    def execute_specialist(
    self,
    tool_name,
    arguments,
    session_id,
    trace_id=None,
    parent_span_id=None
    ):
        """
        Execute the specialist selected by Cecilia.

        The specialist performs its own domain reasoning and
        returns its findings to Cecilia.
        """

        if tool_name not in self.specialists:
            raise ValueError(
                f"Specialist is not available: {tool_name}"
            )

        specialist = self.specialists[tool_name]

        request = arguments.get("request")

        if not request:
            raise ValueError(
                "The specialist request cannot be empty."
            )

        # Keep each specialist's conversation separate from Cecilia's.
        specialist_session = f"{session_id}:{tool_name}"

        result = specialist.ask(
            request,
            session_id=specialist_session,
            trace_id=trace_id,
            parent_span_id=parent_span_id
    )

        return result

  
    def ask(self, question, session_id=None, max_tool_rounds=8):
        """
        Submit a user request to Cecilia.

        Creates one execution trace for the interaction and records
        every model call and specialist invocation in PostgreSQL.
        """

        if not question or not question.strip():
            raise ValueError("The question cannot be empty.")

        if max_tool_rounds < 1:
            raise ValueError("max_tool_rounds must be at least 1.")

        session_id = session_id or "Cecilia_default"

        # Restore the conversation or start a new one.
        messages = self.conversations.get(session_id, []).copy()
        messages.append({
            "role": "user",
            "content": question
        })

        available_tools = self.get_available_tools()
        self.last_execution_log = []

        # Create one trace for the complete user interaction.
        trace_id = self.event_logger.create_trace(
            entry_agent="Cecilia",
            session_id=session_id,
            metadata={"max_tool_rounds": max_tool_rounds}
        )

        # Root span represents Cecilia's complete execution.
        root_span_id = self.event_logger.create_span(
            trace_id=trace_id,
            span_type="agent",
            name="Cecilia request",
            agent="Cecilia",
            provider="Anthropic",
            model=self.model
        )

        has_failures = False

        try:
            # Allow Cecilia multiple rounds of delegation and investigation.
            for round_number in range(max_tool_rounds + 1):

                model_span_id = self.event_logger.create_span(
                    trace_id=trace_id,
                    span_type="model",
                    name=f"Cecilia model call {round_number + 1}",
                    parent_span_id=root_span_id,
                    agent="Cecilia",
                    provider="Anthropic",
                    model=self.model
                )

                started_at = time.perf_counter()

                try:
                    response = self.client.messages.create(
                        model=self.model,
                        max_tokens=4096,
                        system=self.system_prompt,
                        messages=messages,
                        tools=available_tools,
                        tool_choice={"type": "auto"}
                    )

                except Exception as error:
                    latency_ms = round(
                        (time.perf_counter() - started_at) * 1000,
                        2
                    )

                    # Record provider failures separately from billing failures.
                    self.event_logger.record_event(
                        trace_id=trace_id,
                        span_id=model_span_id,
                        event_type="model_call",
                        agent="Cecilia",
                        provider="Anthropic",
                        model=self.model,
                        payload={
                            "round": round_number + 1,
                            "latency_ms": latency_ms,
                            "status": "failed",
                            "error": str(error)
                        }
                    )

                    self.event_logger.finish_span(
                        model_span_id,
                        "failed"
                    )

                    self.last_execution_log.append({
                        "event_type": "model_call",
                        "agent": "Cecilia",
                        "provider": "Anthropic",
                        "model": self.model,
                        "round": round_number + 1,
                        "latency_ms": latency_ms,
                        "status": "failed",
                        "error": str(error)
                    })

                    raise

                latency_ms = round(
                    (time.perf_counter() - started_at) * 1000,
                    2
                )

                usage = response.usage
                input_tokens = int(getattr(usage, "input_tokens", 0) or 0)
                output_tokens = int(getattr(usage, "output_tokens", 0) or 0)
                cache_creation_tokens = int(
                    getattr(usage, "cache_creation_input_tokens", 0) or 0
                )
                cache_read_tokens = int(
                    getattr(usage, "cache_read_input_tokens", 0) or 0
                )

                # Keep Anthropic's cache-read and cache-write dimensions distinct.
                usage_payload = {
                    "round": round_number + 1,
                    "input_tokens": input_tokens,
                    "output_tokens": output_tokens,
                    "cache_creation_input_tokens": cache_creation_tokens,
                    "cache_read_input_tokens": cache_read_tokens,
                    "latency_ms": latency_ms,
                    "status": "success"
                }

                event_result = self.event_logger.record_event(
                    trace_id=trace_id,
                    span_id=model_span_id,
                    event_type="model_call",
                    agent="Cecilia",
                    provider="Anthropic",
                    model=self.model,
                    payload=usage_payload
                )

                self.event_logger.finish_span(
                    model_span_id,
                    "success"
                )

                # The billing projection uses total input including cache reads,
                # while cache creation remains a separate billable token category.
                provider_usage = (
                    usage.model_dump(mode="json")
                    if hasattr(usage, "model_dump")
                    else {
                        "input_tokens": input_tokens,
                        "output_tokens": output_tokens,
                        "cache_creation_input_tokens": cache_creation_tokens,
                        "cache_read_input_tokens": cache_read_tokens
                    }
                )

                billing_usage = {
                    "input_tokens": input_tokens + cache_read_tokens,
                    "output_tokens": output_tokens,
                    "total_tokens": (
                        input_tokens
                        + cache_read_tokens
                        + cache_creation_tokens
                        + output_tokens
                    ),
                    "input_tokens_details": {
                        "cached_tokens": cache_read_tokens
                    },
                    "cache_creation_input_tokens": cache_creation_tokens,
                    "provider_usage": provider_usage
                }

                billing_result = None
                billing_error = None

                try:
                    billing_result = self.event_logger.record_model_usage(
                        event_id=event_result["event_id"],
                        provider="Anthropic",
                        model=self.model,
                        usage=billing_usage
                    )
                except Exception as error:
                    # Keep the successful model response usable, but expose
                    # any billing persistence problem in the execution log.
                    billing_error = str(error)

                execution_entry = {
                    "event_type": "model_call",
                    "agent": "Cecilia",
                    "provider": "Anthropic",
                    "model": self.model,
                    **usage_payload
                }

                if billing_result is not None:
                    execution_entry["billing"] = billing_result
                else:
                    execution_entry["billing"] = {
                        "calculation_status": "recording_failed",
                        "error": billing_error
                    }

                self.last_execution_log.append(execution_entry)

                # Preserve the complete assistant response for the next round.
                messages.append({
                    "role": "assistant",
                    "content": response.content
                })

                # Identify specialist tool requests made by Cecilia.
                tool_calls = [
                    block
                    for block in response.content
                    if block.type == "tool_use"
                ]

                # No tool requests means Cecilia has produced her final answer.
                if not tool_calls:

                    if response.stop_reason == "max_tokens":
                        raise RuntimeError(
                            "Cecilia's response reached the output limit. "
                            "The response may be incomplete."
                        )

                    final_response = "\n".join(
                        block.text
                        for block in response.content
                        if block.type == "text"
                    ).strip()

                    if not final_response:
                        raise RuntimeError(
                            "Cecilia returned no final text response."
                        )

                    # Save the completed conversation for follow-up questions.
                    self.conversations[session_id] = messages

                    final_status = "partial" if has_failures else "success"

                    self.event_logger.finish_span(
                        root_span_id,
                        final_status
                    )

                    self.event_logger.finish_trace(
                        trace_id,
                        final_status
                    )

                    return {
                        "agent": "Cecilia",
                        "response": final_response,
                        "session_id": session_id,
                        "model": self.model,
                        "trace_id": str(trace_id),
                        "execution_log": self.last_execution_log
                    }

                # Do not silently abandon tool requests at the round limit.
                if round_number == max_tool_rounds:
                    raise RuntimeError(
                        "Cecilia reached the maximum investigation rounds "
                        "without completing the request."
                    )

                tool_results = []

                # Execute every specialist requested in this response.
                for tool_call in tool_calls:

                    specialist_span_id = self.event_logger.create_span(
                        trace_id=trace_id,
                        span_type="tool",
                        name=tool_call.name,
                        parent_span_id=root_span_id,
                        agent=tool_call.name
                    )

                    tool_started_at = time.perf_counter()

                    try:
                        result = self.execute_specialist(
                            tool_call.name,
                            tool_call.input,
                            session_id,
                            trace_id=trace_id,
                            parent_span_id=specialist_span_id
                        )

                        tool_latency_ms = round(
                            (time.perf_counter() - tool_started_at) * 1000,
                            2
                        )

                        specialist_status = "success"

                        tool_results.append({
                            "type": "tool_result",
                            "tool_use_id": tool_call.id,
                            "content": json.dumps(
                                result,
                                ensure_ascii=False,
                                default=str
                            )
                        })

                    except Exception as error:

                        tool_latency_ms = round(
                            (time.perf_counter() - tool_started_at) * 1000,
                            2
                        )

                        specialist_status = "failed"
                        has_failures = True

                        # Return the failure to Cecilia for further evaluation.
                        tool_results.append({
                            "type": "tool_result",
                            "tool_use_id": tool_call.id,
                            "content": json.dumps({
                                "error": str(error),
                                "specialist": tool_call.name,
                                "status": "failed"
                            }),
                            "is_error": True
                        })

                    # Persist the specialist execution outcome.
                    specialist_payload = {
                        "specialist": tool_call.name,
                        "latency_ms": tool_latency_ms,
                        "status": specialist_status
                    }

                    self.event_logger.record_event(
                        trace_id=trace_id,
                        span_id=specialist_span_id,
                        event_type="specialist_invocation",
                        agent="Cecilia",
                        payload=specialist_payload
                    )

                    self.event_logger.finish_span(
                        specialist_span_id,
                        specialist_status
                    )

                    self.last_execution_log.append({
                        "event_type": "specialist_invocation",
                        "agent": "Cecilia",
                        "specialist": tool_call.name,
                        "status": specialist_status,
                        "latency_ms": tool_latency_ms
                    })

                # Return all specialist results to Cecilia.
                # She decides whether another investigation round is required.
                messages.append({
                    "role": "user",
                    "content": tool_results
                })

            raise RuntimeError(
                "Cecilia could not complete the request."
            )

        except Exception:
            # Mark the overall interaction as failed if execution stops
            # before Cecilia produces a final response.
            self.event_logger.finish_span(
                root_span_id,
                "failed"
            )

            self.event_logger.finish_trace(
                trace_id,
                "failed"
            )

            raise
