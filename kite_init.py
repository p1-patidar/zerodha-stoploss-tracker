import os
from dotenv import load_dotenv, set_key
from kiteconnect import KiteConnect
from cloud_sync import get_latest_token_from_sheet, sync_token_to_sheet
from auth_service import is_token_valid
import datetime
import subprocess
import sys
import time

PARENT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "."))
env_file = os.path.join(PARENT_DIR, ".env")

load_dotenv(env_file)

def verify_kite_connection(kite):
    """Verify that Kite connection is valid by calling kite.profile()."""
    try:
        profile = kite.profile()
        print(f"✓ Kite connection verified. User: {profile.get('user_name', 'Unknown')}")
        return True
    except Exception as e:
        print(f"✗ Kite connection verification failed: {str(e)}")
        return False

def regenerate_token_via_auth_service():
    """Run auth_service.py to regenerate a new access token."""
    print("\n" + "="*60)
    print("⚠️  Regenerating access token via auth_service.py...")
    print("="*60)
    
    auth_service_path = os.path.join(PARENT_DIR, "auth_service.py")
    
    try:
        # Run auth_service.py as a subprocess
        result = subprocess.run(
            [sys.executable, auth_service_path],
            cwd=PARENT_DIR,
            capture_output=False,
            text=True,
            timeout=600  # 10 minute timeout
        )
        
        if result.returncode == 0:
            print("✓ auth_service.py completed successfully.")
            # Reload the .env file to get the new token
            load_dotenv(env_file, override=True)
            time.sleep(2)  # Small delay to ensure .env is fully written
            return True
        else:
            print(f"✗ auth_service.py failed with return code: {result.returncode}")
            return False
            
    except subprocess.TimeoutExpired:
        print("✗ auth_service.py timed out (exceeded 10 minutes).")
        return False
    except Exception as e:
        print(f"✗ Error running auth_service.py: {str(e)}")
        return False

def get_kite_connect():
    API_KEY = os.getenv("KITE_API_KEY")
    if not API_KEY:
        raise ValueError("KITE_API_KEY not found in .env file.")

    # 1. Try cloud token first
    print("Attempting to use token from the cloud...")
    cloud_token, cloud_token_dt_str = get_latest_token_from_sheet()
    if is_token_valid(cloud_token, API_KEY):
        print("Cloud token is valid. Syncing to offline .env file.")
        set_key(env_file, "KITE_ACCESS_TOKEN", cloud_token)
        set_key(env_file, "KITE_ACCESS_TOKEN_DATE_TIME", cloud_token_dt_str)
        
        kite = KiteConnect(api_key=API_KEY)
        kite.set_access_token(cloud_token)
        print("Successfully initialized KiteConnect with cloud token.")
        return kite

    # 2. If cloud token is invalid, try offline token
    print("Cloud token is invalid or not found, trying offline token...")
    offline_token = os.getenv("KITE_ACCESS_TOKEN")
    offline_token_dt = os.getenv("KITE_ACCESS_TOKEN_DATE_TIME")
    if is_token_valid(offline_token, API_KEY):
        print("Offline token is valid. Syncing to cloud.")
        # Sync the valid offline token to the cloud
        sync_token_to_sheet(offline_token, offline_token_dt)
        
        kite = KiteConnect(api_key=API_KEY)
        kite.set_access_token(offline_token)
        print("Successfully initialized KiteConnect with offline token.")
        return kite

    # 3. If no valid token is found
    raise ValueError("No valid access token found in .env or Google Sheet. Please run auth_service.py to generate a new token.")

def initialize_kite_with_recovery(max_retries=2):
    """
    Initialize Kite with automatic recovery on failure.
    
    Steps:
    1. Try to get Kite connection via standard initialization
    2. Verify connection using kite.profile()
    3. If verification fails, regenerate token via auth_service.py
    4. Re-initialize and verify again
    5. Raise error only if all attempts fail
    
    Args:
        max_retries: Number of times to retry after auth_service regeneration
        
    Returns:
        KiteConnect object if successful
        
    Raises:
        ValueError: If all initialization and recovery attempts fail
    """
    API_KEY = os.getenv("KITE_API_KEY")
    if not API_KEY:
        raise ValueError("KITE_API_KEY not found in .env file.")
    
    attempt = 0
    
    while attempt <= max_retries:
        attempt += 1
        print(f"\n{'='*60}")
        print(f"Initialization Attempt {attempt}/{max_retries + 1}")
        print(f"{'='*60}")
        
        try:
            # Try standard initialization
            kite = get_kite_connect()
            print("✓ KiteConnect initialized successfully.")
            
            # Verify the connection
            if verify_kite_connection(kite):
                print("\n" + "="*60)
                print("✓ KITE INITIALIZATION SUCCESSFUL")
                print("="*60 + "\n")
                return kite
            else:
                print("✗ Kite connection verification failed on first attempt.")
                
                # If this is the first attempt, try to regenerate token
                if attempt == 1:
                    print(f"→ Attempting to regenerate token via auth_service.py...")
                    if regenerate_token_via_auth_service():
                        print("→ Token regenerated. Retrying initialization...")
                        continue  # Retry initialization with new token
                    else:
                        print("✗ Token regeneration failed.")
                        raise ValueError("Failed to regenerate access token via auth_service.py")
                else:
                    # On retry, still fail after verification fails
                    raise ValueError("Kite connection verification failed even after token regeneration.")
        
        except ValueError as ve:
            print(f"✗ Initialization error: {str(ve)}")
            
            # On first failure, try token regeneration
            if attempt == 1:
                print(f"→ Attempting to regenerate token via auth_service.py...")
                if regenerate_token_via_auth_service():
                    print("→ Token regenerated. Retrying initialization...")
                    continue  # Retry initialization with new token
                else:
                    raise ValueError(f"Failed to regenerate token and initialize Kite. Original error: {str(ve)}")
            else:
                # On retry, raise the error
                raise ValueError(f"Kite initialization failed after token regeneration. Error: {str(ve)}")
        
        except Exception as e:
            print(f"✗ Unexpected error during initialization: {str(e)}")
            
            if attempt == 1:
                print(f"→ Attempting to regenerate token via auth_service.py...")
                if regenerate_token_via_auth_service():
                    print("→ Token regenerated. Retrying initialization...")
                    continue
                else:
                    raise ValueError(f"Unexpected error and token regeneration failed: {str(e)}")
            else:
                raise ValueError(f"Kite initialization failed after all recovery attempts: {str(e)}")
    
    # Should not reach here, but just in case
    raise ValueError("Kite initialization exhausted all retry attempts.")


if __name__ == "__main__":
    try:
        # Use the new robust initialization function
        kite = initialize_kite_with_recovery(max_retries=2)
        print("Successfully initialized KiteConnect and verified connection.")
        # You can now use the 'kite' object to make API calls
        # For example: profile = kite.profile()
    except Exception as e:
        print(f"\n{'='*60}")
        print("✗ KITE INITIALIZATION FAILED")
        print(f"{'='*60}")
        print(f"Error: {e}")
        print("\nPlease ensure:")
        print("1. .env file has valid KITE_API_KEY, KITE_API_SECRET")
        print("2. KITE credentials (username, password, TOTP secret) are set")
        print("3. You have internet connection and market hours access")
        print("="*60)
        sys.exit(1)