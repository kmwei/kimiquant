# -*- coding: utf-8 -*-
"""
kimiquant: 面向 QMT 的 xtquant 兼容层。

外部程序导入本包后，可以按常见 xtquant 方式使用：

    from kimiquant import xtdata, xtconstant
    from kimiquant.xttrader import XtQuantTrader
    from kimiquant.xttype import StockAccount
"""

from . import xtconstant, xtdata, xttrader, xttype
from . import cftrader
from .client import KimiquantError, KimiquantTimeout, configure, get_client
from .version import __version__

__all__ = [
    "xtconstant",
    "xtdata",
    "xttrader",
    "cftrader",
    "xttype",
    "configure",
    "get_client",
    "KimiquantError",
    "KimiquantTimeout",
    "__version__",
]
