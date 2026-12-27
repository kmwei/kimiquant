"""Alias ``xtquant.xttype`` to the KimiQuant implementation."""

import sys
from kimiquant import xttype as _implementation

sys.modules[__name__] = _implementation
