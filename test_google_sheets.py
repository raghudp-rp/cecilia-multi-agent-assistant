
import os
from dotenv import load_dotenv
from google.oauth2 import service_account
from googleapiclient.discovery import build

# Load the credentials path from the project's environment settings.
load_dotenv()

credentials_path = os.getenv("GOOGLE_APPLICATION_CREDENTIALS")

# Verify that the credentials file exists before connecting.
if not credentials_path or not os.path.exists(credentials_path):
    raise FileNotFoundError(
        "Google service account credentials file was not found."
    )

# Grant read-only access to Google Sheets.
scopes = ["https://www.googleapis.com/auth/spreadsheets.readonly"]

# Authenticate using the service account.
credentials = service_account.Credentials.from_service_account_file(
    credentials_path,
    scopes=scopes
)

# Create the Google Sheets API client.
service = build("sheets", "v4", credentials=credentials)

# Retrieve spreadsheet metadata to verify access.
spreadsheet_id = "1x1piQe8GnBuIxc7ILq_CZGOXJKCU0KFVKTyu2FbnacI"

spreadsheet = service.spreadsheets().get(
    spreadsheetId=spreadsheet_id
).execute()

print("Google Sheets connection successful!")
print("Spreadsheet:", spreadsheet["properties"]["title"])

# Display the available worksheets.
for sheet in spreadsheet.get("sheets", []):
    print("Worksheet:", sheet["properties"]["title"])
