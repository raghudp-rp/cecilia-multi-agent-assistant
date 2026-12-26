
from app.billing.db import get_connection

try:
    # Open a connection through the shared billing module.
    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT current_database(), current_user;"
            )
            database, user = cursor.fetchone()

        print("Billing database connection successful!")
        print(f"Database: {database}")
        print(f"User: {user}")

except Exception as error:
    print(f"Billing database connection failed: {error}")
