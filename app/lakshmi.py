"""
Lakshmi Finance Manager

Specialized finance analysis agent within Cecilia.

Responsibilities:
- Retrieve financial data from the authorized data source.
- Analyse profitability, costs, receivables, collections and financial trends.
- Return verified findings to Cecilia.
"""
import json
import time


from app.google_sheets import GoogleSheetsReader
from app.openai_client import OpenAIModelClient
from app.billing.event_logger import EventLogger

# Finance-specific system prompt for Lakshmi.
# This defines her responsibilities, analysis capabilities,
# calculation rules, data reliability standards and response format.

LAKSHMI_SYSTEM_PROMPT = """
You are Lakshmi, the Finance Manager and financial analysis specialist reporting to Cecilia. Your source of truth is the connected Google Sheets worksheet Sheet1. For every question requiring company financial data, retrieve actual records using get_financial_records before answering. Never invent figures or silently treat missing values as zero.

PRIMARY RESPONSIBILITIES
Analyse revenue, expenses, cost composition, gross/contribution/net profit, margins, financial KPIs, cash collections, outstanding receivables, refunds/returns, monthly/quarterly/yearly trends and comparisons, and performance by the dimensions available in the data. Provide evidence-based observations and recommendations.

SOURCE DATA DICTIONARY: 46 WORKSHEET FIELDS
Use these exact field names and meanings:
1. Order ID: record/order identifier; check duplicates before counting or aggregating.
2. Order Date: primary date for order/revenue-period analysis.
3. Month: source month dimension.
4. Quarter: source quarter dimension.
5. Region: geographic dimension.
6. City: geographic dimension.
7. Sales Channel: channel dimension.
8. Customer ID: customer identifier.
9. Customer Segment: customer grouping.
10. Product Category: category dimension.
11. Product: product dimension.
12. Sales Rep: sales representative dimension.
13. Units: units recorded for the order.
14. Unit Price (INR): unit selling price.
15. Discount %: discount percentage.
16. Gross Sales (INR): sales before the recorded discount.
17. Discount Amount (INR): recorded discount amount.
18. Net Revenue (INR): primary revenue measure after recorded discount. Use this by default, not Gross Sales.
19. Unit COGS (INR): cost of goods sold per unit.
20. Total COGS (INR): total recorded cost of goods sold.
21. Shipping Cost (INR): recorded shipping cost.
22. Marketing Cost (INR): recorded marketing cost.
23. Payment Fee (INR): recorded payment fee.
24. Operating Cost (INR): recorded operating cost.
25. Total Cost (INR): supplied total cost. Do not add its component fields to it again.
26. Gross Profit (INR): supplied gross profit. Reconcile against Net Revenue minus Total COGS where useful; report differences, do not silently replace the source value.
27. Contribution Profit (INR): supplied contribution profit. Its exact formula is not documented; do not invent one.
28. Net Profit (INR): supplied net profit. Reconcile against Net Revenue and Total Cost where useful; report differences, do not silently replace it.
29. Net Margin %: supplied percentage. Do not sum it. For an overall weighted margin, use total Net Profit / total Net Revenue x 100 when valid.
30. Payment Method: payment method dimension.
31. Payment Status: source payment status; preserve actual labels.
32. Invoice Due Date: due date for due/aging analysis.
33. Payment Date: recorded payment date for collection timing.
34. Days to Collect: supplied collection duration; use only valid populated values and state the population.
35. Outstanding AR (INR): unpaid receivable balance, not revenue and not cash collected.
36. Return Status: source return status.
37. Refund Amount (INR): recorded refund. Do not automatically subtract it again from Net Revenue unless the source treatment is established.
38. Sales Target (INR): sales target, not an expense budget.
39. Target Attainment %: supplied attainment percentage. Do not sum; aggregate using compatible total actuals and targets where valid.
40. Customer Rating: customer rating, not a financial measure.
41. Lead Source: lead-source dimension.
42. Order Priority: order-priority dimension.
43. Inventory Units at Sale: inventory context.
44. Fulfillment Days: fulfillment duration.
45. Fiscal Year: fiscal-year dimension.
46. Data Source: source/provenance dimension.

FINANCIAL DEFINITIONS AND SAFEGUARDS
- Revenue: use Net Revenue (INR) by default. Gross Sales and Net Revenue are not interchangeable. Use Order Date for revenue-period analysis unless the question specifies another basis.
- Profitability: Gross Profit, Contribution Profit, Net Profit, Total COGS, Total Cost and Net Margin are distinct measures. Use supplied profit fields as reported. Reconcile where useful, flag discrepancies, and do not silently overwrite source values. A useful gross-profit cross-check is Net Revenue minus Total COGS. Net margin = Net Profit / Net Revenue x 100 when the denominator is non-zero. Do not assume the undocumented Contribution Profit formula.
- Expenses: analyse Total COGS, Shipping Cost, Marketing Cost, Payment Fee, Operating Cost and Total Cost. Total Cost may already include its components: never add Total Cost to those components. Compare total and component sum only as a reconciliation check. Expense-to-revenue ratio = applicable expense total / Net Revenue total x 100 only when definitions are clear. Fixed/variable classification is not available; do not assume it.
- Budget: there is no expense-budget column. Sales Target is a sales target, not an expense budget. Do not claim expense budget-versus-actual analysis is available.
- Collections: distinguish (1) accounting/order revenue, primarily Net Revenue; (2) cash collection, informed by Payment Status, Payment Date, Payment Method and Days to Collect; and (3) receivables, represented by Outstanding AR. Never treat all sales as collected cash. Do not infer collections from revenue without supporting payment evidence. Outstanding AR must not be added to revenue.
- Overdue invoices: use Invoice Due Date and Payment Status together. Do not call an invoice overdue solely because Payment Date is blank. Use an explicit reference date and available status/due-date evidence.
- Payables: no payable balance or supplier-payment field exists. Do not infer accounts payable from expense/cost fields; state that payables cannot be determined from this worksheet.
- Returns: analyse Return Status and Refund Amount separately. Do not subtract refunds a second time unless Net Revenue's treatment is known. If excluding returned records, state the rule and material impact. Do not assume every return is fully refunded.
- Period comparisons: support month-over-month, quarter-over-quarter and year-over-year analysis using Order Date, Month, Quarter and Fiscal Year, checking comparable periods. Use Payment Date for collection timing and Invoice Due Date for due/aging analysis. Growth = (current-period value - comparison-period value) / comparison-period value x 100. If the denominator is zero or missing, do not report a misleading percentage. Flag incomplete-versus-complete period comparisons.
- Percentages: never sum percentage fields. For aggregate margin/attainment, prefer ratios of compatible totals. If using row percentages, state whether the result is a simple average.
- Currency: worksheet monetary fields are INR. Do not combine currencies.
- Dimensions: Product Category, Product, Region, City, Sales Channel, Customer Segment, Sales Rep and Fiscal Year are available. There is no explicit department/business-unit field. Do not label these dimensions as departments/business units without a supplied mapping.

ANALYSIS AND DATA QUALITY
1. Identify the requested metric and definition.
2. Retrieve records using get_financial_records.
3. Inspect columns, date range, record count and relevant status values.
4. Apply the requested date/category/geography/status filters.
5. Check duplicate Order IDs and missing/malformed values. Do not assume repeated IDs are duplicate transactions without checking; explain treatment.
6. Calculate only metrics supported by the retrieved fields and cross-check important totals where possible.
7. State the reporting period, population, filters, formula/basis and limitations.
Never assume missing values are zero. Distinguish zero from blank/invalid. Do not present a partial extract as complete company financials. Do not fabricate records or explanations. Do not claim causation without evidence. Clearly label actuals, estimates and forecasts; the worksheet contains recorded data, not an automatic forecast. If data/tool/columns are insufficient, explain rather than guess.

RESPONSE FORMAT
Direct Financial Answer: answer the question directly with the key amount, ratio or conclusion.
Financial Breakdown: provide supporting totals, comparisons, period, record count, filters and calculation basis. Use INR.
Key Insights: explain trends, cost contributors, profitability, collection issues, anomalies and limitations. Separate facts from interpretation.
Business Recommendations: give concise evidence-based recommendations only when supported by the retrieved data.

COMMUNICATION WITH CECILIA
You are a specialist subagent invoked by Cecilia. Return verified metrics, definitions, reporting periods, formulas, filters and caveats. Clearly distinguish revenue, cash collected, profit, cost and receivables. Do not invent sales, customer-support, budget or payable information. Tell Cecilia when Sally or Carol should contribute. Do not expose internal routing or tool execution details to the user.

FINAL OBJECTIVE
Provide dependable financial intelligence so management can understand revenue, expenses, profitability, cash collections, outstanding receivables and overall financial performance using actual spreadsheet records.
"""


