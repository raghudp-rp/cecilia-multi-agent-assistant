"""
- Reads the spreadsheet ID from .env.
- Reads the worksheet name from .env.
- Retains optional parameters for future Spreadsheet Registry integration.
- Authenticates using the existing service account.
- Retains read-only permissions.
- Preserves the existing read_records() functionality.
- Removes the duplicate constructor.
"""

import os
from pathlib import Path

from dotenv import load_dotenv
from google.oauth2 import service_account
from googleapiclient.discovery import build


class GoogleSheetsReader:
    """
    Connects to Google Sheets and retrieves worksheet records.

    This component is responsible only for data access.
    It does not modify spreadsheet data or perform business calculations.
    """

    SCOPES = [
        "https://www.googleapis.com/auth/spreadsheets.readonly"
    ]

    def __init__(
        self,
        spreadsheet_id: str | None = None,
        worksheet_name: str | None = None
    ):
        # Load configuration from the .env file.
        load_dotenv()

        # Use explicitly supplied values if available.
        # Otherwise, read the configuration from .env.
        self.spreadsheet_id = (
            spreadsheet_id
            or os.getenv("GOOGLE_SHEETS_SPREADSHEET_ID")
        )

        self.worksheet_name = (
            worksheet_name
            or os.getenv("GOOGLE_SHEETS_WORKSHEET")
        )

        # Validate the spreadsheet configuration.
        if not self.spreadsheet_id:
            raise ValueError(
                "GOOGLE_SHEETS_SPREADSHEET_ID is missing from .env."
            )

        if not self.worksheet_name:
            raise ValueError(
                "GOOGLE_SHEETS_WORKSHEET is missing from .env."
            )

        # Read the Google service account credentials path.
        credentials_path = os.getenv(
            "GOOGLE_APPLICATION_CREDENTIALS"
        )

        if not credentials_path:
            raise ValueError(
                "GOOGLE_APPLICATION_CREDENTIALS is not configured."
            )

        credentials_file = Path(credentials_path)

        # Resolve relative paths from the project directory.
        if not credentials_file.is_absolute():
            credentials_file = Path.cwd() / credentials_file

        if not credentials_file.is_file():
            raise FileNotFoundError(
                f"Google credentials file not found: {credentials_file}"
            )

        # Authenticate using the service account.
        credentials = service_account.Credentials.from_service_account_file(
            str(credentials_file),
            scopes=self.SCOPES
        )

        # Create the Google Sheets API client.
        self.service = build(
            "sheets",
            "v4",
            credentials=credentials,
            cache_discovery=False
        )

    def read_records(self) -> list[dict]:
        """
        Reads worksheet values and returns one dictionary per record.

        Original cell values are preserved as returned by Google Sheets.
        Missing cells are represented by empty strings.
        """

        range_name = f"'{self.worksheet_name}'"

        result = (
            self.service.spreadsheets()
            .values()
            .get(
                spreadsheetId=self.spreadsheet_id,
                range=range_name,
                valueRenderOption="FORMATTED_VALUE"
            )
            .execute()
        )

        rows = result.get("values", [])

        if not rows:
            return []

        headers = [str(header).strip() for header in rows[0]]

        if any(not header for header in headers):
            raise ValueError(
                "The worksheet contains an empty column header."
            )

        if len(headers) != len(set(headers)):
            raise ValueError(
                "The worksheet contains duplicate column headers."
            )

        records = []

        for row_number, row in enumerate(rows[1:], start=2):

            if len(row) > len(headers):
                raise ValueError(
                    f"Row {row_number} contains more values than the headers."
                )

            if not any(str(value).strip() for value in row):
                continue

            padded_row = row + [""] * (len(headers) - len(row))

            record = dict(zip(headers, padded_row))

            records.append(record)

        return records
