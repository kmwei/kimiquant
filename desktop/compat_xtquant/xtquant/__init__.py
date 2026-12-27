"""xtquant-compatible entry point backed by the local KimiQuant Bridge."""

import sys

from kimiquant import __version__
from kimiquant import xtconstant, xtdata, xttrader, xttype
from kimiquant import configure

# Installed desktop shim uses only the manual extreme-mode pipe, never web routing.
configure(transport="ctypes", pipe_name=r"\\.\pipe\kimiquant_desktop_extreme", bridge_id="default")

KIMIQUANT_COMPAT = True
KIMIQUANT_PRODUCT = "KimiQuant Bridge"

# Reuse the tested implementation modules instead of maintaining wrappers.
sys.modules.setdefault(__name__ + ".xtdata", xtdata)
sys.modules.setdefault(__name__ + ".xtconstant", xtconstant)
sys.modules.setdefault(__name__ + ".xttrader", xttrader)
sys.modules.setdefault(__name__ + ".xttype", xttype)

__all__ = ["xtdata", "xtconstant", "xttrader", "xttype", "__version__"]
