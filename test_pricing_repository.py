
"""
Read-only test for the shared pricing repository.
"""

from app.billing.pricing_repository import PricingRepository

repository = PricingRepository()

# Check whether any pricing records currently exist.
with __import__("app.billing.db", fromlist=["get_connection"]).get_connection() as connection:
    with connection.cursor() as cursor:
        cursor.execute("SELECT COUNT(*) FROM model_pricing;")
        count = cursor.fetchone()[0]

print(f"Existing pricing records: {count}")

# Retrieve pricing history for a model.
# This is a read-only check. No records are inserted or changed.
history = repository.get_pricing_history(
    provider="OpenAI",
    model="gpt-6-luna",
)

print(f"Pricing history records: {len(history)}")
print(history)
