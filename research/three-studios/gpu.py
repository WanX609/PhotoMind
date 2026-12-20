"""Read Windows GPU counters during a trial, keeping only matched PIDs in the record."""

import ctypes as ct
import re
import time
from ctypes import wintypes


class Value(ct.Structure):
    _fields_ = [("status", wintypes.DWORD), ("reading", ct.c_double)]


class Item(ct.Structure):
    _fields_ = [("name", wintypes.LPWSTR), ("value", Value)]


class Gpu:
    def __init__(self):
        self.dll = ct.WinDLL("pdh")
        self.handle = ct.c_void_p()
        if self.dll.PdhOpenQueryW(None, 0, ct.byref(self.handle)):
            raise OSError("Cannot open Windows GPU counters")
        self.keys = {}
        for key, path in (
            ("engine", r"\GPU Engine(*)\Utilization Percentage"),
            ("dedicated", r"\GPU Process Memory(*)\Dedicated Usage"),
            ("shared", r"\GPU Process Memory(*)\Shared Usage"),
        ):
            counter = ct.c_void_p()
            if not self.dll.PdhAddEnglishCounterW(self.handle, path, 0, ct.byref(counter)):
                self.keys[key] = counter
        self.dll.PdhCollectQueryData(self.handle)

    def rows(self, counter):
        size, count = wintypes.DWORD(), wintypes.DWORD()
        fetch = self.dll.PdhGetFormattedCounterArrayW
        fetch(counter, 0x200, ct.byref(size), ct.byref(count), None)
        if size.value <= 0:
            return
        buf = ct.create_string_buffer(size.value + 8192)
        size.value = len(buf)
        if fetch(counter, 0x200, ct.byref(size), ct.byref(count), buf):
            return
        for item in ct.cast(buf, ct.POINTER(Item))[: count.value]:
            if item.value.status not in (0, 1):
                continue
            hit = re.match(r"pid_(\d+)_", item.name or "")
            if hit:
                yield int(hit[1]), item.value.reading

    def snapshot(self):
        if self.dll.PdhCollectQueryData(self.handle):
            return None
        data = {}
        for key, counter in self.keys.items():
            values = {}
            for pid, value in self.rows(counter):
                values[pid] = (
                    max(values.get(pid, 0), value)
                    if key == "engine"
                    else values.get(pid, 0) + value
                )
            data[key] = values
        return time.time(), data

    def close(self):
        self.dll.PdhCloseQuery(self.handle)


def scope(samples, runs):
    scoped = []
    for now, data in samples:
        for run in runs:
            delta = now - run["epoch"]
            if 0 <= delta <= run["duration"] and run["samples"]:
                pids = min(run["samples"], key=lambda s: abs(s[0] - delta))[-1]
                found = {"epoch": now, "stage": run["stage"]}
                for key, d in data.items():
                    matched = [d[pid] for pid in pids if pid in d]
                    found[key] = (
                        (max(matched) if key == "engine" else sum(matched)) if matched else None
                    )
                    found[key + "_system"] = (
                        (max(d.values()) if key == "engine" else sum(d.values())) if d else None
                    )
                scoped.append(found)
    return scoped
