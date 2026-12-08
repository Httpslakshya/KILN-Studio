"""Subprocess helpers that suppress console popup windows on Windows."""
from __future__ import annotations

import os
import subprocess
from typing import Any

_HOOK_INSTALLED = False


def windows_no_window_kwargs() -> dict[str, Any]:
    """Return subprocess keyword args to hide console windows on Windows."""
    if os.name != "nt":
        return {}
    kwargs: dict[str, Any] = {
        "creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000),
    }
    startupinfo_cls = getattr(subprocess, "STARTUPINFO", None)
    if startupinfo_cls is not None:
        si = startupinfo_cls()
        si.dwFlags |= getattr(subprocess, "STARTF_USESHOWWINDOW", 0x00000001)
        si.wShowWindow = getattr(subprocess, "SW_HIDE", 0)
        kwargs["startupinfo"] = si
    return kwargs


def merge_no_window_kwargs(kwargs: dict[str, Any] | None = None) -> dict[str, Any]:
    """Merge Windows no-window flags into an existing subprocess kwargs dict."""
    merged = dict(kwargs or {})
    if os.name != "nt":
        return merged
    no_win = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    new_console = getattr(subprocess, "CREATE_NEW_CONSOLE", 0x00000010)
    detached = getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
    flags = int(merged.get("creationflags") or 0)
    if not (flags & (no_win | new_console | detached)):
        merged["creationflags"] = flags | no_win
    if merged.get("startupinfo") is None:
        startupinfo_cls = getattr(subprocess, "STARTUPINFO", None)
        if startupinfo_cls is not None:
            si = startupinfo_cls()
            si.dwFlags |= getattr(subprocess, "STARTF_USESHOWWINDOW", 0x00000001)
            si.wShowWindow = getattr(subprocess, "SW_HIDE", 0)
            merged["startupinfo"] = si
    return merged


def install_windows_no_window_hook() -> None:
    """Prevent third-party libraries (yt-dlp, pytubefix, etc.) from flashing cmd windows on Windows."""
    global _HOOK_INSTALLED
    if os.name != "nt" or _HOOK_INSTALLED:
        return
    orig_init = subprocess.Popen.__init__
    if getattr(orig_init, "_kiln_no_window_patched", False):
        _HOOK_INSTALLED = True
        return

    def _patched_popen_init(self, *args, **kwargs):
        patched_kwargs = merge_no_window_kwargs(kwargs)
        return orig_init(self, *args, **patched_kwargs)

    _patched_popen_init._kiln_no_window_patched = True  # type: ignore[attr-defined]
    subprocess.Popen.__init__ = _patched_popen_init  # type: ignore[method-assign]
    _HOOK_INSTALLED = True
