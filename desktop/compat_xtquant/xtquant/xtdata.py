"""Alias ``xtquant.xtdata`` to the KimiQuant implementation."""

import sys
from kimiquant import xtdata as _implementation

sys.modules[__name__] = _implementation
