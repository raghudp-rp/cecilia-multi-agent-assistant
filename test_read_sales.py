
import os
from dotenv import load_dotenv
from google.oauth2 import service_account
from googleapiclient.discovery import build

# Load Cecilia's configuration.
load_dotenv()

# Authenticate using the service account.
credentials = service_account.Credentials.from_service_account_file(
    os.getenv("GOOGLE_APPLICATION_CREDENTIALS"),
    scopes=["https://www.googleapis.com/auth/spreadsheets.readonly"]
)

# Connect to the Google Sheets API.
service = build("sheets", "v4", credentials=credentials)

# Identify the actual business spreadsheet and worksheet.
spreadsheet_id = "1x1piQe8GnBuIxc7ILq_CZGOXJKCU0KFVKTyu2FbnacI"
range_name = "Sheet1"

# Retrieve all populated values from Sheet1.
result = service.spreadsheets().values().get(
    spreadsheetId=spreadsheet_id,
    range=range_name
).execute()

rows = result.get("values", [])

# Display the spreadsheet structure and a small sample.
if not rows:
    print("The worksheet contains no data.")
else:
    headers = rows[0]

    print("\nCOLUMN HEADERS:")
    for header in headers:
        print("-", header)

    print("\nFIRST 5 DATA ROWS:")
    for row in rows[1:6]:
        print(row)

    print("\nTOTAL DATA ROWS:", max(0, len(rows) - 1))
