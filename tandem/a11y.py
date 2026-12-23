"""Reads the screen: through AT-SPI on Linux, through UI Automation on Windows, through AXUIElement on the Mac. Same functions in all."""
import sys

if sys.platform == "win32":
    from . import a11y_windows as _impl
elif sys.platform == "darwin":
    from . import a11y_mac as _impl
else:
    from . import a11y_linux as _impl

sys.modules[__name__] = _impl   # `from . import a11y` gives the module for this system
