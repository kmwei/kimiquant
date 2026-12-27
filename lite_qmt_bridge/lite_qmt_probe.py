# coding: utf-8
"""Direct QMT account-query probe.  This file never places an order."""

import json
import os
import time


ACCOUNT_ID = "62275766"
ACCOUNT_TYPE = "stock"
_ran = False


def _plain(value):
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _plain(item) for key, item in value.items()}
    data = {}
    for name in dir(value):
        if name.startswith("_"):
            continue
        try:
            item = getattr(value, name)
            if not callable(item):
                data[name] = _plain(item)
        except Exception:
            pass
    return data or repr(value)


def _write(label, value):
    text = "%s\n%s\n" % (label, json.dumps(_plain(value), ensure_ascii=False, default=str, indent=2))
    print(text)
    try:
        folder = os.path.dirname(os.path.abspath(__file__))
        with open(os.path.join(folder, "lite_qmt_probe_raw.log"), "a") as handle:
            handle.write("[%s]\n%s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), text))
    except Exception:
        pass


def init(ContextInfo):
    global _ran
    if _ran:
        return
    _ran = True
    print("[lite_qmt_probe] direct query started account=%s type=%s" % (ACCOUNT_ID, ACCOUNT_TYPE))
    for label, detail_type in (
        ("ASSET", "account"),
        ("POSITIONS", "position"),
        ("ORDERS", "order"),
        ("TRADES", "deal"),
    ):
        try:
            value = get_trade_detail_data(ACCOUNT_ID, ACCOUNT_TYPE, detail_type)
            _write(label, value)
        except Exception as error:
            _write(label + " ERROR", repr(error))
    print("[lite_qmt_probe] direct query finished")


def handlebar(ContextInfo):
    pass

