"""Small importable client for lite_qmt_qmt.py.

Standard library only.  A single persistent TCP connection is reused so the
normal request path has no connect/teardown cost.
"""

from __future__ import print_function

import argparse
import json
import socket
import threading
import time


class StockAccount(object):
    def __init__(self, account_id, account_type="STOCK"):
        self.account_id = str(account_id)
        self.account_type = str(account_type or "STOCK")

    def as_dict(self):
        return {"account_id": self.account_id, "account_type": self.account_type}


class LiteQmtClient(object):
    def __init__(self, host="127.0.0.1", port=18765, timeout=3.0, account=None):
        self.host = host
        self.port = int(port)
        self.timeout = float(timeout)
        self.account = account
        self._socket = None
        self._buffer = b""
        self._next_id = 0
        self._lock = threading.Lock()

    def connect(self):
        if self._socket is None:
            self._socket = socket.create_connection((self.host, self.port), self.timeout)
            self._socket.settimeout(self.timeout)
        return self

    def close(self):
        if self._socket is not None:
            try:
                self._socket.close()
            except Exception:
                pass
            self._socket = None
            self._buffer = b""

    def __enter__(self):
        return self.connect()

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()

    def request(self, method, **params):
        with self._lock:
            self.connect()
            self._next_id += 1
            request_id = self._next_id
            payload = {"id": request_id, "method": method, "params": params}
            self._socket.sendall(json.dumps(payload, separators=(",", ":")).encode("utf-8") + b"\n")
            try:
                while b"\n" not in self._buffer:
                    chunk = self._socket.recv(65536)
                    if not chunk:
                        self.close()
                        raise ConnectionError("lite QMT bridge disconnected")
                    self._buffer += chunk
            except (socket.timeout, TimeoutError):
                self.close()
                raise
            raw, self._buffer = self._buffer.split(b"\n", 1)
            response = json.loads(raw.decode("utf-8"))
            if response.get("id") != request_id:
                raise RuntimeError("unexpected response id")
            if not response.get("ok"):
                raise RuntimeError(response.get("error") or "QMT bridge request failed")
            return response.get("result")

    def _with_account(self, params):
        if self.account is not None:
            params.setdefault("account", self.account.as_dict())
        return params

    def ping(self):
        return self.request("ping")

    def get_full_tick(self, code_list):
        return self.request("get_full_tick", code_list=list(code_list))

    def get_market_data_ex(self, field_list, stock_list, period="1d", **kwargs):
        params = dict(field_list=list(field_list), stock_list=list(stock_list), period=period)
        params.update(kwargs)
        return self.request("get_market_data_ex", **params)

    def get_market_data(self, field_list, stock_list, period="1d", **kwargs):
        params = dict(field_list=list(field_list), stock_list=list(stock_list), period=period)
        params.update(kwargs)
        return self.request("get_market_data", **params)

    def get_instrument_detail(self, stock_code):
        return self.request("get_instrument_detail", stock_code=stock_code)

    def get_stock_list_in_sector(self, sector_name, real_timetag=None):
        params = {"sector_name": sector_name}
        if real_timetag is not None:
            params["real_timetag"] = real_timetag
        return self.request("get_stock_list_in_sector", **params)

    def download_history_data(self, stock_code, period="1d", start_time="", end_time=""):
        return self.request("download_history_data", stock_code=stock_code, period=period,
                            start_time=start_time, end_time=end_time)

    def subscribe_quote(self, stock_code, period="tick", count=-1):
        return self.request("subscribe_quote", stock_code=stock_code, period=period, count=count)

    def unsubscribe_quote(self, subscribe_id):
        return self.request("unsubscribe_quote", subscribe_id=subscribe_id)

    def get_last_order_id(self):
        return self.request("get_last_order_id", **self._with_account({}))

    def order_stock_batch(self, orders):
        return self.request("order_stock_batch", orders=list(orders), **self._with_account({}))

    def cancel_order_stock_batch(self, cancels):
        return self.request("cancel_order_stock_batch", cancels=list(cancels), **self._with_account({}))

    def call_qmt(self, name, *args):
        return self.request("call_qmt", name=name, args=list(args))

    def query_stock_asset(self, account=None):
        return self.request("query_stock_asset", **self._with_account({"account": account} if account else {}))

    def query_stock_positions(self, account=None):
        return self.request("query_stock_positions", **self._with_account({"account": account} if account else {}))

    def query_stock_orders(self, account=None):
        return self.request("query_stock_orders", **self._with_account({"account": account} if account else {}))

    def query_stock_trades(self, account=None):
        return self.request("query_stock_trades", **self._with_account({"account": account} if account else {}))

    def order_stock(self, stock_code, order_volume, price, price_type=11, order_type=23, **kwargs):
        params = dict(stock_code=stock_code, order_volume=order_volume, price=price,
                      price_type=price_type, order_type=order_type)
        params.update(kwargs)
        return self.request("order_stock", **self._with_account(params))

    def cancel_order_stock(self, order_id, account=None):
        params = {"order_id": order_id}
        if account:
            params["account"] = account
        return self.request("cancel_order_stock", **self._with_account(params))


def self_test(host, port, account_id):
    account = StockAccount(account_id) if account_id else None
    with LiteQmtClient(host, port, account=account) as client:
        started = time.perf_counter()
        print("ping:", client.ping())
        print("ping_ms: %.2f" % ((time.perf_counter() - started) * 1000))
        print("ticks:", client.get_full_tick(["000001.SZ", "600000.SH"]))
        if account:
            print("asset:", client.query_stock_asset())
            print("positions:", client.query_stock_positions())
            print("orders:", client.query_stock_orders())
            print("trades:", client.query_stock_trades())
        print("read-only self-test complete; order/cancel were intentionally not sent")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="lite QMT bridge client")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=18765)
    parser.add_argument("--account", default="")
    args = parser.parse_args()
    self_test(args.host, args.port, args.account)
