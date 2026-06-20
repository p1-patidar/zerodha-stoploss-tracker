import os
import logging
import time
from datetime import datetime
import pandas as pd
import json

from kiteconnect import KiteConnect
import kiteapp as kt
from dotenv import load_dotenv
from auth_service import setup as auth_setup

load_dotenv()
# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class OptimizedPortfolioTracker:
    def __init__(self):
        # Initialize Kite connection

        self.api_key = os.environ.get("KITE_API_KEY")
        self.api_secret = os.environ.get("KITE_API_SECRET")
        # Load access token: priority -> file (KITE_OFFLINE_TOKEN_PATH or defaults) -> env KITE_ACCESS_TOKEN
        self.access_token = self._load_access_token()

        if not all([self.api_key, self.api_secret, self.access_token]):
            raise ValueError("API credentials not set in environment variables")

        self.kite = KiteConnect(api_key=self.api_key)
        self.kite.set_access_token(self.access_token)
        self.using_kiteapp = False

        # Small diagnostic: validate credentials immediately so failures are clear
        try:
            # Mask token for logging (don't print full token)
            def _mask_token(t):
                if not t or len(t) < 10:
                    return t
                return f"{t[:6]}...{t[-4:]}"

            logger.info(f"Attempting to validate Kite credentials. api_key (masked): {self.api_key[:6]}..., "
                        f"access_token (masked): {_mask_token(self.access_token)}")

            # A lightweight check - will raise if credentials are incorrect/expired
            profile = self.kite.profile()
            # profile typically contains user info when credentials are valid
            if isinstance(profile, dict):
                uid = profile.get('user_id') or profile.get('user_id') or profile.get('user')
                logger.info(f"Kite credentials validated. Profile user: {uid}")
            else:
                logger.info("Kite profile call returned unexpected data type but did not raise an exception.")

        except Exception as e:
            logger.error(
                "Credential validation failed immediately after set_access_token. "
                "This usually means the access token is invalid, expired, or does not belong to the provided api_key."
            )
            # Re-raise the error so that caller sees the cause (and the program doesn't continue with bad creds)
            raise

        # Settings
        self.gain_threshold = 3.0  # Percentage gain to activate trailing stop loss
        self.initial_stop_loss = 2.0  # Initial stop loss (percentage below current price)

        # Exclude list - stocks you don't want to track
        self.excluded_stocks = self._load_excluded_stocks()

        # Get holdings data
        try:
            self.holdings = self.kite.holdings()
            logger.info(f"Successfully fetched {len(self.holdings)} holdings")
        except Exception as e:
            logger.error(f"Error fetching holdings: {e}")
            self.holdings = []
        # Load existing stop loss data from GTT orders
        self.sl_orders = self.load_existing_gtt_orders()

    def _load_excluded_stocks(self):
        """Load list of stocks to exclude from tracking.
           Always include 'SGB' as a mandatory exclusion."""
        try:
            excluded_stocks = pd.read_csv('excluded_stocks.csv')
            excluded_list = excluded_stocks["Instrument"].tolist()
        except (FileNotFoundError, pd.errors.EmptyDataError, KeyError):
            logger.info("No excluded stocks file found or invalid format")
            excluded_list = []

        # Ensure that "SGB" is always in the list, regardless of the CSV contents.
        if "SGB" not in excluded_list:
            excluded_list.append("SGB")
            logger.info("Added mandatory exclusion for 'SGB'")

        return excluded_list

    def should_exclude_stock(self, symbol):
        """Check if stock should be excluded from tracking"""
        # Check exact matches
        if symbol in self.excluded_stocks:
            logger.info(f"Excluding stock {symbol} (exact match)")
            return True

        # Check pattern matches (e.g., all SGBs contain 'SGB')
        for pattern in self.excluded_stocks:
            if pattern in symbol:
                logger.info(f"Excluding stock {symbol} (matches pattern '{pattern}')")
                return True

        return False

    def load_existing_gtt_orders(self):
        """Load existing GTT orders from Zerodha"""
        logger.info("Loading existing GTT orders from Zerodha...")

        try:
            # Fetch all GTT orders from Zerodha
            # Different APIs have different methods for getting all GTT orders
            try:

                gtt_orders = self.kite.get_gtts()

            except AttributeError:
                logger.warning("Could not get GTT orders - API method not found")
                return {}
            except TypeError:
                # This block might be redundant now, but kept for extra safety if 'status' argument isn't supported
                logger.warning(
                    "Could not get GTT orders - API requires trigger_id or an unexpected argument was passed.")
                return {}

            # Create a dictionary to store our stop loss data
            sl_orders = {}

            for order in gtt_orders:
                if order.get('status') != 'active':
                    continue

                condition = order.get('condition', {})
                trigger_values = condition.get('trigger_values', [])

                # Robust handling: Check type explicitly
                if isinstance(trigger_values, list):
                    if not trigger_values:
                        continue
                    stop_loss_price = trigger_values[0]
                elif isinstance(trigger_values, (float, int)):
                    stop_loss_price = trigger_values
                else:
                    continue  # Unknown type, safely skip

                exchange = condition.get('exchange', '')
                tradingsymbol = condition.get('tradingsymbol', '')
                symbol_key = f"{exchange}:{tradingsymbol}"

                orders_data = order.get('orders', [])
                if not orders_data:
                    continue

                quantity = orders_data[0].get('quantity', 0)
                last_price = condition.get('last_price', 0)

                if last_price <= 0:
                    continue  # Avoid division by zero

                stop_loss_percentage = ((last_price - stop_loss_price) / last_price) * 100

                sl_orders[symbol_key] = {
                    'symbol': symbol_key,
                    'gtt_id': order['id'],
                    'stop_loss_price': stop_loss_price,
                    'stop_loss_percentage': round(stop_loss_percentage, 2),
                    'current_price': last_price,
                    'quantity': quantity,
                    'trailing_active': True
                }


            logger.info(f"Loaded {len(sl_orders)} active GTT stop loss orders")
            print(sl_orders)
            return sl_orders

        except Exception as e:
            logger.error(f"Error loading GTT orders: {e}")
            return {}
    def round_to_nearest_tick(self, price, tick_size=0.05):
        """Round price to nearest valid tick size"""
        return round(round(price / tick_size) * tick_size, 2)

    def calculate_stop_loss(self, buy_price, current_price, stock_symbol, quantity, gain_percentage):
        """Calculate stop loss based solely on current data.
           Returns stop loss data if gain exceeds threshold, else None."""
        if gain_percentage >= self.gain_threshold:
            # For a fresh calculation, we always use the initial stop loss percentage
            stop_loss_percentage = self.initial_stop_loss
            stop_loss_price = current_price * (1 - stop_loss_percentage / 100)

            logger.info(f"{stock_symbol}: Calculated stop loss at {stop_loss_price:.2f} "
                        f"({stop_loss_percentage}% below current price)")
            return {
                'buy_price': buy_price,
                'current_price': current_price,
                'gain_percentage': gain_percentage,
                'stop_loss_price': stop_loss_price,
                'stop_loss_percentage': stop_loss_percentage,
                'quantity': quantity
            }
        return None

    def update_or_create_gtt_order(self, symbol, data):
        """Check the API for an existing GTT order for the symbol and update or create one accordingly.
           Also checks for the same stock across different exchanges to prevent duplicates."""
        exchange, tradingsymbol = symbol.split(':')

        # Round off the new stop loss price to a valid tick value
        trigger_price = self.round_to_nearest_tick(data['stop_loss_price'])
        # Limit price is set slightly below trigger price
        price = self.round_to_nearest_tick(trigger_price * 0.99)

        try:
            # First, check if we have any existing GTT for this TRADINGSYMBOL across ALL exchanges
            # This prevents creating duplicates when the same stock exists on multiple exchanges
            existing_gtt_id = None
            existing_symbol_key = None
            
            for cached_symbol, cached_data in self.sl_orders.items():
                cached_exchange, cached_ts = cached_symbol.split(':')
                # Match by tradingsymbol, regardless of exchange
                if cached_ts == tradingsymbol and cached_data.get('gtt_id'):
                    existing_gtt_id = cached_data.get('gtt_id')
                    existing_symbol_key = cached_symbol
                    logger.debug(f"Found existing GTT for {tradingsymbol} on {cached_exchange}: id={existing_gtt_id}")
                    break
            
            # If we found an existing GTT on a different exchange, cancel it and proceed with the current exchange
            if existing_gtt_id and existing_symbol_key != symbol:
                logger.info(f"Found GTT for {tradingsymbol} on different exchange ({existing_symbol_key}). "
                           f"Will cancel it and place/update on {symbol}")
                try:
                    self.kite.delete_gtt(trigger_id=existing_gtt_id)
                    logger.info(f"Cancelled GTT {existing_gtt_id} for {existing_symbol_key}")
                    # Remove from cache
                    if existing_symbol_key in self.sl_orders:
                        del self.sl_orders[existing_symbol_key]
                    existing_gtt_id = None
                except Exception as e:
                    logger.warning(f"Failed to cancel GTT {existing_gtt_id}: {e}")
            
            # Now handle the current symbol
            cached = self.sl_orders.get(symbol)
            if cached and cached.get('gtt_id'):
                existing_gtt_id = cached.get('gtt_id')
                current_sl_price = cached.get('stop_loss_price', 0)
                logger.debug(f"Found cached GTT for {symbol}: id={existing_gtt_id}, sl={current_sl_price}")

                # If our new computed trigger price is higher than the existing one, update the order
                if trigger_price > current_sl_price:
                    logger.info(f"Updating cached GTT order for {symbol} with new trigger: {trigger_price}, limit: {price}")
                    try:
                        if self.using_kiteapp:
                            order_id = self.kite.modify_gtt(
                                trigger_id=existing_gtt_id,
                                trigger_type="single",
                                tradingsymbol=tradingsymbol,
                                exchange=exchange,
                                trigger_values=[trigger_price],
                                last_price=data['current_price'],
                                orders=[{
                                    "transaction_type": "SELL",
                                    "quantity": data['quantity'],
                                    "price": price,
                                    "product": "CNC",
                                    "order_type": "LIMIT",
                                }]
                            )
                        else:
                            order_id = self.kite.modify_gtt(
                                trigger_id=existing_gtt_id,
                                trigger_type=self.kite.GTT_TYPE_SINGLE,
                                tradingsymbol=tradingsymbol,
                                exchange=exchange,
                                trigger_values=[trigger_price],
                                last_price=data['current_price'],
                                orders=[{
                                    "transaction_type": self.kite.TRANSACTION_TYPE_SELL,
                                    "quantity": data['quantity'],
                                    "price": price,
                                    "product": self.kite.PRODUCT_CNC,
                                    "order_type": self.kite.ORDER_TYPE_LIMIT,
                                }]
                            )

                        # Update cache with new trigger and quantity
                        self.sl_orders[symbol].update({
                            'stop_loss_price': trigger_price,
                            'stop_loss_percentage': round(((data['current_price'] - trigger_price) / data['current_price']) * 100, 2),
                            'quantity': data['quantity']
                        })
                        return order_id
                    except Exception:
                        # If modifying via cached id fails for any reason, fall back to querying API below
                        logger.exception(f"Failed to modify cached GTT {existing_gtt_id} for {symbol}, will re-query API")

            # If cache didn't have it or cache-based modify failed, query the API for active GTTs
            try:
                gtt_orders = self.kite.get_gtts()
            except Exception as e:
                logger.error(f"Error fetching GTT orders: {e}")
                gtt_orders = []

            # First, check for the same tradingsymbol on OTHER exchanges and cancel them
            orders_for_other_exchanges = []
            existing_order = None
            
            for order in gtt_orders:
                if order.get('status') != 'active':
                    continue

                condition = order.get('condition', {})
                order_exchange = condition.get('exchange', '')
                order_tradingsymbol = condition.get('tradingsymbol', '')
                order_symbol_key = f"{order_exchange}:{order_tradingsymbol}"
                
                # Exact match on current symbol
                if order_symbol_key == symbol:
                    existing_order = order
                # Same tradingsymbol but different exchange - mark for cancellation
                elif order_tradingsymbol == tradingsymbol and order_exchange != exchange:
                    orders_for_other_exchanges.append((order['id'], order_symbol_key))
            
            # Cancel GTT orders for the same stock on other exchanges
            for gtt_id, other_symbol_key in orders_for_other_exchanges:
                logger.info(f"Cancelling GTT for {other_symbol_key} (same stock on different exchange)")
                try:
                    self.kite.delete_gtt(trigger_id=gtt_id)
                    # Remove from cache
                    if other_symbol_key in self.sl_orders:
                        del self.sl_orders[other_symbol_key]
                except Exception as e:
                    logger.warning(f"Failed to cancel GTT {gtt_id}: {e}")

            # If an active order exists, check if the trailing stop loss has advanced
            if existing_order:
                current_trigger_values = existing_order.get('condition', {}).get('trigger_values', [])
                if isinstance(current_trigger_values, list) and current_trigger_values:
                    current_sl_price = current_trigger_values[0]
                else:
                    current_sl_price = 0

                # If our new computed trigger price is higher than the existing one, update the order
                if trigger_price > current_sl_price:
                    logger.info(f"Updating GTT order for {symbol} with new trigger: {trigger_price}, limit: {price}")

                    if self.using_kiteapp:
                        order_id = self.kite.modify_gtt(
                            trigger_id=existing_order['id'],
                            trigger_type="single",
                            tradingsymbol=tradingsymbol,
                            exchange=exchange,
                            trigger_values=[trigger_price],
                            last_price=data['current_price'],
                            orders=[{
                                "transaction_type": "SELL",
                                "quantity": data['quantity'],
                                "price": price,
                                "product": "CNC",
                                "order_type": "LIMIT",
                            }]
                        )
                    else:
                        order_id = self.kite.modify_gtt(
                            trigger_id=existing_order['id'],
                            trigger_type=self.kite.GTT_TYPE_SINGLE,
                            tradingsymbol=tradingsymbol,
                            exchange=exchange,
                            trigger_values=[trigger_price],
                            last_price=data['current_price'],
                            orders=[{
                                "transaction_type": self.kite.TRANSACTION_TYPE_SELL,
                                "quantity": data['quantity'],
                                "price": price,
                                "product": self.kite.PRODUCT_CNC,
                                "order_type": self.kite.ORDER_TYPE_LIMIT,
                            }]
                        )

                    # update cache
                    self.sl_orders[symbol] = {
                        'symbol': symbol,
                        'gtt_id': existing_order['id'],
                        'stop_loss_price': trigger_price,
                        'stop_loss_percentage': round(((data['current_price'] - trigger_price) / data['current_price']) * 100, 2),
                        'current_price': data['current_price'],
                        'quantity': data['quantity'],
                        'trailing_active': True
                    }
                    return order_id
                else:
                    logger.info(f"No update needed for {symbol}. Existing trigger ({current_sl_price}) "
                                f"is greater than or equal to new trigger ({trigger_price}).")
                    return existing_order['id']

            # No active order exists; place a new one.
            else:
                logger.info(f"Placing new GTT order for {symbol} at trigger: {trigger_price}, limit: {price}")

                if self.using_kiteapp:
                    order_id = self.kite.place_gtt(
                        trigger_type="single",
                        tradingsymbol=tradingsymbol,
                        exchange=exchange,
                        trigger_values=[trigger_price],
                        last_price=data['current_price'],
                        orders=[{
                            "transaction_type": "SELL",
                            "quantity": data['quantity'],
                            "price": price,
                            "product": "CNC",
                            "order_type": "LIMIT",
                        }]
                    )
                else:
                    order_id = self.kite.place_gtt(
                        trigger_type=self.kite.GTT_TYPE_SINGLE,
                        tradingsymbol=tradingsymbol,
                        exchange=exchange,
                        trigger_values=[trigger_price],
                        last_price=data['current_price'],
                        orders=[{
                            "transaction_type": self.kite.TRANSACTION_TYPE_SELL,
                            "quantity": data['quantity'],
                            "price": price,
                            "product": self.kite.PRODUCT_CNC,
                            "order_type": self.kite.ORDER_TYPE_LIMIT,
                        }]
                    )

                # update cache with newly created order id if available
                try:
                    if order_id:
                        self.sl_orders[symbol] = {
                            'symbol': symbol,
                            'gtt_id': order_id,
                            'stop_loss_price': trigger_price,
                            'stop_loss_percentage': round(((data['current_price'] - trigger_price) / data['current_price']) * 100, 2),
                            'current_price': data['current_price'],
                            'quantity': data['quantity'],
                            'trailing_active': True
                        }
                except Exception:
                    logger.debug("Could not update cache after placing new GTT")

                return order_id

        except Exception as e:
            logger.error(f"Error placing/updating GTT order for {symbol}: {e}")
            return None
    def check_stop_loss_triggers(self):
        """Check if any stop losses have been triggered based on current market prices"""
        # Refresh holdings to get the latest prices
        try:
            self.holdings = self.kite.holdings()
        except Exception as e:
            logger.error(f"Error refreshing holdings: {e}")
            return []

        # Build a price lookup dictionary from holdings
        current_prices = {}
        for holding in self.holdings:
            symbol_key = f"{holding['exchange']}:{holding['tradingsymbol']}"
            current_prices[symbol_key] = holding['last_price']

        triggered = []
        for symbol, data in self.sl_orders.items():
            if not data.get('trailing_active', False):
                continue

            current_price = current_prices.get(symbol)
            if current_price is None:
                logger.warning(f"Could not get current price for {symbol}")
                continue

            if current_price <= data['stop_loss_price']:
                logger.info(f"STOP LOSS TRIGGERED for {symbol} at {current_price:.2f}")
                data['trailing_active'] = False
                data['trigger_price'] = current_price
                data['trigger_time'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                triggered.append(symbol)

                # You could place actual sell orders here using Kite API
                # self.place_market_sell_order(symbol, data['quantity'])

        return triggered

    def generate_report(self):
        """Generate a report of all stocks being tracked with SL orders"""
        report = "Portfolio Trailing Stop Loss Report\n"
        report += "=" * 80 + "\n"
        report += f"Generated at: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
        report += f"Excluded patterns: {', '.join(self.excluded_stocks)}\n\n"

        if not self.sl_orders:
            report += "No stocks are currently being tracked."
            return report

        data = []
        for symbol, info in self.sl_orders.items():
            # Skip entries without complete data
            if not all(k in info for k in ['buy_price', 'current_price', 'gain_percentage']):
                continue

            data.append({
                'Symbol': symbol,
                'Quantity': info['quantity'],
                'Buy Price': round(info.get('buy_price', 0), 2),
                'Current Price': round(info['current_price'], 2),
                'Gain %': round(info.get('gain_percentage', 0), 2),
                'Stop Loss': round(info['stop_loss_price'], 2),
                'SL %': round(info['stop_loss_percentage'], 2),
                'Active': 'Yes' if info.get('trailing_active', False) else 'No'
            })

        if data:
            df = pd.DataFrame(data)
            report += df.to_string(index=False)
        else:
            report += "No complete tracking data available."

        return report

    def save_state(self):
        """Save the current state of SL orders (optional)"""
        logger.info("Saving current state...")
        print(json.dumps(self.sl_orders))

        # Uncomment to save to a file
        # with open('sl_data.json', 'w') as f:
        #     json.dump(self.sl_orders, f)

    def run(self):
        """Main execution function - processes holdings and manages stop losses"""
        logger.info("Starting portfolio tracking...")

        try:
            self.holdings = self.kite.holdings()
        except Exception as e:
            logger.error(f"Error refreshing holdings: {e}")
            return

        for holding in self.holdings:
            symbol_key = f"{holding['exchange']}:{holding['tradingsymbol']}"
            if self.should_exclude_stock(holding['tradingsymbol']):
                continue

            buy_price = holding['average_price']
            current_price = holding['last_price']
            quantity = holding['quantity']

            if buy_price <= 0:
                logger.warning(f"Invalid buy price for {symbol_key}")
                continue

            gain_percentage = ((current_price - buy_price) / buy_price) * 100
            sl_data = self.calculate_stop_loss(buy_price, current_price, symbol_key, quantity, gain_percentage)

            if sl_data:
                # Directly update or create the GTT order using the API state
                self.update_or_create_gtt_order(symbol_key, sl_data)

        # Optionally, generate a report or save state
        report = self.generate_report()
        print(report)

    def _load_access_token(self):
        """Load access token from a file first, then fallback to env var.
           Set KITE_OFFLINE_TOKEN_PATH to point to a token file if desired.
           Supported file formats: plain token string or JSON with key 'access_token'."""
        candidates = []
        # explicit path from environment (highest priority)
        path_env = os.environ.get("KITE_OFFLINE_TOKEN_PATH")
        if path_env:
            candidates.append(path_env)

        # project/local defaults
        candidates += [
            os.path.join(os.getcwd(), "access_token.txt"),
            os.path.join(os.getcwd(), "token.json"),
            os.path.expanduser("~/.kite_access_token"),
        ]

        for p in candidates:
            try:
                if not p or not os.path.exists(p):
                    continue
                with open(p, "r") as f:
                    raw = f.read().strip()
                if not raw:
                    continue
                # try JSON decode
                try:
                    obj = json.loads(raw)
                    token = obj.get("access_token") or obj.get("token") or obj.get("accessToken")
                except Exception:
                    token = raw
                if token:
                    logger.info(f"Loaded access token from {p}")
                    return token
            except Exception as e:
                logger.debug(f"Could not read token from {p}: {e}")

        # Try to fetch latest token from Google Sheet (cloud-synced token)
        try:
            # Import here to avoid requiring cloud credentials at module import time
            from cloud_sync import get_latest_token_from_sheet

            try:
                cloud_token, cloud_token_dt = get_latest_token_from_sheet()
            except Exception as e:
                cloud_token, cloud_token_dt = None, None
            if cloud_token:
                # Validate the cloud token belongs to this api_key by performing a lightweight profile call
                try:
                    test_kite = KiteConnect(api_key=self.api_key)
                    test_kite.set_access_token(cloud_token)
                    test_kite.profile()
                    logger.info("Loaded and validated access token from Google Sheet")
                    return cloud_token
                except Exception as e:
                    logger.warning(f"Token from Google Sheet failed validation: {e}")
        except Exception as e:
            logger.debug(f"Could not fetch token from Google Sheet: {e}")

        # fallback to environment variable
        env_token = os.environ.get("KITE_ACCESS_TOKEN")
        if env_token:
            logger.info("Loaded access token from environment variable KITE_ACCESS_TOKEN")
            return env_token

        logger.warning("No Kite access token found in files or environment.")
        return None


def main():
    """Main entry point with error handling"""
    tracker = None
    try:
        # Ensure we have a valid token before proceeding
        # This will regenerate the token if needed and update .env
        auth_setup()
        
        # Reload environment to pick up any token changes
        load_dotenv(override=True)
        
        tracker = OptimizedPortfolioTracker()
        tracker.run()
    except KeyboardInterrupt:
        logger.info("Interrupted by user.")
    except Exception as e:
        logger.error(f"Error in main execution: {e}")
    finally:
        # Clean up resources if needed
        if tracker:
            # No need to stop live data stream as we're not using it anymore
            pass


if __name__ == "__main__":
    main()