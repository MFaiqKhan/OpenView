"""Reads the screen: through AT-SPI on Linux, through UI Automation on Windows. Same functions in both."""
import sys

if sys.platform == "win32":
    from . import a11y_windows as _impl
else:
    from . import a11y_linux as _impl

sys.modules[__name__] = _impl   # `from . import a11y` gives the module for this system
