"""Bounded, read-only host telemetry. No subprocesses or optional packages."""

import ctypes
import os
import shutil
import threading
import time
from pathlib import Path


class SystemMonitor:
    def __init__(self):
        self._lock = threading.Lock()
        self._cached = None
        self._sampled = 0.0
        self._cpu = None

    @staticmethod
    def _windows():
        from ctypes import wintypes

        class MemoryStatus(ctypes.Structure):
            _fields_ = [('length', wintypes.DWORD), ('load', wintypes.DWORD),
                        *[(name, ctypes.c_ulonglong) for name in
                          ('total', 'available', 'total_page', 'available_page', 'total_virtual', 'available_virtual', 'extended')]]

        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        memory = MemoryStatus()
        memory.length = ctypes.sizeof(memory)
        kernel.GlobalMemoryStatusEx.argtypes = [ctypes.POINTER(MemoryStatus)]
        kernel.GlobalMemoryStatusEx.restype = wintypes.BOOL
        if not kernel.GlobalMemoryStatusEx(ctypes.byref(memory)):
            raise OSError('Memory sample unavailable')
        idle, system, user = wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME()
        kernel.GetSystemTimes.argtypes = [ctypes.POINTER(wintypes.FILETIME)] * 3
        kernel.GetSystemTimes.restype = wintypes.BOOL
        cpu = None
        if kernel.GetSystemTimes(ctypes.byref(idle), ctypes.byref(system), ctypes.byref(user)):
            value = lambda item: (item.dwHighDateTime << 32) | item.dwLowDateTime
            cpu = (value(idle), value(system) + value(user))
        kernel.GetTickCount64.restype = ctypes.c_ulonglong
        return memory.total, memory.available, kernel.GetTickCount64() // 1000, cpu

    def snapshot(self):
        with self._lock:
            now = time.monotonic()
            if self._cached is not None and now - self._sampled < 2:
                return dict(self._cached)
            result = dict(sampled_at=time.time(), cpu_percent=None, memory_total_bytes=None,
                          memory_available_bytes=None, disk_total_bytes=None, disk_free_bytes=None,
                          uptime_seconds=None, gpu_percent=None)
            try:
                disk = shutil.disk_usage(Path(__file__).resolve().anchor)
                result.update(disk_total_bytes=disk.total, disk_free_bytes=disk.free)
            except OSError:
                pass
            if os.name == 'nt':
                try:
                    total, available, uptime, cpu = self._windows()
                    result.update(memory_total_bytes=total, memory_available_bytes=available, uptime_seconds=uptime)
                    if cpu and self._cpu:
                        elapsed = cpu[1] - self._cpu[1]
                        idle = cpu[0] - self._cpu[0]
                        if elapsed > 0 and 0 <= idle <= elapsed:
                            result['cpu_percent'] = round(100 * (1 - idle / elapsed), 1)
                    self._cpu = cpu
                except (OSError, AttributeError):
                    pass
            self._cached, self._sampled = result, now
            return dict(result)
