"""Alias ``xtquant.xttrader`` to the KimiQuant implementation."""

import sys
from kimiquant import xttrader as _implementation

sys.modules[__name__] = _implementation
