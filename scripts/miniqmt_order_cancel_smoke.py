# -*- coding: utf-8 -*-
"""Submit and immediately cancel one minimum-size order in a simulated QMT."""

import argparse
import json
import sys
import time
import urllib.request
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from kimiquant import configure, get_client, xtdata
from kimiquant.xtconstant import FIX_PRICE, STOCK_BUY
from kimiquant.xttrader import XtQuantTrader
from kimiquant.xttype import StockAccount


CANCEL_ACCEPTED_STATUSES = {51, 52, 53, 54}
CANCELED_STATUSES = {53, 54}
FINISHED_STATUSES = {53, 54, 56, 57}


def read_json(url):
    with urllib.request.urlopen(url, timeout=5) as response:
        return json.loads(response.read().decode("utf-8"))


def field(obj, *names):
    for name in names:
        value = obj.get(name) if isinstance(obj, dict) else getattr(obj, name, None)
        if value not in (None, ""):
            return value
    return None


def find_order(trader, account, order_id, remark, timeout=5.0):
    deadline = time.monotonic() + timeout
    while True:
        for order in trader.query_stock_orders(account, cancelable_only=False) or []:
            candidate_id = field(order, "order_id", "m_nOrderID", "m_strOrderID")
            candidate_remark = field(order, "order_remark", "m_strRemark", "m_strOrderRemark")
            if str(candidate_id) == str(order_id) or str(candidate_remark) == remark:
                return order
        if time.monotonic() >= deadline:
            return None
        time.sleep(0.05)


def status_number(order):
    value = field(order, "order_status", "m_nOrderStatus")
    try:
        return int(value)
    except (TypeError, ValueError):
        return -1


def order_brief(order):
    if order is None:
        return "not found"
    return "id=%s status=%s traded=%s message=%s" % (
        field(order, "order_id", "m_nOrderID", "m_strOrderID"),
        status_number(order),
        field(order, "traded_volume", "m_nTradedVolume") or 0,
        field(order, "status_msg", "m_strStatusMsg", "m_strErrorMsg") or "",
    )


def limit_down_price(last_close):
    value = Decimal(str(last_close)) * Decimal("0.90")
    return float(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true", help="actually submit and cancel the order")
    parser.add_argument("--web-url", default="http://127.0.0.1:8765")
    parser.add_argument("--stock-code", default="000001.SZ")
    parser.add_argument("--volume", type=int, default=100)
    return parser.parse_args()


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    args = parse_args()
    config_result = read_json(args.web_url.rstrip("/") + "/api/config")
    web_config = config_result.get("data") if config_result.get("ok") else None
    if not isinstance(web_config, dict):
        raise RuntimeError("Web configuration is unavailable")

    account_id = str(web_config.get("default_account_id") or "").strip()
    bridge_id = str(web_config.get("default_bridge_id") or "default").strip()
    account_key = "default:STOCK:%s" % account_id
    account_config = (web_config.get("account_configs") or {}).get(account_key) or {}
    qmt_dir = str(account_config.get("qmt_dir") or "")
    if not account_id:
        raise RuntimeError("No default account is configured")
    if "模拟" not in qmt_dir:
        raise RuntimeError("Safety check failed: QMT path is not marked as a simulator: %s" % qmt_dir)
    if args.volume != 100:
        raise RuntimeError("This smoke test only permits the minimum volume of 100 shares")

    transport = web_config.get("transport") or {}
    configure(
        transport=str(transport.get("mode") or "ctypes"),
        bridge_id=bridge_id,
        pipe_name=str(transport.get("pipe_name") or r"\\.\pipe\kimiquant_pipe_hub"),
        timeout=15,
    )

    tick_map = xtdata.get_full_tick([args.stock_code]) or {}
    tick = tick_map.get(args.stock_code) or {}
    last_close = field(tick, "lastClose", "last_close")
    if not last_close or float(last_close) <= 0:
        raise RuntimeError("Cannot determine last close for a safe limit price")
    price = limit_down_price(last_close)
    remark = "kimiquant_oc_%d" % int(time.time() * 1000)

    print("QMT: %s" % qmt_dir)
    print("Order preview: BUY %s x %d @ %.2f (last close %.2f)" % (
        args.stock_code, args.volume, price, float(last_close)
    ))
    if not args.execute:
        print("Preview only. Add --execute to submit and immediately cancel this simulator order.")
        return 0

    account = StockAccount(account_id, "STOCK", bridge_id)
    trader = XtQuantTrader("", account=account)
    order_id = None
    cancel_id = None
    cancel_confirmed = False
    try:
        if trader.connect() != 0:
            raise RuntimeError("Trader connection failed: %s" % trader.last_connect_error)

        started = time.perf_counter()
        order_id = trader.order_stock(
            account,
            args.stock_code,
            STOCK_BUY,
            args.volume,
            FIX_PRICE,
            price,
            "kimiquant_order_cancel_smoke",
            remark,
        )
        order_ms = (time.perf_counter() - started) * 1000
        if order_id in (None, "", 0, "0", -1, "-1"):
            raise RuntimeError("Order was rejected, result=%r" % (order_id,))
        print("[PASS] order_stock: id=%s, %.2f ms" % (order_id, order_ms))

        before_cancel = find_order(trader, account, order_id, remark)
        print("[PASS] order query: %s" % order_brief(before_cancel))
        if before_cancel is not None and status_number(before_cancel) in FINISHED_STATUSES:
            raise RuntimeError("Order finished before cancellation: %s" % order_brief(before_cancel))
        # Big QMT's cancel() expects its string order reference on this runtime,
        # while order_stock() returns the MiniQMT-compatible numeric order ID.
        cancel_id = field(before_cancel, "m_strOrderRef", "m_strOrderID", "order_id") or order_id

        started = time.perf_counter()
        cancel_result = trader.cancel_order_stock(account, cancel_id)
        cancel_ms = (time.perf_counter() - started) * 1000
        if cancel_result not in (0, "0", True):
            raise RuntimeError("Cancel request failed, result=%r" % (cancel_result,))
        print("[PASS] cancel_order_stock: result=%s, %.2f ms" % (cancel_result, cancel_ms))

        after_cancel = find_order(trader, account, order_id, remark)
        deadline = time.monotonic() + 5.0
        while after_cancel is not None and status_number(after_cancel) not in CANCEL_ACCEPTED_STATUSES:
            if time.monotonic() >= deadline:
                break
            time.sleep(0.05)
            after_cancel = find_order(trader, account, order_id, remark, timeout=0)
        cancel_status = status_number(after_cancel)
        cancel_confirmed = after_cancel is not None and cancel_status in CANCEL_ACCEPTED_STATUSES
        cancel_stage = "final" if cancel_status in CANCELED_STATUSES else "accepted, pending final status"
        print("[%s] cancel verification (%s): %s" % (
            "PASS" if cancel_confirmed else "FAIL", cancel_stage, order_brief(after_cancel)
        ))
        return 0 if cancel_confirmed else 1
    finally:
        if order_id not in (None, "", 0, "0", -1, "-1") and not cancel_confirmed:
            try:
                result = trader.cancel_order_stock(account, cancel_id or order_id)
                print("[SAFETY] fallback cancel result=%r for order %s" % (result, order_id))
            except Exception as error:
                print("[SAFETY] fallback cancel failed for order %s: %s" % (order_id, error))
        try:
            trader.stop()
        except Exception:
            pass
        try:
            get_client().close()
        except Exception:
            pass


if __name__ == "__main__":
    raise SystemExit(main())
