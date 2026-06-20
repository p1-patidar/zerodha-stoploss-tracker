from kiteconnect import KiteConnect
import os
from pyotp import TOTP
from urllib.parse import urlparse, parse_qs
import time
from playwright.sync_api import sync_playwright
from dotenv import load_dotenv, set_key, dotenv_values
import datetime
from cloud_sync import get_latest_token_from_sheet, sync_token_to_sheet

#
PARENT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "."))
env_file = os.path.join(PARENT_DIR, ".env")  # Path to .env in parent directory
# env_file=".env"
load_dotenv(env_file)


def read_api_credentials(filename):
    """Read API credentials from a file."""
    with open(filename, 'r') as file:
        lines = file.read().splitlines()
    return lines


def autologin():
    """Automate the login process and return the request_token."""
    # credentials = read_api_credentials("Kiteconnect1.txt")
    # API credentials
    api_key = os.getenv("KITE_API_KEY", "")
    api_secret = os.getenv("KITE_API_SECRET", "")
    ACCESS_TOKEN = os.getenv("KITE_ACCESS_TOKEN", "")
    username = os.getenv("KITE_USERNAME", "")
    password = os.getenv("KITE_PASSWORD", "")
    totp_secret = os.getenv("KITE_TOTP_SECRET", "")

    kite = KiteConnect(api_key=api_key)

    with sync_playwright() as p:
        # Launch the browser (consider headless=True for a headless browser)
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()

        request_token = None

        # Monitor all network requests to capture the request_token
        def handle_request(request):
            nonlocal request_token
            if 'request_token' in request.url:
                print(f"Captured request token URL: {request.url}")
                parsed_url = urlparse(request.url)
                query_params = parse_qs(parsed_url.query)
                request_token = query_params.get('request_token', [None])[0]
                if request_token:
                    print(f"Request Token: {request_token}")

        page.on("request", handle_request)

        # Start the login process
        page.goto(kite.login_url())
        time.sleep(5)
        # Enter username and password
        page.wait_for_selector("#userid")
        page.fill('#userid', username)
        time.sleep(1)
        page.fill('#password', password)
        page.click('#container > div > div > div > form > div.actions > button')
        time.sleep(5)  # Allow time for the next step

        # Enter TOTP token
        totp_token = TOTP(totp_secret).now()
        page.fill('#userid', totp_token)

        # Wait for network activity to potentially capture the token
        time.sleep(5)  # Ensure all network activity has been captured

        # Close the browser session after capturing the request token
        browser.close()

        if request_token:
            print(f"Final captured request token: {request_token}")
        else:
            print("Request token not found. Please review the network activity logs.")

        return request_token


def generate_access_token(request_token, api_key, api_secret):
    """Generate and return the access token using the request token."""
    kite = KiteConnect(api_key=api_key)
    data = kite.generate_session(request_token, api_secret=api_secret)
    return data['access_token']

def is_token_valid(access_token, api_key):
    """Check if the access token is valid."""
    if not access_token:
        return False
    try:
        kite = KiteConnect(api_key=api_key, access_token=access_token)
        kite.profile()
        return True
    except Exception as e:
        print(f"Token validation failed: {e}")
        return False

def setup():
    """Orchestrate the login and token generation process."""
    api_key = os.getenv("KITE_API_KEY", "")
    api_secret = os.getenv("KITE_API_SECRET", "")

    # 1. Check offline token from .env file
    offline_token = os.getenv("KITE_ACCESS_TOKEN")
    offline_token_dt_str = os.getenv("KITE_ACCESS_TOKEN_DATE_TIME")
    
    if offline_token and offline_token_dt_str:
        try:
            offline_token_dt = datetime.datetime.fromisoformat(offline_token_dt_str)
            if offline_token_dt.date() == datetime.datetime.today().date() and is_token_valid(offline_token, api_key):
                print("Offline token is valid.")
                return
        except ValueError:
            print("Invalid datetime format in .env file for offline token.")

    # 2. Check cloud token from Google Sheet
    cloud_token, cloud_token_dt_str = get_latest_token_from_sheet()
    if cloud_token and cloud_token_dt_str:
        try:
            cloud_token_dt = datetime.datetime.fromisoformat(cloud_token_dt_str)
            if cloud_token_dt.date() == datetime.datetime.today().date() and is_token_valid(cloud_token, api_key):
                print("Cloud token is valid. Updating .env file.")
                set_key(env_file, "KITE_ACCESS_TOKEN", cloud_token)
                set_key(env_file, "KITE_ACCESS_TOKEN_DATE_TIME", cloud_token_dt_str)
                return
        except ValueError:
            print("Invalid datetime format for cloud token.")

    # 3. If no valid token is found, generate a new one
    print("No valid token found. Generating a new one.")
    request_token = autologin()
    if not request_token:
        print("Failed to get request token. Aborting.")
        return
        
    new_access_token = generate_access_token(request_token, api_key, api_secret)
    new_token_dt_str = datetime.datetime.now().isoformat()

    print(f"New access token generated: {new_access_token}")

    # 4. Save the new token to both .env and Google Sheet
    set_key(env_file, "KITE_ACCESS_TOKEN", new_access_token)
    set_key(env_file, "KITE_ACCESS_TOKEN_DATE_TIME", new_token_dt_str)
    print("Updated .env file with new token.")
    
    # Pass the new token directly to the sync function
    sync_token_to_sheet(access_token=new_access_token, access_token_date_time_str=new_token_dt_str)


if __name__ == "__main__":
    setup()