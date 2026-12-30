"""Functional tests for PricingRepository against the local PostgreSQL DB.

The test creates uniquely named temporary pricing records and removes them
when finished. For the used-pricing protection check, it temporarily adds a
model_usage projection for an existing model_call event, then removes that
projection. It never updates or deletes the authoritative event ledger.

Run from the project root:
python test_pricing_repository_functional.py
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

import psycopg
from psycopg.types.json import Jsonb

from app.billing.db import get_connection
from app.billing.pricing_repository import PricingRepository


repository = PricingRepository()

# Unique identifiers keep this test isolated from real provider/model pricing.
test_tag = uuid4().hex
provider = f"TEST_PROVIDER_{test_tag}"
model = f"TEST_MODEL_{test_tag}"
pricing_version = "functional-test-v1"

now = datetime.now(timezone.utc)
effective_from = now - timedelta(minutes=5)
effective_to = now + timedelta(days=30)
pricing_id = None
temporary_usage_event_id = None

checks_passed = []


def check(condition, message):
    """Fail immediately when an expected repository behaviour is absent."""
    if not condition:
        raise AssertionError(message)
    checks_passed.append(message)
    print(f"PASS: {message}")


def find_unused_model_call_event():
    """Find an existing model-call event that has no usage projection."""
    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT event.event_id
                FROM interaction_events AS event
                LEFT JOIN model_usage AS usage
                    ON usage.event_id = event.event_id
                WHERE event.event_type = 'model_call'
                  AND usage.event_id IS NULL
                ORDER BY event.recorded_at DESC
                LIMIT 1
                """
            )
            row = cursor.fetchone()
    return row[0] if row else None


