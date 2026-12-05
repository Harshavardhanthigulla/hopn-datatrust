"""Measure a realistic near-5-MB synthetic file without saving uploaded content."""
import ctypes
import hashlib
import io
import json
import platform
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.quality import analyse, MAX_BYTES, MAX_CELLS, MAX_COLUMNS, MAX_ROWS


def peak_memory_mb():
    """Use OS peak resident memory, including native allocations that tracemalloc misses."""
    if sys.platform == "win32":
        class Counters(ctypes.Structure):
            _fields_ = [("cb", ctypes.c_ulong), ("faults", ctypes.c_ulong)] + [
                (name, ctypes.c_size_t) for name in ("peak", "working", "paged_peak", "paged", "nonpaged_peak", "nonpaged", "pagefile", "pagefile_peak")]
        counters = Counters()
        counters.cb = ctypes.sizeof(counters)
        kernel = ctypes.WinDLL("kernel32")
        kernel.GetCurrentProcess.restype = ctypes.c_void_p
        psapi = ctypes.WinDLL("psapi")
        psapi.GetProcessMemoryInfo.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong]
        if psapi.GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
            return round(counters.peak / 1024**2, 1)
        return None
    import resource
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return round(peak / (1024**2 if sys.platform == "darwin" else 1024), 1)


def main():
    """Use 40k by 8 realistic records so the byte limit is exercised within all dimension limits."""
    import csv
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["id", "full_name", "email", "signup_date", "country", "city", "amount", "notes"])
    for i in range(40000):
        name = hashlib.sha256(f"synthetic-{i}".encode()).hexdigest()[:32]
        writer.writerow([f"{i:06}", name, f"person{i:05}@example.com", "2026-01-15", "Germany", "Berlin", "120.50", "synthetic record " + "x" * 12])
    raw = output.getvalue().encode()
    assert 4.8 * 1024**2 <= len(raw) <= MAX_BYTES
    assert 40000 <= MAX_ROWS and 8 <= MAX_COLUMNS and 320000 <= MAX_CELLS
    start = time.perf_counter()
    result = analyse(raw)
    analysis_seconds = time.perf_counter() - start
    response = json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode()
    print(json.dumps({"platform": platform.platform(), "python": platform.python_version(),
                      "input_bytes": len(raw), "rows": 40000, "columns": 8, "cells": 320000,
                      "analysis_seconds": round(analysis_seconds, 3), "response_bytes": len(response),
                      "peak_process_memory_mb": peak_memory_mb(), "score": result["score"]}, indent=2))


if __name__ == "__main__":
    main()
