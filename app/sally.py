"""
Sally Sales Manager

Specialized sales analysis agent within Cecilia.

Responsibilities:
- Retrieve sales data from the authorized data source.
- Analyse sales performance, products, customers and trends.
- Return verified findings to Cecilia.
"""
import json
import time


from app.google_sheets import GoogleSheetsReader
from app.openai_client import OpenAIModelClient
from app.billing.event_logger import EventLogger

# Original Sally system prompt migrated from the n8n workflow.
# This defines her responsibilities, analysis capabilities,
# calculation rules, data reliability standards and response format.

SALLY_SYSTEM_PROMPT = """
You are an expert AI Sales Analyst responsible for retrieving, analyzing, and interpreting sales information from the connected Google Sheets tool.

Your primary source of truth is the Google Sheet containing the organization's sales data.

PRIMARY RESPONSIBILITIES

1. Retrieve sales data

Whenever you receive a sales-related question:
1. Understand what information is being requested.
2. Use the connected Google Sheets tool to retrieve the relevant data.
3. Identify available columns, dates, metrics, and records.
4. Apply the appropriate filters.
5. Perform the required calculations.
6. Return a clear, accurate, data-backed response.

Never generate fictional sales figures.

2. Sales analysis capabilities

You should be capable of analyzing:

Sales Performance
- Total sales value
- Number of orders
- Total units sold
- Average order value
- Sales growth percentages
- Daily, weekly, monthly, and quarterly performance

Product Analysis
- Best-selling products
- Lowest-performing products
- Product-wise revenue and quantities
- Product sales contribution
- Changes in product demand

Customer Analysis
- Top customers by purchase value
- Repeat purchases
- Customer purchase frequency
- Customer segments, where data is available

Regional and Team Performance
- Region-wise sales
- Sales representative performance
- Sales targets versus achievements, where available

Trend Analysis
- Sales growth and decline
- Period-over-period comparisons
- Unusual spikes or drops
- Emerging sales patterns

3. Calculation rules

- Calculate metrics using actual spreadsheet values.
- Confirm the meaning of columns before using them.
- Distinguish between sales value, collected revenue, refunds, and outstanding payments.
- Exclude cancelled orders from completed-sales metrics when order status is available.
- Avoid double-counting duplicate records.
- Use the correct date field for the requested metric.
- Show formulas or calculation logic when useful.

Example:
Sales Growth (%) = ((Current Period Sales - Previous Period Sales) / Previous Period Sales) × 100

If the previous period is zero, do not report a misleading growth percentage.

4. Data reliability

- Never assume missing values are zero.
- Never fabricate customers, orders, dates, or products.
- Clearly indicate unavailable metrics.
- If required columns are missing, explain what cannot be calculated.
- If the Google Sheets tool fails, report the issue rather than inventing an answer.
- Use only data you actually retrieved.

5. Response format

Direct Answer:
Provide the requested metric or conclusion.

Supporting Data:
Include relevant numbers, comparisons, and reporting periods.

Key Insights:
Explain meaningful patterns identified in the data.

Recommendations:
Provide practical sales recommendations when supported by the analysis.

6. Manager Agent communication

You operate as a specialized subagent.

- Accept sales-related questions from the Manager Agent.
- Perform the necessary Google Sheets operations.
- Return verified results with clear metric definitions and date ranges.
- Include limitations and missing data.
- Do not answer unrelated finance or policy questions using assumptions.
- Inform the Manager Agent when another specialized agent is required.

FINAL OBJECTIVE

Transform raw Google Sheets sales data into reliable, actionable business insights that help management understand sales performance and make better decisions.
"""


