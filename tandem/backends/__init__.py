def desktop_class():
    """The backend for the real desktop of this computer."""
    import os
    import sys
    if sys.platform == "win32":
        from .windows import WindowsDesktop
        return WindowsDesktop
    if sys.platform == "darwin":
        from .mac import MacDesktop
        return MacDesktop
    if os.environ.get("XDG_SESSION_TYPE") == "x11" or not os.environ.get("WAYLAND_DISPLAY"):
        from .x11desktop import X11Desktop
        return X11Desktop
    if "KDE" not in os.environ.get("XDG_CURRENT_DESKTOP", "KDE").upper():
        raise RuntimeError("On Wayland OpenView works with KDE Plasma only. Log out, choose the X11 (Xorg) session of your desktop, and start OpenView there.")
    from .wayland import WaylandDesktop
    return WaylandDesktop
