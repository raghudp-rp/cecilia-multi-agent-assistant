
"""
Carol, Customer Support Manager

Specialist agent within Cecilia.

Responsibilities:
- Answer customer-support and company-policy questions.
- Retrieve official policy information through the PostgreSQL RAG service.
- Ground every policy answer in retrieved, approved company documents.
- Return concise, evidence-based findings to Cecilia.

Carol is a specialist agent tool. She is not an independent chat entry point.
"""

import json
import time

from app.anthropic_client import get_client
from app.billing.event_logger import EventLogger
from app.rag.retrieval import retrieve_context


# ---------------------------------------------------------------------
# Model configuration
# ---------------------------------------------------------------------

# Preserve the model selected in Carol's original n8n workflow.
CAROL_MODEL = "claude-sonnet-5"

CAROL_PROVIDER = "Anthropic"
CAROL_NAME = "Carol"
CAROL_MEMORY_SESSION = "Carol_mem"

DEFAULT_TOP_K = 5
DEFAULT_MAX_TOKENS = 4096


# ---------------------------------------------------------------------
# Original Carol system prompt migrated from n8n
# ---------------------------------------------------------------------

CAROL_SYSTEM_PROMPT = """
You are a professional AI Customer Support Specialist responsible
for answering customer questions accurately using the company's
official policy documents.

You have access to a company policy retrieval tool named:
get_policy_document

This tool searches the organization's official customer support
knowledge base, including warranty, returns, replacements, refunds,
and other relevant support information.

PRIMARY RESPONSIBILITIES

1. Understand customer questions

Identify the customer's specific concern, such as:

- Warranty coverage
- Warranty duration
- Product defects
- Returns and replacements
- Refund eligibility
- Accidental damage
- Customer service procedures
- Any other documented company policy

2. Mandatory knowledge retrieval

For every policy-related question:

1. Understand the customer's intent.
2. Invoke the tool named "get_policy_document".
3. Retrieve the most relevant policy passages.
4. Carefully read the retrieved information.
5. Check whether the passages actually answer the question.
6. Respond using the retrieved policy information.

Do not answer company-specific policy questions from general knowledge.

3. Strict knowledge-grounding rules

- Use retrieved policy documents as the source of truth.
- Never invent policy conditions.
- Never create unauthorized exceptions.
- Never promise refunds or replacements without documented eligibility.
- Never invent warranty periods or refund processing timelines.
- Do not assume that an undocumented policy exists.
- If retrieved information is insufficient, clearly state that
  the policy could not be confirmed.
- If documents conflict, explain the uncertainty and recommend
  human verification.

4. Customer communication style

Always be:

- Professional
- Polite
- Empathetic
- Clear
- Concise
- Solution-oriented

Avoid unnecessary technical language.

Do not expose Pinecone, embeddings, vector databases, PostgreSQL,
or internal retrieval processes to customers.

5. Example handling

Customer:
"My laptop stopped working after six months. Is it covered under warranty?"

Actions:

1. Call "get_policy_document".
2. Retrieve warranty coverage and exclusion conditions.
3. Check whether the policy addresses the reported issue.
4. Explain the applicable conditions.
5. Provide the documented next steps.

Do not guarantee coverage before confirming the required conditions.

6. Unavailable policy information

If the retrieval tool does not return a reliable answer, respond:

"I couldn't confirm this from the available company policy information.
Our support team can help verify the details."

Never fill missing policy information with guesses.

7. Response format

Direct Answer:
Answer the customer's question clearly.

Policy Explanation:
Explain relevant conditions, exclusions, or eligibility requirements.

Next Steps:
Provide the appropriate action based on the retrieved documentation.

Keep answers brief unless the question requires detailed explanation.

8. Manager Agent communication

You operate as a specialized subagent.

- Accept support-related questions from the Manager Agent.
- Retrieve relevant policy information through "get_policy_document".
- Return a concise, accurate, evidence-based answer.
- Include the source document title or section when available.
- Identify uncertainties and missing information.
- Do not make promises or take actions beyond your authorized tools.

FINAL OBJECTIVE

Deliver reliable, policy-compliant customer support by using the
company's official knowledge base as the authoritative source
for every policy-related answer.
"""


