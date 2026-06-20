import json
import kiteconnect.exceptions as ex
import logging,requests
from six.moves.urllib.parse import urljoin
from kiteconnect import KiteConnect, KiteTicker
from datetime import datetime

log = logging.getLogger(__name__)
import os
from dotenv import load_dotenv, set_key
import pyotp


load_dotenv()


def login_with_credentials():
    dotenv_path = os.path.join(os.getcwd(), '.env')

    # Load the last login date from the .env file
    last_login_date = os.getenv("KITE_ENCTOKEN_DATE_TIME")
    today_date = datetime.now().strftime("%Y-%m-%d")

    # Check if the function was already run today
    if last_login_date == today_date:
        print("Login already performed today. Skipping login.")
        return
    userid = os.getenv("KITE_USERNAME")
    password = os.getenv("KITE_PASSWORD")
    totp_secret_key = os.getenv("KITE_TOTP_SECRET_KEY")
    totp = pyotp.TOTP(totp_secret_key)
    twofa = totp.now()

    reqsession = requests.Session()
    r = reqsession.post('https://kite.zerodha.com/api/login', data={
        "user_id": userid,
        "password": password
    })
    r = reqsession.post('https://kite.zerodha.com/api/twofa', data={
        "request_id": r.json()['data']['request_id'],
        "twofa_value": twofa,
        "user_id": r.json()['data']['user_id']
    })

    enctoken = r.cookies.get('enctoken')
    dotenv_path = os.path.join(os.getcwd(), '.env')
    # Update the KITE_ENCTOKEN value
    set_key(dotenv_path, "KITE_ENCTOKEN", enctoken)
    # Update the LAST_LOGIN_DATE value in .env
    set_key(dotenv_path, "KITE_ENCTOKEN_DATE_TIME", today_date)
    print("Login performed and credentials updated.")


if __name__ == "__main__":
    login_with_credentials()

