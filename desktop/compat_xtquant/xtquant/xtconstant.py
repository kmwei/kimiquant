"""Alias ``xtquant.xtconstant`` to the KimiQuant implementation."""

import sys
from kimiquant import xtconstant as _implementation

sys.modules[__name__] = _implementation