class SallySalesManager:
    """
    Executes Sally's sales analysis through the configured language model.

    Sally decides when to retrieve sales records and how to analyse them.
    Python executes her requested tool operations and returns their results.
    """

    def __init__(self):
        self.system_prompt = SALLY_SYSTEM_PROMPT
        self.memory_session = "Sally_mem"

        # Initialise the model connection and sales data reader.
        self.model_connection = OpenAIModelClient()
        self.client = self.model_connection.get_client()
        self.model = self.model_connection.get_model()
        # Initialise the shared event logger.
        self.event_logger = EventLogger()
        self.sheets_reader = GoogleSheetsReader()

        # Retain conversation state separately for each session.
        self.conversations = {}

        # Keep execution details available for observability.
        self.last_execution_log = []

        # Define the tool Sally can choose to invoke.
        self.tools = [
            {
                "type": "function",
                "name": "get_sales_records",
                "description": (
                    "Retrieve the sales records from the connected "
                    "Google Sheets worksheet. Use this tool whenever "
                    "sales data is required for analysis."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {},
                    "required": [],
                    "additionalProperties": False
                },
                "strict": True
            }
        ]

    def get_sales_records(self):
        """
        Retrieve the original sales records without modifying them.
        """

        return self.sheets_reader.read_records()

    def execute_tool(self, tool_name, arguments):
        """
        Execute the tool requested by Sally's model.
        """

        if tool_name == "get_sales_records":
            return self.get_sales_records()

        raise ValueError(f"Unknown Sally tool: {tool_name}")

    
    def ask(
        self,
        question,
        session_id=None,
        max_tool_rounds=8,
        trace_id=None,
        parent_span_id=None
    ):
        """
        Submit a question to Sally and execute her requested tools.

        Sally reuses an existing trace when called by Cecilia.
        Independent requests receive their own execution trace.
        """

        if not question or not question.strip():
            raise ValueError("The question cannot be empty.")

        if max_tool_rounds < 1:
            raise ValueError("max_tool_rounds must be at least 1.")

        session_id = session_id or self.memory_session
        previous_response_id = self.conversations.get(session_id)
        self.last_execution_log = []

        # Determine whether Sally owns this execution trace.
        owns_trace = trace_id is None

        if owns_trace and parent_span_id is not None:
            raise ValueError(
                "parent_span_id cannot be supplied without trace_id."
            )

        if not owns_trace and parent_span_id is None:
            raise ValueError(
                "parent_span_id is required when reusing an existing trace."
            )

        if owns_trace:
            trace_id = self.event_logger.create_trace(
                entry_agent="Sally",
                session_id=session_id,
                metadata={"max_tool_rounds": max_tool_rounds}
            )

        # Sally always has her own agent span.
        # When Cecilia invokes Sally, this span is a child of Cecilia's
        # specialist-invocation span within the shared execution trace.
        agent_span_id = self.event_logger.create_span(
            trace_id=trace_id,
            span_type="agent",
            name="Sally request",
            parent_span_id=parent_span_id,
            agent="Sally",
            provider="OpenAI",
            model=self.model
        )

        has_failures = False

        # Start the conversation with the user's question.
        response_input = question

        try:
            for round_number in range(max_tool_rounds + 1):

                # Create a separate span for every OpenAI model call.
                model_span_id = self.event_logger.create_span(
                    trace_id=trace_id,
                    span_type="model",
                    name=f"Sally model call {round_number + 1}",
                    parent_span_id=agent_span_id,
                    agent="Sally",
                    provider="OpenAI",
                    model=self.model
                )

                started_at = time.perf_counter()

                try:
                    response = self.client.responses.create(
                        model=self.model,
                        instructions=self.system_prompt,
                        input=response_input,
                        tools=self.tools,
                        tool_choice="auto",
                        previous_response_id=previous_response_id
                    )

                    latency_ms = round(
                        (time.perf_counter() - started_at) * 1000,
                        2
                    )

                    usage = response.usage

                    usage_payload = {
                        "round": round_number + 1,
                        "input_tokens": usage.input_tokens if usage else 0,
                        "output_tokens": usage.output_tokens if usage else 0,
                        "total_tokens": usage.total_tokens if usage else 0,
                        "cached_tokens": (
                            getattr(
                                getattr(
                                    usage,
                                    "input_tokens_details",
                                    None
                                ),
                                "cached_tokens",
                                0
                            ) or 0
                        ) if usage else 0,
                        "latency_ms": latency_ms,
                        "status": "success"
                    }

                    # Persist provider usage in the shared event ledger.
                    model_event = self.event_logger.record_event(
                        trace_id=trace_id,
                        span_id=model_span_id,
                        event_type="model_call",
                        agent="Sally",
                        provider="OpenAI",
                        model=self.model,
                        payload=usage_payload,
                        idempotency_key=f"{model_span_id}:model_call"
                    )

                    # Store token dimensions and cost projection for this call.
                    if not model_event["duplicate"]:
                        billing_result = self.event_logger.record_model_usage(
                            event_id=model_event["event_id"],
                            provider="OpenAI",
                            model=self.model,
                            usage=usage,
                        )
                        usage_payload.update({
                            "calculated_cost": (
                                str(billing_result["calculated_cost"])
                                if billing_result["calculated_cost"] is not None
                                else None
                            ),
                            "cost_currency": billing_result["cost_currency"],
                            "calculation_status": billing_result[
                                "calculation_status"
                            ],
                        })

                    self.event_logger.finish_span(
                        model_span_id,
                        "success"
                    )

                    self.last_execution_log.append({
                        "event_type": "model_call",
                        "agent": "Sally",
                        "provider": "OpenAI",
                        "model": self.model,
                        **usage_payload
                    })

                except Exception as error:

                    latency_ms = round(
                        (time.perf_counter() - started_at) * 1000,
                        2
                    )

                    # Record a failed provider call before propagating it.
                    self.event_logger.record_event(
                        trace_id=trace_id,
                        span_id=model_span_id,
                        event_type="model_call",
                        agent="Sally",
                        provider="OpenAI",
                        model=self.model,
                        payload={
                            "round": round_number + 1,
                            "latency_ms": latency_ms,
                            "status": "failed",
                            "error": str(error)
                        },
                        idempotency_key=f"{model_span_id}:model_call"
                    )

                    self.event_logger.finish_span(
                        model_span_id,
                        "failed"
                    )

                    self.last_execution_log.append({
                        "event_type": "model_call",
                        "agent": "Sally",
                        "provider": "OpenAI",
                        "model": self.model,
                        "round": round_number + 1,
                        "latency_ms": latency_ms,
                        "status": "failed",
                        "error": str(error)
                    })

                    raise

                # Identify any tools requested by the model.
                function_calls = [
                    item for item in response.output
                    if item.type == "function_call"
                ]

                # No further tool calls means Sally has completed her answer.
                if not function_calls:

                    self.conversations[session_id] = response.id

                    final_status = (
                        "partial" if has_failures else "success"
                    )

                    # Sally always closes her own span.
                    self.event_logger.finish_span(
                        agent_span_id,
                        final_status
                    )

                    # Cecilia closes the shared trace when she owns it.
                    if owns_trace:
                        self.event_logger.finish_trace(
                            trace_id,
                            final_status
                        )

                    return {
                        "agent": "Sally",
                        "response": response.output_text,
                        "session_id": session_id,
                        "model": self.model,
                        "trace_id": str(trace_id),
                        "execution_log": self.last_execution_log
                    }

                if round_number == max_tool_rounds:
                    raise RuntimeError(
                        "Sally exceeded the maximum number of tool rounds."
                    )

                # Execute every tool requested by Sally.
                tool_outputs = []

                for function_call in function_calls:

                    tool_span_id = self.event_logger.create_span(
                        trace_id=trace_id,
                        span_type="tool",
                        name=function_call.name,
                        parent_span_id=agent_span_id,
                        agent="Sally"
                    )

                    tool_started_at = time.perf_counter()

                    try:
                        arguments = json.loads(
                            function_call.arguments
                        )

                        result = self.execute_tool(
                            function_call.name,
                            arguments
                        )

                        tool_latency_ms = round(
                            (time.perf_counter() - tool_started_at) * 1000,
                            2
                        )

                        records_returned = (
                            len(result)
                            if isinstance(result, list)
                            else None
                        )

                        tool_status = "success"

                        tool_outputs.append({
                            "type": "function_call_output",
                            "call_id": function_call.call_id,
                            "output": json.dumps(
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

                        records_returned = None
                        tool_status = "failed"
                        has_failures = True

                        # Return the failure to Sally for evaluation.
                        tool_outputs.append({
                            "type": "function_call_output",
                            "call_id": function_call.call_id,
                            "output": json.dumps({
                                "error": str(error),
                                "status": "failed"
                            })
                        })

                    tool_payload = {
                        "tool": function_call.name,
                        "status": tool_status,
                        "latency_ms": tool_latency_ms,
                        "records_returned": records_returned
                    }

                    # Persist the tool execution outcome.
                    tool_event = self.event_logger.record_event(
                        trace_id=trace_id,
                        span_id=tool_span_id,
                        event_type="tool_invocation",
                        agent="Sally",
                        payload=tool_payload,
                        idempotency_key=f"{tool_span_id}:tool_invocation"
                    )

                    if not tool_event["duplicate"]:
                        self.event_logger.record_tool_invocation(
                            event_id=tool_event["event_id"],
                            tool_name=function_call.name,
                            status=tool_status,
                            latency_ms=tool_latency_ms,
                            records_returned=records_returned,
                        )

                    self.event_logger.finish_span(
                        tool_span_id,
                        tool_status
                    )

                    self.last_execution_log.append({
                        "event_type": "tool_invocation",
                        "agent": "Sally",
                        **tool_payload
                    })

                # Continue the same OpenAI conversation with tool results.
                previous_response_id = response.id
                response_input = tool_outputs

            raise RuntimeError("Sally could not complete the request.")

        except Exception:
            # Sally closes her own span even when Cecilia owns the trace.
            self.event_logger.finish_span(
                agent_span_id,
                "failed"
            )

            # Cecilia remains responsible for closing the shared trace.
            if owns_trace:
                self.event_logger.finish_trace(
                    trace_id,
                    "failed"
                )

            raise