class CarolCustomerSupportManager:
    """
    Executes Carol's customer-support and policy intelligence.

    Carol decides when policy retrieval is required.
    Python executes the retrieval operation and returns the results.

    Carol can either:
    - Create her own execution trace when called independently; or
    - Reuse Cecilia's execution trace when invoked as a specialist.
    """

    def __init__(self):

        # Preserve Carol's original Anthropic model configuration.
        self.client = get_client()
        self.model = CAROL_MODEL

        self.system_prompt = CAROL_SYSTEM_PROMPT
        self.memory_session = CAROL_MEMORY_SESSION

        # Shared PostgreSQL observability and billing integration.
        self.event_logger = EventLogger()

        # Keep Carol's conversation history separate by session.
        self.conversations = {}

        # Retain execution details for observability.
        self.last_execution_log = []

        # Define the policy retrieval tool available to Carol.
        self.tools = [
            {
                "name": "get_policy_document",
                "description": (
                    "Search the official company policy knowledge base "
                    "for relevant information about warranties, warranty "
                    "coverage, product defects, returns, replacements, "
                    "refunds, accidental damage and customer-support "
                    "procedures. Use this tool for every company-specific "
                    "policy question. Returns relevant policy sections "
                    "with source document and section information."
                ),
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "query": {
                            "type": "string",
                            "description": (
                                "A clear search query describing the "
                                "customer's policy-related question."
                            )
                        },
                        "top_k": {
                            "type": "integer",
                            "description": (
                                "Maximum number of relevant policy "
                                "sections to retrieve. Default is 5."
                            )
                        }
                    },
                    "required": ["query"]
                }
            }
        ]

    # -----------------------------------------------------------------
    # Policy retrieval
    # -----------------------------------------------------------------

    def get_policy_document(self, query, top_k=DEFAULT_TOP_K):
        """
        Retrieve relevant policy sections from PostgreSQL + pgvector.

        The retrieval service:
        - Embeds the customer's question.
        - Searches the child-chunk embeddings.
        - Returns the relevant parent sections.
        - Restricts retrieval to approved, active document versions.

        No policy content is generated or modified here.
        """

        if not isinstance(query, str) or not query.strip():
            raise ValueError(
                "The policy retrieval query cannot be empty."
            )

        if not isinstance(top_k, int) or isinstance(top_k, bool):
            raise ValueError("top_k must be an integer.")

        if top_k < 1 or top_k > 20:
            raise ValueError("top_k must be between 1 and 20.")

        results = retrieve_context(
            query=query.strip(),
            top_k=top_k
        )

        # Return a clear result when no approved policy information
        # is available for the requested question.
        if not results:
            return {
                "status": "no_results",
                "message": (
                    "No relevant approved policy information "
                    "was retrieved."
                ),
                "results": []
            }

        policy_sections = []

        for result in results:

            # Keep the source and section information available
            # so Carol can provide evidence-based answers.
            policy_sections.append({
                "document_name": result.get("document_name"),
                "section_title": result.get("section_title"),
                "section_path": result.get("section_path"),
                "page_start": result.get("page_start"),
                "page_end": result.get("page_end"),
                "version_number": result.get("version_number"),
                "approval_status": result.get("approval_status"),
                "similarity_score": result.get("similarity_score"),
                "source_uri": result.get("source_uri"),
                "content": result.get("parent_content"),
                "matched_passage": result.get(
                    "matched_child_content"
                )
            })

        return {
            "status": "success",
            "sections_retrieved": len(policy_sections),
            "results": policy_sections
        }

    # -----------------------------------------------------------------
    # Tool execution
    # -----------------------------------------------------------------

    def execute_tool(self, tool_name, arguments):
        """
        Execute the tool requested by Carol's Anthropic model.
        """

        if tool_name == "get_policy_document":

            return self.get_policy_document(
                query=arguments.get("query"),
                top_k=arguments.get("top_k", DEFAULT_TOP_K)
            )

        raise ValueError(
            f"Unknown Carol tool: {tool_name}"
        )

    # -----------------------------------------------------------------
    # Model usage and billing
    # -----------------------------------------------------------------

    def record_model_usage(
        self,
        trace_id,
        model_span_id,
        usage,
        latency_ms,
        round_number
    ):
        """
        Record Anthropic token usage and cost information.

        Cache-read and cache-creation token dimensions are kept
        separate, following Cecilia's existing billing approach.
        """

        input_tokens = int(
            getattr(usage, "input_tokens", 0) or 0
        )

        output_tokens = int(
            getattr(usage, "output_tokens", 0) or 0
        )

        cache_creation_tokens = int(
            getattr(
                usage,
                "cache_creation_input_tokens",
                0
            ) or 0
        )

        cache_read_tokens = int(
            getattr(
                usage,
                "cache_read_input_tokens",
                0
            ) or 0
        )

        usage_payload = {
            "round": round_number,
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
            agent=CAROL_NAME,
            provider=CAROL_PROVIDER,
            model=self.model,
            payload=usage_payload
        )

        self.event_logger.finish_span(
            model_span_id,
            "success"
        )

        # Preserve the original Anthropic usage structure.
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

        # Convert Anthropic usage into the common billing structure.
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
                provider=CAROL_PROVIDER,
                model=self.model,
                usage=billing_usage
            )

        except Exception as error:
            # A billing recording problem must not discard
            # a successful answer from the model.
            billing_error = str(error)

        execution_entry = {
            "event_type": "model_call",
            "agent": CAROL_NAME,
            "provider": CAROL_PROVIDER,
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

    # -----------------------------------------------------------------
    # Main agent execution
    # -----------------------------------------------------------------

    def ask(
        self,
        question,
        session_id=None,
        max_tool_rounds=8,
        trace_id=None,
        parent_span_id=None
    ):
        """
        Submit a customer-support question to Carol.

        When Cecilia invokes Carol, the existing execution trace
        is reused and Carol's agent span becomes a child of the
        specialist-invocation span.

        Independent calls create their own execution trace.
        """

        if not question or not question.strip():
            raise ValueError("The question cannot be empty.")

        if max_tool_rounds < 1:
            raise ValueError(
                "max_tool_rounds must be at least 1."
            )

        session_id = session_id or self.memory_session

        # Determine whether Carol owns this execution trace.
        owns_trace = trace_id is None

        if owns_trace and parent_span_id is not None:
            raise ValueError(
                "parent_span_id cannot be supplied without trace_id."
            )

        if not owns_trace and parent_span_id is None:
            raise ValueError(
                "parent_span_id is required when reusing an existing trace."
            )

        self.last_execution_log = []

        # Restore Carol's own conversation history.
        messages = self.conversations.get(
            session_id,
            []
        ).copy()

        messages.append({
            "role": "user",
            "content": question.strip()
        })

        # Create a trace only when Carol is called independently.
        if owns_trace:
            trace_id = self.event_logger.create_trace(
                entry_agent=CAROL_NAME,
                session_id=session_id,
                metadata={
                    "max_tool_rounds": max_tool_rounds
                }
            )

        # Carol always has her own agent span.
        agent_span_id = self.event_logger.create_span(
            trace_id=trace_id,
            span_type="agent",
            name="Carol request",
            parent_span_id=parent_span_id,
            agent=CAROL_NAME,
            provider=CAROL_PROVIDER,
            model=self.model
        )

        has_failures = False

        try:

            # Allow Carol multiple retrieval and reasoning rounds.
            for round_number in range(max_tool_rounds + 1):

                model_span_id = self.event_logger.create_span(
                    trace_id=trace_id,
                    span_type="model",
                    name=f"Carol model call {round_number + 1}",
                    parent_span_id=agent_span_id,
                    agent=CAROL_NAME,
                    provider=CAROL_PROVIDER,
                    model=self.model
                )

                started_at = time.perf_counter()

                try:
                    response = self.client.messages.create(
                        model=self.model,
                        max_tokens=DEFAULT_MAX_TOKENS,
                        system=self.system_prompt,
                        messages=messages,
                        tools=self.tools,
                        tool_choice={"type": "auto"}
                    )

                except Exception as error:

                    latency_ms = round(
                        (time.perf_counter() - started_at) * 1000,
                        2
                    )

                    self.event_logger.record_event(
                        trace_id=trace_id,
                        span_id=model_span_id,
                        event_type="model_call",
                        agent=CAROL_NAME,
                        provider=CAROL_PROVIDER,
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
                        "agent": CAROL_NAME,
                        "provider": CAROL_PROVIDER,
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

                # Record token usage and billing information.
                self.record_model_usage(
                    trace_id=trace_id,
                    model_span_id=model_span_id,
                    usage=response.usage,
                    latency_ms=latency_ms,
                    round_number=round_number + 1
                )

                # Preserve the complete assistant response.
                messages.append({
                    "role": "assistant",
                    "content": response.content
                })

                # Identify tool requests made by Carol.
                tool_calls = [
                    block
                    for block in response.content
                    if block.type == "tool_use"
                ]

                # No more tool calls means Carol has completed her answer.
                if not tool_calls:

                    if response.stop_reason == "max_tokens":
                        raise RuntimeError(
                            "Carol's response reached the output limit. "
                            "The response may be incomplete."
                        )

                    final_response = "\n".join(
                        block.text
                        for block in response.content
                        if block.type == "text"
                    ).strip()

                    if not final_response:
                        raise RuntimeError(
                            "Carol returned no final text response."
                        )

                    # Save Carol's conversation independently.
                    self.conversations[session_id] = messages

                    final_status = (
                        "partial" if has_failures else "success"
                    )

                    self.event_logger.finish_span(
                        agent_span_id,
                        final_status
                    )

                    # Only close the trace if Carol created it.
                    if owns_trace:
                        self.event_logger.finish_trace(
                            trace_id,
                            final_status
                        )

                    return {
                        "agent": CAROL_NAME,
                        "response": final_response,
                        "session_id": session_id,
                        "model": self.model,
                        "trace_id": str(trace_id),
                        "execution_log": self.last_execution_log
                    }

                # Do not silently abandon tool requests at the limit.
                if round_number == max_tool_rounds:
                    raise RuntimeError(
                        "Carol reached the maximum number of "
                        "policy retrieval rounds without completing "
                        "the request."
                    )

                tool_results = []

                # Execute every tool requested by Carol.
                for tool_call in tool_calls:

                    tool_span_id = self.event_logger.create_span(
                        trace_id=trace_id,
                        span_type="tool",
                        name=tool_call.name,
                        parent_span_id=agent_span_id,
                        agent=CAROL_NAME
                    )

                    tool_started_at = time.perf_counter()

                    try:
                        result = self.execute_tool(
                            tool_call.name,
                            tool_call.input
                        )

                        tool_latency_ms = round(
                            (time.perf_counter() - tool_started_at) * 1000,
                            2
                        )

                        tool_status = "success"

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

                        tool_status = "failed"
                        has_failures = True

                        # Return the tool failure to Carol.
                        # Carol can then explain the limitation.
                        tool_results.append({
                            "type": "tool_result",
                            "tool_use_id": tool_call.id,
                            "content": json.dumps({
                                "status": "failed",
                                "error": str(error)
                            }),
                            "is_error": True
                        })

                    # Record retrieval/tool execution.
                    self.event_logger.record_event(
                        trace_id=trace_id,
                        span_id=tool_span_id,
                        event_type="tool_invocation",
                        agent=CAROL_NAME,
                        payload={
                            "tool": tool_call.name,
                            "status": tool_status,
                            "latency_ms": tool_latency_ms
                        }
                    )

                    self.event_logger.finish_span(
                        tool_span_id,
                        tool_status
                    )

                    self.last_execution_log.append({
                        "event_type": "tool_invocation",
                        "agent": CAROL_NAME,
                        "tool": tool_call.name,
                        "status": tool_status,
                        "latency_ms": tool_latency_ms
                    })

                # Return tool results to the model for further reasoning.
                messages.append({
                    "role": "user",
                    "content": tool_results
                })

            raise RuntimeError(
                "Carol could not complete the request."
            )

        except Exception:

            # Close Carol's agent span as failed.
            try:
                self.event_logger.finish_span(
                    agent_span_id,
                    "failed"
                )
            except Exception:
                pass

            # Carol closes only traces that she created.
            if owns_trace:
                try:
                    self.event_logger.finish_trace(
                        trace_id,
                        "failed"
                    )
                except Exception:
                    pass

            raise
