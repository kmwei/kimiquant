"""Tiny QMT-side bridge.

Copy this file into the QMT strategy directory and run it as a strategy.
It exposes a persistent localhost JSON-lines socket.  No third-party package
is required and the QMT process remains the only process touching QMT APIs.
"""

from __future__ import print_function

import json
import inspect
import os
import socket
import threading
import time
import datetime as dt


HOST = "127.0.0.1"
PORT = 18765
MAX_LINE = 4 * 1024 * 1024

_context = None
_server = None
_qmt_globals = {}
_account_cache = {}


def _log(message):
    """Leave a file-level diagnostic when QMT hides strategy stdout."""
    try:
        folder = os.path.dirname(os.path.abspath(__file__))
    except Exception:
        folder = os.getcwd()
    try:
        with open(os.path.join(folder, "lite_qmt_startup.log"), "a") as handle:
            handle.write("%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), message))
    except Exception:
        pass
    try:
        print("[lite_qmt] %s" % message)
    except Exception:
        pass


def _call(name, *args):
    """Find a QMT API on ContextInfo first, then in the strategy globals."""
    func = getattr(_context, name, None) if _context is not None else None
    if func is None:
        func = _qmt_globals.get(name)
    if func is None:
        func = globals().get(name)
    if func is None:
        raise RuntimeError("QMT API is unavailable: %s" % name)
    return func(*args)


def _account(params):
    account = params.get("account") or {}
    return str(account.get("account_id") or params.get("account_id") or ""), str(
        account.get("account_type") or params.get("account_type") or "STOCK"
    ).lower()


def _json_default(value):
    try:
        return value.item()
    except Exception:
        pass
    try:
        to_dict = getattr(value, "to_dict", None)
        if callable(to_dict):
            return to_dict()
    except Exception:
        pass
    if isinstance(value, (bytes, bytearray)):
        return value.decode("utf-8", "replace")
    if hasattr(value, "__dict__"):
        data = dict(vars(value))
        if data:
            return data
    data = {}
    try:
        for name in dir(value):
            if name.startswith("_"):
                continue
            try:
                item = getattr(value, name)
                if not callable(item):
                    data[name] = item
            except Exception:
                pass
    except Exception:
        pass
    if data:
        return data
    return str(value)


def _query_detail(params, kind):
    account_id, account_type = _account(params)
    # QMT exposes this as a strategy-global function in some builds.  Prefer
    # it over ContextInfo.get_trade_detail_data for compatibility.
    func = _qmt_globals.get("get_trade_detail_data") or globals().get("get_trade_detail_data")
    if func is None:
        func = getattr(_context, "get_trade_detail_data", None) if _context is not None else None
    context_func = getattr(_context, "get_trade_detail_data", None) if _context is not None else None
    if func is None and context_func is None:
        raise RuntimeError("QMT API is unavailable: get_trade_detail_data")
    detail = kind.lower()
    variants = [
        (account_type, detail),
        (account_type.upper(), detail.upper()),
        (detail, account_type),
        (detail.upper(), account_type.upper()),
    ]
    last_error = None
    first_empty = None
    for candidate in (func, context_func):
        if candidate is None or candidate is context_func and candidate is func:
            continue
        for type_name, detail_name in variants:
            try:
                result = candidate(account_id, type_name, detail_name)
                if result:
                    return result
                if first_empty is None:
                    first_empty = result
            except TypeError:
                try:
                    result = candidate(account_id, type_name, detail_name, "")
                    if result:
                        return result
                    if first_empty is None:
                        first_empty = result
                except Exception as error:
                    last_error = error
            except Exception as error:
                last_error = error
    if first_empty is not None:
        return first_empty
    raise last_error or RuntimeError("get_trade_detail_data failed")


def _last_order_id(params):
    account_id, account_type = _account(params)
    func = _qmt_globals.get("get_last_order_id") or globals().get("get_last_order_id")
    if func is None:
        func = getattr(_context, "get_last_order_id", None) if _context is not None else None
    if func is None:
        return None
    try:
        return func(account_id, account_type, "order")
    except TypeError:
        try:
            return func(account_id, account_type, "order", params.get("strategy_name") or "")
        except Exception:
            return None
    except Exception:
        return None


def _configured_account():
    candidates = []
    try:
        folder = os.path.dirname(os.path.abspath(__file__))
        candidates.append(os.path.join(os.path.dirname(folder), "kimiquant_bridge_config.json"))
    except Exception:
        pass
    candidates.append(os.path.join(os.getcwd(), "kimiquant_bridge_config.json"))
    for path in candidates:
        try:
            with open(path, "r") as handle:
                data = json.load(handle)
            account_id = str(data.get("account_id") or "").strip()
            account_type = str(data.get("account_type") or "STOCK").strip()
            if account_id:
                return account_id, account_type
        except Exception:
            pass
    for name in ("account_id", "accountid", "m_strAccountID"):
        value = getattr(_context, name, None) if _context is not None else None
        if value:
            return str(value), "STOCK"
    return "", "STOCK"


def _prime_account_cache():
    account_id, account_type = _configured_account()
    func = _qmt_globals.get("get_trade_detail_data") or globals().get("get_trade_detail_data")
    if not account_id or func is None:
        _log("account cache skipped account=%s function=%s" % (account_id, bool(func)))
        return
    for kind in ("account", "position", "order", "deal"):
        try:
            result = func(account_id, account_type.lower(), kind)
            if result:
                _account_cache[(account_id, account_type.lower(), kind)] = result
                _log("account cache primed kind=%s rows=%s" % (kind, len(result)))
        except Exception as error:
            _log("account cache failed kind=%s error=%s" % (kind, error))


def _call_optional(name, args=(), fallback=None):
    try:
        return _call(name, *args)
    except RuntimeError:
        if fallback is not None:
            return fallback()
        raise


def _market_data(params):
    func = getattr(_context, "get_market_data", None) if _context is not None else None
    if func is None:
        func = globals().get("get_market_data")
    if func is None:
        return _dispatch("get_market_data_ex", params)
    args = (
        params.get("field_list") or [], params.get("stock_list") or [],
        params.get("start_time") or "", params.get("end_time") or "",
        params.get("skip_paused", False), params.get("period") or "1d",
        params.get("dividend_type") or "none", params.get("count", -1),
    )
    return func(*args)


def _batch(params, method):
    rows = params.get("orders") if method == "order_stock" else params.get("cancels")
    if not isinstance(rows, (list, tuple)) or not rows:
        raise ValueError("orders/cancels must be a non-empty list")
    result = []
    for row in rows:
        item = dict(row)
        if params.get("account") and "account" not in item:
            item["account"] = params.get("account")
        result.append(_dispatch(method, item))
    return result


def _dispatch(method, params):
    if method == "ping":
        return {"pong": True, "time": time.time(), "port": PORT}
    if method == "get_full_tick":
        return _call("get_full_tick", params.get("code_list") or [])
    if method == "get_market_data_ex":
        return _call(
            "get_market_data_ex",
            params.get("field_list") or [],
            params.get("stock_list") or [],
            params.get("period") or "1d",
            params.get("start_time") or "",
            params.get("end_time") or "",
            params.get("count", -1),
            params.get("dividend_type") or "none",
            params.get("fill_data", True),
        )
    if method == "get_market_data":
        return _market_data(params)
    if method == "get_instrument_detail":
        return _call("get_instrument_detail", params.get("stock_code") or params.get("code") or "")
    if method == "get_stock_list_in_sector":
        args = (params.get("sector_name") or "",)
        if params.get("real_timetag") is not None:
            args += (params.get("real_timetag"),)
        return _call("get_stock_list_in_sector", *args)
    if method in ("download_history_data", "download_history_data2"):
        name = method
        args = (params.get("stock_code") or params.get("stock_list") or "", params.get("period") or "1d",
                params.get("start_time") or "", params.get("end_time") or "")
        if name.endswith("2"):
            args += (params.get("incrementally", False),)
        return _call(name, *args)
    if method == "subscribe_quote":
        return _call("subscribe_quote", params.get("stock_code") or params.get("code") or "",
                     params.get("period") or "tick", params.get("count", -1))
    if method == "unsubscribe_quote":
        return _call("unsubscribe_quote", params.get("subscribe_id"))
    if method == "get_last_order_id":
        return _last_order_id(params)
    if method == "order_stock_batch":
        return _batch(params, "order_stock")
    if method == "cancel_order_stock_batch":
        return _batch(params, "cancel_order_stock")
    if method == "call_qmt":
        name = str(params.get("name") or "").strip()
        if name in ("passorder", "cancel"):
            raise ValueError("call_qmt does not expose raw trade functions")
        args = params.get("args") or []
        if not isinstance(args, (list, tuple)):
            raise ValueError("args must be a list")
        return _call(name, *args)
    if method == "query_stock_asset":
        kind = "account"
        result = _query_detail(params, kind)
        return result or _account_cache.get((_account(params)[0], _account(params)[1], kind), [])
    if method == "query_stock_positions":
        kind = "position"
        result = _query_detail(params, kind)
        return result or _account_cache.get((_account(params)[0], _account(params)[1], kind), [])
    if method == "query_stock_orders":
        kind = "order"
        rows = _query_detail(params, kind)
        rows = rows or _account_cache.get((_account(params)[0], _account(params)[1], kind), [])
        return rows
    if method == "query_stock_trades":
        kind = "deal"
        result = _query_detail(params, kind)
        return result or _account_cache.get((_account(params)[0], _account(params)[1], kind), [])
    if method == "order_stock":
        account_id, _ = _account(params)
        order_type = params.get("order_type", 23)
        args = (
            order_type,
            params.get("qmt_order_type", 1101),
            account_id,
            params.get("stock_code") or params.get("code") or "",
            params.get("price_type", 11),
            params.get("price", 0),
            params.get("order_volume") or params.get("volume") or 0,
            params.get("strategy_name") or "lite_qmt",
            params.get("quick_trade", 2),
            params.get("order_remark") or "lite_qmt",
        )
        try:
            result = _call("passorder", *(args + (_context,)))
        except TypeError:
            result = _call("passorder", *args)
        order_id = None
        if isinstance(result, (int, str)) and str(result).strip() not in ("", "0", "-1"):
            order_id = result
        if order_id is None:
            try:
                order_id = _last_order_id(params)
            except Exception:
                order_id = None
        return {"request_result": result, "order_id": order_id}
    if method == "cancel_order_stock":
        account_id, account_type = _account(params)
        order_id = str(params.get("order_id") or params.get("order_sysid") or "")
        try:
            result = _call("cancel", order_id, account_id, account_type, _context)
        except TypeError:
            result = _call("cancel", order_id, account_id, account_type)
        return {"request_result": result, "order_id": order_id}
    raise ValueError("unsupported method: %s" % method)


class LiteQmtServer(object):
    def __init__(self, context, host=HOST, port=PORT):
        self.context = context
        self.host = host
        self.port = int(port)
        self._stop = threading.Event()
        self._listener = None
        self._thread = None
        self._scheduled_key = None
        self._clients = []

    def start(self):
        global _context
        _context = self.context
        if self._thread and self._thread.is_alive():
            return
        self._listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._listener.bind((self.host, self.port))
        self._listener.listen(8)
        self._listener.setblocking(False)
        scheduler = getattr(self.context, "schedule_run", None)
        if callable(scheduler):
            try:
                self._scheduled_key = scheduler(
                    self._poll_callback,
                    dt.datetime.now() + dt.timedelta(milliseconds=50),
                    repeat_times=-1,
                    interval=dt.timedelta(milliseconds=20),
                    name="lite_qmt_bridge_poll",
                )
                _log("qmt poll scheduled key=%s" % self._scheduled_key)
            except Exception as error:
                _log("qmt poll schedule failed: %s" % error)
        if self._scheduled_key is None:
            self._listener.settimeout(0.5)
            self._thread = threading.Thread(target=self._accept_loop, name="lite-qmt-bridge")
            self._thread.daemon = True
            self._thread.start()
        _log("listening on %s:%s" % (self.host, self.port))

    def stop(self):
        self._stop.set()
        if self._scheduled_key is not None:
            cancel = getattr(self.context, "cancel_schedule_run", None)
            if callable(cancel):
                try:
                    cancel(self._scheduled_key)
                except Exception:
                    pass
            self._scheduled_key = None
        for conn in self._clients:
            try:
                conn.close()
            except Exception:
                pass
        self._clients = []
        if self._listener:
            try:
                self._listener.close()
            except Exception:
                pass
        self._listener = None

    def _poll_callback(self, *args, **kwargs):
        self.poll()

    def poll(self):
        if self._listener is None or self._stop.is_set():
            return
        while True:
            try:
                conn, _ = self._listener.accept()
                conn.setblocking(False)
                self._clients.append([conn, b""])
                _log("client accepted")
            except (BlockingIOError, OSError):
                break
        active = []
        for conn, buffer in self._clients:
            try:
                while True:
                    chunk = conn.recv(65536)
                    if not chunk:
                        conn.close()
                        break
                    buffer += chunk
                    while b"\n" in buffer:
                        raw, buffer = buffer.split(b"\n", 1)
                        if raw.strip():
                            response = self._handle(raw)
                            conn.sendall(response + b"\n")
                            _log("response sent bytes=%s" % len(response))
                    if len(chunk) < 65536:
                        break
                else:
                    continue
            except BlockingIOError:
                active.append([conn, buffer])
            except (OSError, IOError):
                try:
                    conn.close()
                except Exception:
                    pass
            else:
                if conn.fileno() >= 0:
                    active.append([conn, buffer])
        self._clients = active

    def _accept_loop(self):
        _log("accept loop started")
        while not self._stop.is_set():
            try:
                conn, _ = self._listener.accept()
            except socket.timeout:
                continue
            except (OSError, IOError) as error:
                _log("accept failed: %s" % error)
                break
            _log("client accepted")
            worker = threading.Thread(target=self._client_loop, args=(conn,))
            worker.daemon = True
            worker.start()

    def _client_loop(self, conn):
        buffer = b""
        try:
            _log("client loop started")
            while not self._stop.is_set():
                chunk = conn.recv(65536)
                if not chunk:
                    break
                _log("request received bytes=%s" % len(chunk))
                buffer += chunk
                if len(buffer) > MAX_LINE:
                    raise ValueError("request is too large")
                while b"\n" in buffer:
                    raw, buffer = buffer.split(b"\n", 1)
                    if not raw.strip():
                        continue
                    response = self._handle(raw)
                    conn.sendall(response + b"\n")
                    _log("response sent bytes=%s" % len(response))
        except (OSError, IOError):
            _log("client socket closed")
        finally:
            try:
                conn.close()
            except Exception:
                pass

    def _handle(self, raw):
        request_id = None
        try:
            request = json.loads(raw.decode("utf-8"))
            request_id = request.get("id")
            result = _dispatch(str(request.get("method") or ""), request.get("params") or {})
            payload = {"id": request_id, "ok": True, "result": result}
        except Exception as error:
            _log("request failed method=%s error=%s" % (request_id, error))
            payload = {"id": request_id, "ok": False, "error": str(error)}
        return json.dumps(payload, ensure_ascii=True, default=_json_default, separators=(",", ":")).encode("utf-8")


def init(ContextInfo):
    """QMT strategy entrypoint.  QMT calls this automatically on startup."""
    global _server, _qmt_globals
    _log("init called")
    try:
        frame = inspect.currentframe()
        caller = frame.f_back if frame is not None else None
        if caller is not None:
            _qmt_globals = caller.f_globals
            _log("qmt globals captured=%s" % bool(_qmt_globals.get("get_trade_detail_data")))
        _prime_account_cache()
        if _server is None:
            _server = LiteQmtServer(ContextInfo)
            _server.start()
    except Exception as error:
        _log("init failed: %s" % error)
        raise


def after_init(ContextInfo):
    init(ContextInfo)


def handlebar(ContextInfo):
    if _server is None:
        init(ContextInfo)


def stop(ContextInfo):
    global _server
    if _server is not None:
        _server.stop()
        _server = None
