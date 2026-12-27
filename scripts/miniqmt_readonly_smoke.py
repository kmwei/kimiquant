# -*- coding: utf-8 -*-
"""MiniQMT-compatible read-only smoke test for a local kimiquant bridge."""

import json
import sys
import time
import urllib.request
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from kimiquant import configure, get_client, xtdata
from kimiquant.xttrader import XtQuantTrader
from kimiquant.xttype import StockAccount


# First-time users normally only need to change these two values.
WEB_URL = "http://127.0.0.1:8765"
STOCK_CODE = "000001.SZ"
TIMEOUT = 15.0


def read_json(url):
    with urllib.request.urlopen(url, timeout=5) as response:
        return json.loads(response.read().decode("utf-8"))


def compact(value):
    """Return enough information to verify an API without dumping the account."""
    if value is None:
        return "None"
    if isinstance(value, list):
        return "list, %d item(s)" % len(value)
    if isinstance(value, dict):
        keys = [str(key) for key in list(value.keys())[:8]]
        return "dict, %d item(s), keys=%s" % (len(value), keys)
    shape = getattr(value, "shape", None)
    if shape is not None:
        return "%s, shape=%s" % (type(value).__name__, tuple(shape))
    fields = getattr(value, "__dict__", None)
    if isinstance(fields, dict):
        keys = [str(key) for key in list(fields.keys())[:8]]
        return "%s, fields=%s" % (type(value).__name__, keys)
    return repr(value)[:200]


def masked(account_id):
    account_id = str(account_id)
    if len(account_id) <= 4:
        return "*" * len(account_id)
    return account_id[:2] + "*" * (len(account_id) - 4) + account_id[-2:]


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    passed = 0
    failed = 0
    skipped = 0

    def check(name, func, optional=False):
        nonlocal passed, failed, skipped
        started = time.perf_counter()
        try:
            result = func()
            elapsed = (time.perf_counter() - started) * 1000
            print("[PASS] %-18s %8.2f ms  %s" % (name, elapsed, compact(result)))
            passed += 1
            return result
        except Exception as error:
            elapsed = (time.perf_counter() - started) * 1000
            label = "SKIP" if optional else "FAIL"
            print("[%s] %-18s %8.2f ms  %s: %s" % (
                label,
                name, elapsed, type(error).__name__, error
            ))
            if optional:
                skipped += 1
            else:
                failed += 1
            return None

    print("=" * 72)
    print("kimiquant / MiniQMT read-only smoke test")
    print("No order or cancel API is called by this script.")
    print("=" * 72)

    health = check("Web health", lambda: read_json(WEB_URL + "/api/health"))
    config_result = check("Web config", lambda: read_json(WEB_URL + "/api/config"))
    if not health or not config_result or not config_result.get("ok"):
        print("\nWeb configuration is unavailable; MiniQMT tests cannot continue.")
        return 1

    web_config = config_result.get("data") or {}
    account_id = str(web_config.get("default_account_id") or "").strip()
    bridge_id = str(web_config.get("default_bridge_id") or "default").strip()
    transport = web_config.get("transport") or {}
    transport_mode = str(transport.get("mode") or "ctypes").strip()
    pipe_name = str(transport.get("pipe_name") or r"\\.\pipe\kimiquant_pipe_hub")
    if not account_id:
        print("\nNo default account is configured on the Web page.")
        return 1

    configure(
        transport=transport_mode,
        bridge_id=bridge_id,
        pipe_name=pipe_name,
        timeout=TIMEOUT,
    )
    print("\nRoute: %s / %s / account %s" % (
        transport_mode, bridge_id, masked(account_id)
    ))
    print("Symbol: %s\n" % STOCK_CODE)

    check("Full tick", lambda: xtdata.get_full_tick([STOCK_CODE]))
    check(
        "Daily bars",
        lambda: xtdata.get_market_data_ex(
            field_list=["open", "high", "low", "close", "volume"],
            stock_list=[STOCK_CODE],
            period="1d",
            count=5,
        ),
    )

    subscription = check(
        "Subscribe quote",
        lambda: xtdata.subscribe_quote(STOCK_CODE, period="tick"),
    )
    if subscription is not None:
        check("Unsubscribe quote", lambda: xtdata.unsubscribe_quote(subscription))

    account = StockAccount(account_id, "STOCK", bridge_id)
    trader = XtQuantTrader("", account=account)
    try:
        connect_result = check("Trader connect", trader.connect)
        if connect_result != 0:
            print("\nTrade channel connection failed; account queries are skipped.")
            return 1

        # Some QMT editions do not expose this optional compatibility method.
        check("Account status", trader.query_account_status, optional=True)
        check("Stock asset", lambda: trader.query_stock_asset(account))
        check("Positions", lambda: trader.query_stock_positions(account))
        check("Orders", lambda: trader.query_stock_orders(account, cancelable_only=False))
        check("Trades", lambda: trader.query_stock_trades(account))
    finally:
        try:
            trader.stop()
        except Exception:
            pass
        try:
            get_client().close()
        except Exception:
            pass

    print("\n" + "=" * 72)
    print("Result: %d passed, %d failed, %d skipped" % (passed, failed, skipped))
    print("=" * 72)
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
