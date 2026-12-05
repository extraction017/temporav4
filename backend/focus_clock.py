"""Clocks for measuring a focus session independently of browser activity."""

import ctypes
import sys
import time
from typing import NamedTuple


class Reading(NamedTuple):
    wall_ms: int
    awake_ms: int
    uptime_ms: int | None


if sys.platform == "win32":
    kernel = ctypes.WinDLL("kernel32")
    kernel.QueryUnbiasedInterruptTime.argtypes = [ctypes.POINTER(ctypes.c_ulonglong)]
    kernel.QueryUnbiasedInterruptTime.restype = ctypes.c_int
    kernel.GetTickCount64.argtypes = []
    kernel.GetTickCount64.restype = ctypes.c_ulonglong

    def measure():
        ticks = ctypes.c_ulonglong()
        if not kernel.QueryUnbiasedInterruptTime(ctypes.byref(ticks)):
            raise RuntimeError("The Windows focus clock is unavailable.")
        return Reading(time.time_ns() // 1_000_000, ticks.value // 10_000, kernel.GetTickCount64())

else:
    def measure():
        uptime = time.clock_gettime_ns(time.CLOCK_BOOTTIME) // 1_000_000 if hasattr(time, "CLOCK_BOOTTIME") else None
        return Reading(time.time_ns() // 1_000_000, time.monotonic_ns() // 1_000_000, uptime)