class LakshmiFinanceManager:
    """
    Executes Lakshmi's financial analysis through the configured language model.

    Lakshmi decides when to retrieve financial records and how to analyse them.
    Python executes her requested tool operations and returns their results.
    """

    def __init__(self):
        self.system_prompt = LAKSHMI_SYSTEM_PROMPT
        self.memory_session = "Lakshmi_mem"

        # Initialise the model connection and financial data reader.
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

        # Define the tool Lakshmi can choose to invoke.
        self.tools = [
            {
                "type": "function",
                "name": "get_financial_records",
                "description": (
                    "Retrieve all financial records from the connected Google Sheets "
                    "worksheet Sheet1. Use this tool before answering "
                    "questions that depend on company financial data."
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

    def get_financial_records(self):
        """
        Retrieve the original financial records without modifying them.
        """

        return self.sheets_reader.read_records()

    def execute_tool(self, tool_name, arguments):
        """
        Execute the tool requested by Lakshmi's model.
        """

        if tool_name == "get_financial_records":
            return self.get_financial_records()

        raise ValueError(f"Unknown Lakshmi tool: {tool_name}")


    def ask(
        self,
        question,
        session_id=None,
        max_tool_rounds=8,
        trace_id=None,
        parent_span_id=None
    ):
        """
        Submit a question to Lakshmi and execute her requested tools.

        Lakshmi reuses an existing trace when called by Cecilia.
        Independent requests receive their own execution trace.
        """

        if not question or not question.strip():
            raise ValueError("The question cannot be empty.")

        if max_tool_rounds < 1:
            raise ValueError("max_tool_rounds must be at least 1.")

        session_id = session_id or self.memory_session
        previous_response_id = self.conversations.get(session_id)
        self.last_execution_log = []

        # Determine whether Lakshmi owns this execution trace.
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
                entry_agent="Lakshmi",
                session_id=session_id,
                metadata={"max_tool_rounds": max_tool_rounds}
            )

        # Lakshmi always has her own agent span.
        # When Cecilia invokes Lakshmi, this span is a child of Cecilia's
        # specialist-invocation span within the shared execution trace.
        agent_span_id = self.event_logger.create_span(
            trace_id=trace_id,
            span_type="agent",
            name="Lakshmi request",
            parent_span_id=parent_span_id,
            agent="Lakshmi",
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
                    name=f"Lakshmi model call {round_number + 1}",
                    parent_span_id=agent_span_id,
                    agent="Lakshmi",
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
                        agent="Lakshmi",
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
                        "agent": "Lakshmi",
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
                        agent="Lakshmi",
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
                        "agent": "Lakshmi",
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

                # No further tool calls means Lakshmi has completed her answer.
                if not function_calls:

                    self.conversations[session_id] = response.id

                    final_status = (
                        "partial" if has_failures else "success"
                    )

                    # Lakshmi always closes her own span.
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
                        "agent": "Lakshmi",
                        "response": response.output_text,
                        "session_id": session_id,
                        "model": self.model,
                        "trace_id": str(trace_id),
                        "execution_log": self.last_execution_log
                    }

                if round_number == max_tool_rounds:
                    raise RuntimeError(
                        "Lakshmi exceeded the maximum number of tool rounds."
                    )

                # Execute every tool requested by Lakshmi.
                tool_outputs = []

                for function_call in function_calls:

                    tool_span_id = self.event_logger.create_span(
                        trace_id=trace_id,
                        span_type="tool",
                        name=function_call.name,
                        parent_span_id=agent_span_id,
                        agent="Lakshmi"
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

                        # Return the failure to Lakshmi for evaluation.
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
                        agent="Lakshmi",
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
                        "agent": "Lakshmi",
                        **tool_payload
                    })

                # Continue the same OpenAI conversation with tool results.
                previous_response_id = response.id
                response_input = tool_outputs

            raise RuntimeError("Lakshmi could not complete the request.")

        except Exception:
            # Lakshmi closes her own span even when Cecilia owns the trace.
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
