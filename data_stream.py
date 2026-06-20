import logging
import os
from dotenv import load_dotenv
from kiteconnect import KiteTicker
import kiteapp as kt
import threading

load_dotenv()


class LiveDataStream:
    def __init__(self, tokens, on_ticks_callback=None):
        self.KITE_ENCTOKEN = os.getenv("KITE_ENCTOKEN")
        self.KITE_USERNAME = os.getenv("KITE_USERNAME")

        self.kite = kt.KiteApp("kitefront", self.KITE_USERNAME, self.KITE_ENCTOKEN)
        print(self.kite.profile())

        self.tokens = tokens
        self.on_ticks_callback = on_ticks_callback
        self.latest_data = {}
        self.lock = threading.Lock()

        self.kws = self.kite.kws()

        logging.basicConfig(level=logging.INFO)
        self.logger = logging.getLogger(__name__)

        self.kws.on_ticks = self.on_ticks
        self.kws.on_connect = self.on_connect
        self.kws.on_close = self.on_close
        self.kws.on_error = self.on_error

    def on_ticks(self, ws, ticks):
        for tick in ticks:
            token = tick.get('instrument_token')
            ltp = tick.get('last_price')
            if token and ltp is not None:
                with self.lock:
                    self.latest_data[token] = ltp
                if self.on_ticks_callback:
                    self.on_ticks_callback(tick)

    def on_connect(self, ws, response):
        self.logger.info("WebSocket connection opened.")
        ws.subscribe(self.tokens)
        ws.set_mode(ws.MODE_FULL, self.tokens)

    def on_close(self, ws, code, reason):
        self.logger.warning(f"WebSocket closed: {code} - {reason}")

    def on_error(self, ws, code, reason):
        self.logger.error(f"WebSocket error: {code} - {reason}")

    def subscribe_new_tokens(self, new_tokens):
        self.tokens.extend(new_tokens)
        self.kws.subscribe(new_tokens)
        self.kws.set_mode(self.kws.MODE_FULL, new_tokens)

    def get_latest_ltp(self, token):
        with self.lock:
            return self.latest_data.get(token)

    def get_all_latest_ltp(self):
        with self.lock:
            return dict(self.latest_data)

    def start(self):
        self.logger.info("Starting WebSocket on the main thread...")
        self.kws.connect(threaded=False)

    def stop(self):
        self.kws.close()