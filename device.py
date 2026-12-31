"""Looks at the device the app is installed on and picks suitable settings."""
import os
import sys


def ram_gb():
    try:
        if sys.platform == "win32":
            import ctypes
            kilobytes = ctypes.c_ulonglong()
            ctypes.windll.kernel32.GetPhysicallyInstalledSystemMemory(ctypes.byref(kilobytes))
            return kilobytes.value / 1024 ** 2 or 4.0
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1024 ** 3
    except (OSError, ValueError, AttributeError):
        return 4.0


def screen():
    if sys.platform == "win32":
        import ctypes
        return ctypes.windll.user32.GetSystemMetrics(0), ctypes.windll.user32.GetSystemMetrics(1)
    return 1920, 1080


RAM, CORES = ram_gb(), os.cpu_count() or 2
ANDROID = "ANDROID_ARGUMENT" in os.environ
BIG = RAM >= 14 and not ANDROID                      # room for a larger AI model
WORKERS = 1 if ANDROID or RAM < 6 else min(3, max(1, CORES // 2))
QUALITY = "1080p" if BIG and CORES >= 8 else "720p"