def create_temporary_usage_projection(event_id, test_pricing_id):
    """Temporarily reference a test price from an existing model-call event."""
    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO model_usage (
                    event_id, pricing_id, provider, model,
                    input_tokens, output_tokens, cached_input_tokens,
                    reasoning_tokens, total_tokens, raw_usage,
                    calculation_status, cache_creation_input_tokens,
                    cache_read_input_tokens
                )
                VALUES (
                    %s, %s, %s, %s,
                    0, 0, 0, 0, 0, %s, 'pending', 0, 0
                )
                """,
                (
                    event_id,
                    test_pricing_id,
                    provider,
                    model,
                    Jsonb({"functional_test": True}),
                ),
            )


try:
    print("\n=== PricingRepository functional tests ===")
    print(f"Temporary provider: {provider}")
    print(f"Temporary model: {model}")

    # 1. Insert a temporary pricing version with all six v1.2 optional rate tiers.
    expected_optional_rates = {
        "cache_creation_1h_cost_per_million": Decimal("2.100000000000"),
        "long_context_input_cost_per_million": Decimal("2.500000000000"),
        "long_context_output_cost_per_million": Decimal("8.500000000000"),
        "long_context_cached_input_cost_per_million": Decimal("0.600000000000"),
        "long_context_cache_creation_cost_per_million": Decimal("3.200000000000"),
        "long_context_cache_creation_1h_cost_per_million": Decimal("4.200000000000"),
    }

    pricing_id = repository.add_pricing(
        provider=provider,
        model=model,
        pricing_version=pricing_version,
        input_cost_per_million=Decimal("1.250000000000"),
        output_cost_per_million=Decimal("4.500000000000"),
        cached_input_cost_per_million=Decimal("0.300000000000"),
        cache_creation_cost_per_million=Decimal("1.600000000000"),
        effective_from=effective_from,
        effective_to=effective_to,
        currency="usd",
        source_url="https://example.invalid/functional-test",
        pricing_metadata={"purpose": "automated functional test", "tag": test_tag},
        **expected_optional_rates,
    )
    check(pricing_id is not None, "temporary pricing version inserted")

    # 2. Retrieve the version and verify values, Decimal precision and metadata.
    retrieved = repository.get_pricing(provider, model, at_time=now)
    check(retrieved is not None, "effective pricing version retrieved")
    check(retrieved["pricing_id"] == pricing_id, "retrieved pricing ID matches")
    check(retrieved["currency"] == "USD", "currency is normalised to uppercase")
    check(
        retrieved["input_cost_per_million"] == Decimal("1.250000000000"),
        "input rate retains Decimal precision",
    )
    check(
        retrieved["cache_creation_cost_per_million"] == Decimal("1.600000000000"),
        "cache-creation rate is persisted separately",
    )
    check(
        retrieved["pricing_metadata"].get("tag") == test_tag,
        "pricing metadata is persisted and retrieved",
    )

    # Verify each new v1.2 field was persisted and returned as a Decimal.
    for field_name, expected_value in expected_optional_rates.items():
        check(
            retrieved[field_name] == expected_value,
            f"{field_name} is persisted and retains Decimal precision",
        )

    # 3. Verify pricing history contains the new version and optional rate tiers.
    history = repository.get_pricing_history(provider, model)
    check(
        len(history) == 1 and history[0]["pricing_id"] == pricing_id,
        "pricing history returns the inserted version",
    )
    for field_name, expected_value in expected_optional_rates.items():
        check(
            history[0][field_name] == expected_value,
            f"pricing history returns {field_name} correctly",
        )

    # 4. Correct an unused record, including one of the new v1.2 fields.
    corrected_long_context_rate = Decimal("2.750000000000")
    repository.update_unused_pricing(
        pricing_id,
        input_cost_per_million=Decimal("1.350000000000"),
        long_context_input_cost_per_million=corrected_long_context_rate,
        pricing_metadata={
            "purpose": "automated functional test",
            "tag": test_tag,
            "corrected": True,
        },
    )
    corrected = repository.get_pricing(provider, model, at_time=now)
    check(
        corrected["input_cost_per_million"] == Decimal("1.350000000000"),
        "unused pricing record can be corrected",
    )
    check(
        corrected["long_context_input_cost_per_million"]
        == corrected_long_context_rate,
        "new v1.2 pricing field can be corrected",
    )
    check(
        corrected["pricing_metadata"].get("corrected") is True,
        "pricing metadata correction is persisted",
    )

    # 5. Confirm PostgreSQL rejects an overlapping effective period.
    overlap_rejected = False
    try:
        repository.add_pricing(
            provider=provider,
            model=model,
            pricing_version="functional-test-overlap",
            input_cost_per_million=Decimal("2"),
            output_cost_per_million=Decimal("5"),
            effective_from=now - timedelta(days=1),
            effective_to=now + timedelta(days=1),
        )
    except psycopg.Error as exc:
        overlap_rejected = True
        print(f"Expected overlap rejection: {exc.sqlstate or type(exc).__name__}")
    check(overlap_rejected, "overlapping pricing period is rejected by PostgreSQL")

    # 6. Test protection of pricing already referenced by model_usage.
    temporary_usage_event_id = find_unused_model_call_event()
    if temporary_usage_event_id is None:
        print(
            "SKIP: no unused model_call event exists; "
            "used-pricing protection cannot be tested without adding an "
            "append-only event-ledger row."
        )
    else:
        create_temporary_usage_projection(temporary_usage_event_id, pricing_id)
        protection_rejected = False
        try:
            repository.update_unused_pricing(
                pricing_id,
                input_cost_per_million=Decimal("9.990000000000"),
            )
        except ValueError as exc:
            protection_rejected = "already referenced by model_usage" in str(exc)
            print(f"Expected used-pricing protection: {exc}")
        check(
            protection_rejected,
            "pricing referenced by model_usage cannot be modified",
        )

finally:
    # Remove only the temporary projection and pricing record created here.
    # The authoritative interaction event is deliberately left untouched.
    with get_connection() as connection:
        with connection.cursor() as cursor:
            if temporary_usage_event_id is not None:
                cursor.execute(
                    "DELETE FROM model_usage WHERE event_id = %s",
                    (temporary_usage_event_id,),
                )
            if pricing_id is not None:
                cursor.execute(
                    "DELETE FROM model_pricing WHERE pricing_id = %s",
                    (pricing_id,),
                )

    print("\n=== Cleanup complete ===")
    print("Temporary model_usage projection removed, if created.")
    print("Temporary model_pricing record removed, if created.")
    print("No interaction_events rows were modified or deleted.")

print(f"\nFunctional checks passed: {len(checks_passed)}")
print("SUCCESS: PricingRepository functional test completed.")
