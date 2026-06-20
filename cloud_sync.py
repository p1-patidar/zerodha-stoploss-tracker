import gspread
from google.oauth2.service_account import Credentials
import os
from dotenv import load_dotenv
import datetime

# --- Configuration ---
# Path to your service account key file
SERVICE_ACCOUNT_FILE = os.path.join(os.path.dirname(__file__), 'service_account.json')
# URL of the Google Sheet
SHEET_URL = 'https://docs.google.com/spreadsheets/d/1Yp_WyBAB4FM6gOhXpK-RfhNypvNFntrrOOv4fW5B5rQ/edit?gid=0#gid=0'
# Scope for the Google Sheets API
SCOPES = ['https://www.googleapis.com/auth/spreadsheets', 'https://www.googleapis.com/auth/drive.file']



def get_credentials():
    """Get Google Sheets API credentials."""
    creds = None
    if os.path.exists(SERVICE_ACCOUNT_FILE):
        creds = Credentials.from_service_account_file(
            SERVICE_ACCOUNT_FILE, scopes=SCOPES)
    return creds

def sync_token_to_sheet(access_token=None, access_token_date_time_str=None):
    """Reads the access token from the .env file and appends it to a Google Sheet."""

    # If arguments are not provided, fall back to environment variables
    if not access_token:
        access_token = os.getenv("KITE_ACCESS_TOKEN")
    if not access_token_date_time_str:
        access_token_date_time_str = os.getenv("KITE_ACCESS_TOKEN_DATE_TIME")

    if not access_token or not access_token_date_time_str:
        print("Access token or datetime not found in .env file.")
        return

    print(f"Found token generated at: {access_token_date_time_str}")

    creds = get_credentials()
    if not creds:
        print("Service account credentials not found. Please follow the setup instructions.")
        return

    try:
        client = gspread.authorize(creds)
        sheet = client.open_by_url(SHEET_URL).sheet1
        
        all_values = sheet.get_all_values()
        expected_headers = ['access_token', 'token_datetime', 'sync_timestamp']

        # If sheet is empty, add headers
        if not all_values:
            sheet.append_row(expected_headers)
        # If sheet is not empty, check if headers are correct
        elif all_values[0] != expected_headers:
            print(f"Error: Incorrect headers in Google Sheet.")
            print(f"Expected: {expected_headers}")
            print(f"Found: {all_values[0]}")
            print("Cannot sync token. Please fix the headers in the Google Sheet.")
            return

        # Get the current timestamp
        sync_timestamp = datetime.datetime.now().isoformat()

        # Prepare the row to append
        row = [access_token, access_token_date_time_str, sync_timestamp]

        # Append the new row
        sheet.append_row(row)
        print(f"Successfully synced access token to Google Sheet.")

    except gspread.exceptions.SpreadsheetNotFound:
        print(f"Error: Spreadsheet not found. Please check the URL and sharing settings.")
        print("Please make sure you have created the Google Sheet and shared it with the service account email.")
    except Exception as e:
        print(f"An error occurred: {e}")

def get_latest_token_from_sheet():
    """
    Fetches the most recent access token generated today from the Google Sheet.
    """
    creds = get_credentials()
    if not creds:
        print("Service account credentials not found.")
        return None, None

    try:
        client = gspread.authorize(creds)
        sheet = client.open_by_url(SHEET_URL).sheet1

        all_values = sheet.get_all_values()
        if not all_values:
            print("Sheet is empty. No token to fetch.")
            return None, None

        expected_headers = ['access_token', 'token_datetime', 'sync_timestamp']
        headers = all_values[0]
        if headers != expected_headers:
            print(f"Error: Incorrect headers in Google Sheet.")
            print(f"Expected: {expected_headers}")
            print(f"Found: {headers}")
            print("Please ensure the first row of your Google Sheet contains the correct headers.")
            return None, None

        records = sheet.get_all_records()
        if not records:
            print("No records found in the sheet (other than headers).")
            return None, None

        all_values = sheet.get_all_values()
        if not all_values:
            print("Sheet is empty. No token to fetch.")
            return None, None

        expected_headers = ['access_token', 'token_datetime', 'sync_timestamp']
        headers = all_values[0]
        if headers != expected_headers:
            print(f"Error: Incorrect headers in Google Sheet.")
            print(f"Expected: {expected_headers}")
            print(f"Found: {headers}")
            print("Please ensure the first row of your Google Sheet contains the correct headers.")
            return None, None

        records = sheet.get_all_records()
        if not records:
            print("No records found in the sheet (other than headers).")
            return None, None

        # Filter for today's tokens only
        today_str = datetime.date.today().isoformat()
        today_tokens = []
        for record in records:
            token_dt_str = record.get('token_datetime')
            if token_dt_str and token_dt_str.startswith(today_str):
                try:
                    record['parsed_datetime'] = datetime.datetime.fromisoformat(token_dt_str)
                    today_tokens.append(record)
                except (ValueError, TypeError):
                    continue  # Ignore records with invalid datetime format

        if not today_tokens:
            print("No tokens found in the sheet from today.")
            return None, None

        # Sort today's tokens to find the latest one
        today_tokens.sort(key=lambda x: x['parsed_datetime'], reverse=True)
        latest_record = today_tokens[0]

        access_token = latest_record.get('access_token')
        token_datetime_str = latest_record.get('token_datetime')

        if not access_token or not token_datetime_str:
            print("Could not find access_token or token_datetime in the latest record for today.")
            return None, None

        print(f"Found latest token from sheet generated today at: {token_datetime_str}")
        return access_token, token_datetime_str

    except gspread.exceptions.SpreadsheetNotFound:
        print("Error: Spreadsheet not found.")
        return None, None
    except Exception as e:
        print(f"An error occurred while fetching token from sheet: {e}")
        return None, None

if __name__ == "__main__":
    sync_token_to_sheet()
