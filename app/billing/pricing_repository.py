"""Versioned, provider-aware model pricing repository for Cecilia agents.

All rates are stored per million tokens. Decimal is used throughout so
accounting does not inherit binary floating-point rounding errors.
"""

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from uuid import uuid4

from psycopg.types.json import Jsonb

from app.billing.db import get_connection


class PricingRepository:
    """Create, retrieve and safely maintain immutable pricing versions."""

    _RATE_FIELDS = {
        "input_cost_per_million",
        "output_cost_per_million",
        "cached_input_cost_per_million",
        "cache_creation_cost_per_million",
        "cache_creation_1h_cost_per_million",
        "long_context_input_cost_per_million",
        "long_context_output_cost_per_million",
        "long_context_cached_input_cost_per_million",
        "long_context_cache_creation_cost_per_million",
        "long_context_cache_creation_1h_cost_per_million",
    }
    _OPTIONAL_RATE_FIELDS = _RATE_FIELDS - {
        "input_cost_per_million", "output_cost_per_million"
    }
    _UPDATE_FIELDS = _RATE_FIELDS | {
        "currency", "effective_from", "effective_to", "source_url",
        "pricing_metadata",
    }
    _SELECT_COLUMNS = (
        "pricing_id, provider, model, pricing_version, currency, "
        "input_cost_per_million, output_cost_per_million, "
        "cached_input_cost_per_million, cache_creation_cost_per_million, "
        "effective_from, effective_to, source_url, created_at, "
        "pricing_metadata, cache_creation_1h_cost_per_million, "
        "long_context_input_cost_per_million, "
        "long_context_output_cost_per_million, "
        "long_context_cached_input_cost_per_million, "
        "long_context_cache_creation_cost_per_million, "
        "long_context_cache_creation_1h_cost_per_million"
    )

    @staticmethod
    def _validate_text(value, field_name):
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{field_name} must be a non-empty string.")
        return value.strip()

    @staticmethod
    def _validate_timestamp(value, field_name, optional=False):
        if value is None and optional:
            return None
        if not isinstance(value, datetime):
            raise ValueError(f"{field_name} must be a datetime value.")
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError(f"{field_name} must include a timezone.")
        return value

    @classmethod
    def _validate_period(cls, effective_from, effective_to):
        start = cls._validate_timestamp(effective_from, "effective_from")
        end = cls._validate_timestamp(effective_to, "effective_to", True)
        if end is not None and end <= start:
            raise ValueError("effective_to must be later than effective_from.")
        return start, end

    @staticmethod
    def _to_decimal(value, field_name, optional=False):
        if value is None and optional:
            return None
        try:
            amount = Decimal(str(value))
        except (InvalidOperation, TypeError, ValueError):
            raise ValueError(f"{field_name} must be a valid number.") from None
        if not amount.is_finite() or amount < 0:
            raise ValueError(f"{field_name} must be finite and non-negative.")
        return amount

    @classmethod
    def _validate_rates(cls, values):
        return {
            field: cls._to_decimal(
                values.get(field), field, field in cls._OPTIONAL_RATE_FIELDS
            )
            for field in cls._RATE_FIELDS
        }

    @staticmethod
    def _validate_metadata(metadata):
        if metadata is None:
            return {}
        if not isinstance(metadata, dict):
            raise ValueError("pricing_metadata must be a dictionary.")
        return metadata

    @classmethod
    def _row_to_dict(cls, row):
        return dict(zip(cls._SELECT_COLUMNS.split(", "), row))

    def add_pricing(
        self, provider, model, pricing_version, input_cost_per_million,
        output_cost_per_million, effective_from, currency="USD",
        cached_input_cost_per_million=None,
        cache_creation_cost_per_million=None, effective_to=None,
        source_url=None, pricing_metadata=None,
        cache_creation_1h_cost_per_million=None,
        long_context_input_cost_per_million=None,
        long_context_output_cost_per_million=None,
        long_context_cached_input_cost_per_million=None,
        long_context_cache_creation_cost_per_million=None,
        long_context_cache_creation_1h_cost_per_million=None,
    ):
        """Insert a new pricing version, retaining all optional rate tiers."""
        provider = self._validate_text(provider, "provider")
        model = self._validate_text(model, "model")
        pricing_version = self._validate_text(pricing_version, "pricing_version")
        currency = self._validate_text(currency, "currency").upper()
        start, end = self._validate_period(effective_from, effective_to)
        source_url = (
            self._validate_text(source_url, "source_url")
            if source_url is not None else None
        )
        rate_values = {
            "input_cost_per_million": input_cost_per_million,
            "output_cost_per_million": output_cost_per_million,
            "cached_input_cost_per_million": cached_input_cost_per_million,
            "cache_creation_cost_per_million": cache_creation_cost_per_million,
            "cache_creation_1h_cost_per_million": cache_creation_1h_cost_per_million,
            "long_context_input_cost_per_million": long_context_input_cost_per_million,
            "long_context_output_cost_per_million": long_context_output_cost_per_million,
            "long_context_cached_input_cost_per_million": long_context_cached_input_cost_per_million,
            "long_context_cache_creation_cost_per_million": long_context_cache_creation_cost_per_million,
            "long_context_cache_creation_1h_cost_per_million": long_context_cache_creation_1h_cost_per_million,
        }
        rates = self._validate_rates(rate_values)
        metadata = self._validate_metadata(pricing_metadata)
        pricing_id = uuid4()
        fields = [
            "pricing_id", "provider", "model", "pricing_version", "currency",
            *sorted(self._RATE_FIELDS), "effective_from", "effective_to",
            "source_url", "pricing_metadata",
        ]
        values = [
            pricing_id, provider, model, pricing_version, currency,
            *(rates[name] for name in sorted(self._RATE_FIELDS)),
            start, end, source_url, Jsonb(metadata),
        ]
        placeholders = ", ".join(["%s"] * len(fields))
        with get_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    f"INSERT INTO model_pricing ({', '.join(fields)}) "
                    f"VALUES ({placeholders}) RETURNING pricing_id",
                    values,
                )
                return cursor.fetchone()[0]

    def update_unused_pricing(self, pricing_id, **updates):
        """Update only unused records; used prices must be superseded."""
        if not updates:
            raise ValueError("At least one pricing field must be supplied.")
        unknown = set(updates) - self._UPDATE_FIELDS
        if unknown:
            raise ValueError("Unsupported pricing update field(s): " + ", ".join(sorted(unknown)))
        if "currency" in updates:
            updates["currency"] = self._validate_text(updates["currency"], "currency").upper()
        if "source_url" in updates and updates["source_url"] is not None:
            updates["source_url"] = self._validate_text(updates["source_url"], "source_url")
        if "pricing_metadata" in updates:
            updates["pricing_metadata"] = Jsonb(self._validate_metadata(updates["pricing_metadata"]))
        for field in self._RATE_FIELDS.intersection(updates):
            updates[field] = self._to_decimal(updates[field], field, field in self._OPTIONAL_RATE_FIELDS)

        with get_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT provider, model, pricing_version, effective_from, effective_to "
                    "FROM model_pricing WHERE pricing_id = %s FOR UPDATE", (pricing_id,)
                )
                current = cursor.fetchone()
                if current is None:
                    raise ValueError(f"Pricing record not found: {pricing_id}")
                cursor.execute("SELECT 1 FROM model_usage WHERE pricing_id = %s LIMIT 1", (pricing_id,))
                if cursor.fetchone() is not None:
                    raise ValueError(
                        "This pricing record is already referenced by model_usage. "
                        "Create a new pricing version instead of modifying it."
                    )
                merged_start = updates.get("effective_from", current[3])
                merged_end = updates.get("effective_to", current[4])
                self._validate_period(merged_start, merged_end)
                assignments = [f"{field} = %s" for field in updates]
                params = list(updates.values()) + [pricing_id]
                cursor.execute(
                    f"UPDATE model_pricing SET {', '.join(assignments)} "
                    "WHERE pricing_id = %s RETURNING pricing_id", params
                )
                return cursor.fetchone()[0]

    def get_pricing(self, provider, model, at_time=None):
        provider = self._validate_text(provider, "provider")
        model = self._validate_text(model, "model")
        at_time = at_time or datetime.now(timezone.utc)
        self._validate_timestamp(at_time, "at_time")
        with get_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    f"SELECT {self._SELECT_COLUMNS} FROM model_pricing "
                    "WHERE provider = %s AND model = %s AND effective_from <= %s "
                    "AND (effective_to IS NULL OR effective_to > %s) "
                    "ORDER BY effective_from DESC LIMIT 2",
                    (provider, model, at_time, at_time),
                )
                rows = cursor.fetchall()
        if len(rows) > 1:
            raise RuntimeError(
                f"Overlapping pricing records detected for provider={provider!r}, model={model!r}."
            )
        return self._row_to_dict(rows[0]) if rows else None

    def get_pricing_history(self, provider, model):
        provider = self._validate_text(provider, "provider")
        model = self._validate_text(model, "model")
        with get_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    f"SELECT {self._SELECT_COLUMNS} FROM model_pricing "
                    "WHERE provider = %s AND model = %s "
                    "ORDER BY effective_from DESC, created_at DESC",
                    (provider, model),
                )
                rows = cursor.fetchall()
        return [self._row_to_dict(row) for row in rows]
