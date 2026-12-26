
"""
Shared event logger for Cecilia and all specialist agents.

Responsibilities:
- Create execution traces and spans.
- Record every execution event in PostgreSQL.
- Allocate sequential event numbers safely.
- Prevent duplicate event submissions through idempotency keys.
"""

from datetime import datetime, timezone
from uuid import UUID, uuid4

from psycopg.types.json import Jsonb

from app.billing.db import get_connection
from app.billing.pricing_repository import PricingRepository


class EventLogger:
    """Central event logging interface shared by all agents."""

    def create_trace(self, entry_agent, session_id=None, metadata=None):
        """Create a new trace for one user interaction."""

        trace_id = uuid4()

        with get_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO execution_traces (
                        trace_id,
                        session_id,
                        entry_agent,
                        metadata
                    )
                    VALUES (%s, %s, %s, %s)
                    """,
                    (
                        trace_id,
                        session_id,
                        entry_agent,
                        Jsonb(metadata or {}),
                    ),
                )

        return trace_id

    def create_span(
        self,
        trace_id,
        span_type,
        name,
        parent_span_id=None,
        agent=None,
        provider=None,
        model=None,
        attributes=None,
    ):
        """Create a span representing an agent, model or tool activity."""

        span_id = uuid4()

        with get_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO execution_spans (
                        span_id,
                        trace_id,
                        parent_span_id,
                        span_type,
                        name,
                        agent,
                        provider,
                        model,
                        attributes
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        span_id,
                        trace_id,
                        parent_span_id,
                        span_type,
                        name,
                        agent,
                        provider,
                        model,
                        Jsonb(attributes or {}),
                    ),
                )

        return span_id

    def record_event(
        self,
        trace_id,
        event_type,
        span_id=None,
        agent=None,
        provider=None,
        model=None,
        payload=None,
        idempotency_key=None,
        occurred_at=None,
    ):
        """
        Persist one event and assign its sequence number.

        PostgreSQL locks the trace row while allocating the number.
        Repeated idempotency keys return the original event.
        """

        event_id = uuid4()
        occurred_at = occurred_at or datetime.now(timezone.utc)

        with get_connection() as connection:
            with connection.cursor() as cursor:

                # Lock this trace to serialise concurrent event writes.
                cursor.execute(
                    """
                    SELECT trace_id
                    FROM execution_traces
                    WHERE trace_id = %s
                    FOR UPDATE
                    """,
                    (trace_id,),
                )

                if cursor.fetchone() is None:
                    raise ValueError(
                        f"Execution trace not found: {trace_id}"
                    )

                # Check whether this event was already submitted.
                if idempotency_key is not None:
                    cursor.execute(
                        """
                        SELECT event_id, sequence_number
                        FROM interaction_events
                        WHERE trace_id = %s
                          AND idempotency_key = %s
                        """,
                        (trace_id, idempotency_key),
                    )

                    existing_event = cursor.fetchone()

                    if existing_event:
                        return {
                            "event_id": existing_event[0],
                            "sequence_number": existing_event[1],
                            "duplicate": True,
                        }

                # Allocate the next sequence number atomically.
                cursor.execute(
                    """
                    UPDATE execution_traces
                    SET next_sequence_number =
                        next_sequence_number + 1
                    WHERE trace_id = %s
                    RETURNING next_sequence_number - 1
                    """,
                    (trace_id,),
                )

                sequence_number = cursor.fetchone()[0]

                # Persist the authoritative event.
                cursor.execute(
                    """
                    INSERT INTO interaction_events (
                        event_id,
                        trace_id,
                        span_id,
                        sequence_number,
                        event_type,
                        occurred_at,
                        agent,
                        provider,
                        model,
                        idempotency_key,
                        payload
                    )
                    VALUES (
                        %s, %s, %s, %s, %s, %s,
                        %s, %s, %s, %s, %s
                    )
                    """,
                    (
                        event_id,
                        trace_id,
                        span_id,
                        sequence_number,
                        event_type,
                        occurred_at,
                        agent,
                        provider,
                        model,
                        idempotency_key,
                        Jsonb(payload or {}),
                    ),
                )

        return {
            "event_id": event_id,
            "sequence_number": sequence_number,
            "duplicate": False,
        }

    def record_model_usage(self, event_id, provider, model, usage):
        """Persist token usage and calculate provider-aware cost.

        Anthropic reports ordinary input, cache reads and cache writes as
        separate token buckets. Its cache_creation object further separates
        five-minute and one-hour writes. The complete response is retained in
        raw_usage so future pricing rules can be audited or recalculated.
        """
        from decimal import Decimal

        def read_value(source, key, default=0):
            if isinstance(source, dict):
                return source.get(key, default)
            return getattr(source, key, default)

        # Preserve the exact payload supplied by the provider adapter.
        if hasattr(usage, "model_dump"):
            raw_usage = usage.model_dump(mode="json")
        elif isinstance(usage, dict):
            raw_usage = dict(usage)
        else:
            raw_usage = {}

        input_tokens = int(read_value(usage, "input_tokens", 0) or 0)
        output_tokens = int(read_value(usage, "output_tokens", 0) or 0)
        input_details = read_value(usage, "input_tokens_details", {}) or {}
        output_details = read_value(usage, "output_tokens_details", {}) or {}
        cached_input_tokens = int(read_value(input_details, "cached_tokens", 0) or 0)
        reasoning_tokens = int(read_value(output_details, "reasoning_tokens", 0) or 0)

        # Cecilia wraps Anthropic's original usage object in provider_usage.
        # Sally/OpenAI usage can be read directly from the top-level payload.
        provider_usage = raw_usage.get("provider_usage", raw_usage)
        if not isinstance(provider_usage, dict):
            provider_usage = {}
        anthropic_cache = provider_usage.get("cache_creation", {}) or {}
        if not isinstance(anthropic_cache, dict):
            anthropic_cache = {}

        cache_creation_total = int(
            read_value(usage, "cache_creation_input_tokens", 0)
            or provider_usage.get("cache_creation_input_tokens", 0) or 0
        )
        cache_read_tokens = int(
            provider_usage.get("cache_read_input_tokens", cached_input_tokens)
            or cached_input_tokens or 0
        )
        cache_write_5m = int(
            anthropic_cache.get("ephemeral_5m_input_tokens", 0) or 0
        )
        cache_write_1h = int(
            anthropic_cache.get("ephemeral_1h_input_tokens", 0) or 0
        )

        # When a provider exposes the total but not the TTL split, retain the
        # total. Do not guess which TTL was used; pricing remains unavailable
        # if the corresponding rate cannot be determined.
        if cache_write_5m + cache_write_1h > cache_creation_total:
            raise ValueError("Anthropic cache TTL token breakdown exceeds total cache writes.")
        cache_write_unclassified = (
            provider.lower() == "anthropic"
            and cache_creation_total > 0
            and cache_write_5m + cache_write_1h == 0
        )

        total_tokens = int(
            read_value(usage, "total_tokens", input_tokens + output_tokens) or 0
        )
        all_counts = (
            input_tokens, output_tokens, total_tokens, cached_input_tokens,
            reasoning_tokens, cache_creation_total, cache_read_tokens,
            cache_write_5m, cache_write_1h,
        )
        if min(all_counts) < 0:
            raise ValueError("Provider usage token counts cannot be negative.")
        if cached_input_tokens > input_tokens:
            raise ValueError("Cached input tokens cannot exceed total input tokens.")
        if cache_write_5m + cache_write_1h > cache_creation_total:
            raise ValueError("Cache write token counts cannot exceed total cache creation tokens.")

        pricing = PricingRepository().get_pricing(provider, model)
        pricing_id = None
        calculated_cost = None
        cost_currency = None
        calculation_status = "pricing_unavailable"

        if pricing is not None:
            pricing_id = pricing["pricing_id"]
            cost_currency = pricing["currency"]

            # The prompt length includes uncached input, cache reads and cache
            # writes. Anthropic's long-context tier applies to the request's
            # complete input context, not just the uncached input_tokens field.
            regular_input_tokens = input_tokens - cached_input_tokens
            context_tokens = regular_input_tokens + cached_input_tokens + cache_creation_total
            metadata = pricing.get("pricing_metadata") or {}
            threshold = int(metadata.get("long_context_threshold_tokens", 100000))
            use_long_context = (
                provider.lower() == "anthropic"
                and context_tokens > threshold
                and pricing.get("long_context_input_cost_per_million") is not None
                and pricing.get("long_context_output_cost_per_million") is not None
            )
            prefix = "long_context_" if use_long_context else ""
            input_rate = pricing.get(prefix + "input_cost_per_million")
            output_rate = pricing.get(prefix + "output_cost_per_million")
            cached_rate = pricing.get(prefix + "cached_input_cost_per_million")
            if cached_rate is None:
                cached_rate = input_rate

            write_5m_rate = pricing.get(
                prefix + "cache_creation_cost_per_million"
            )
            write_1h_rate = pricing.get(
                prefix + "cache_creation_1h_cost_per_million"
            )

            required_rates_available = (
                input_rate is not None
                and output_rate is not None
                and (cached_input_tokens == 0 or cached_rate is not None)
                and (cache_write_5m == 0 or write_5m_rate is not None)
                and (cache_write_1h == 0 or write_1h_rate is not None)
                and not cache_write_unclassified
            )
            if required_rates_available:
                million = Decimal("1000000")
                calculated_cost = (
                    Decimal(regular_input_tokens) * input_rate
                    + Decimal(cached_input_tokens) * cached_rate
                    + Decimal(output_tokens) * output_rate
                    + Decimal(cache_write_5m) * (write_5m_rate or Decimal("0"))
                    + Decimal(cache_write_1h) * (write_1h_rate or Decimal("0"))
                ) / million
                calculation_status = "calculated"

        with get_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO model_usage (
                        event_id, pricing_id, provider, model,
                        input_tokens, output_tokens, cached_input_tokens,
                        reasoning_tokens, total_tokens, raw_usage,
                        calculated_cost, cost_currency, calculation_status,
                        cache_creation_input_tokens, cache_read_input_tokens
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s,
                            %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        event_id, pricing_id, provider, model,
                        input_tokens, output_tokens, cached_input_tokens,
                        reasoning_tokens, total_tokens, Jsonb(raw_usage),
                        calculated_cost, cost_currency, calculation_status,
                        cache_creation_total, cache_read_tokens,
                    ),
                )

        return {
            "event_id": event_id,
            "pricing_id": pricing_id,
            "calculated_cost": calculated_cost,
            "cost_currency": cost_currency,
            "calculation_status": calculation_status,
            "context_tokens": (
                input_tokens - cached_input_tokens + cached_input_tokens
                + cache_creation_total
            ),
            "long_context_pricing": bool(
                pricing is not None and provider.lower() == "anthropic"
                and context_tokens > int(
                    (pricing.get("pricing_metadata") or {}).get(
                        "long_context_threshold_tokens", 100000
                    )
                )
            ) if pricing is not None else False,
            "cache_creation_5m_tokens": cache_write_5m,
            "cache_creation_1h_tokens": cache_write_1h,
            "cache_creation_ttl_breakdown_available": not cache_write_unclassified,
        }

    def record_tool_invocation(
        self,
        event_id,
        tool_name,
        status,
        latency_ms=None,
        records_returned=None,
        arguments=None,
        result_metadata=None,
    ):
        """Persist tool execution details separately from model token costs."""

        with get_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO tool_invocations (
                        event_id,
                        tool_name,
                        status,
                        latency_ms,
                        records_returned,
                        arguments,
                        result_metadata
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        event_id,
                        tool_name,
                        status,
                        latency_ms,
                        records_returned,
                        Jsonb(arguments or {}),
                        Jsonb(result_metadata or {}),
                    ),
                )

    def finish_span(self, span_id, status):
        """Mark an execution span as completed."""

        self._validate_status(status)

        with get_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    UPDATE execution_spans
                    SET status = %s,
                        ended_at = NOW()
                    WHERE span_id = %s
                    RETURNING span_id
                    """,
                    (status, span_id),
                )

                if cursor.fetchone() is None:
                    raise ValueError(
                        f"Execution span not found: {span_id}"
                    )

    def finish_trace(self, trace_id, status):
        """Mark a complete user interaction as finished."""

        self._validate_status(status)

        with get_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    UPDATE execution_traces
                    SET status = %s,
                        ended_at = NOW()
                    WHERE trace_id = %s
                    RETURNING trace_id
                    """,
                    (status, trace_id),
                )

                if cursor.fetchone() is None:
                    raise ValueError(
                        f"Execution trace not found: {trace_id}"
                    )

    @staticmethod
    def _validate_status(status):
        """Validate execution status against database constraints."""

        allowed_statuses = {
            "running",
            "success",
            "failed",
            "partial",
            "cancelled",
        }

        if status not in allowed_statuses:
            raise ValueError(
                f"Invalid execution status: {status}"
            )
