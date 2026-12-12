"""Reuse one successful P3 evidence calculation within one immutable export run.

Every reuse rehashes the closed evidence files, including absent optional files.
No result survives the context and failed validation is never memoized.
"""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
import time

from .util import json_bytes, sha256_bytes, sha256_file


@contextmanager
def reuse_complete_slot_evidence(contract):
    original = contract._load_complete_slot_evidence
    cache = {}
    stats = {"fullCalculations": 0, "reusedCalculations": 0, "rehashSeconds": 0.0}

    def snapshot(job, slot):
        paths = contract._expected_slot_paths(job, slot)
        source = next(row for row in job["sourceAuthorities"] if row["id"] == slot["sourceAuthorityId"])
        paths = {key: value for key, value in paths.items() if key not in {"root", "evidence"}}
        paths["frozenSource"] = Path(source["sourceBlend"])
        return tuple((key, str(path), sha256_file(path) if path.is_file() else None)
                     for key, path in sorted(paths.items()))

    def load(job, slot):
        key = sha256_bytes(json_bytes({"job": job, "slot": slot}))
        started = time.perf_counter()
        before = snapshot(job, slot)
        stats["rehashSeconds"] += time.perf_counter() - started
        previous = cache.get(key)
        if previous is not None and previous[0] == before:
            stats["reusedCalculations"] += 1
            return previous[1]
        result = original(job, slot)
        started = time.perf_counter()
        after = snapshot(job, slot)
        stats["rehashSeconds"] += time.perf_counter() - started
        if before != after:
            raise RuntimeError("P3 evidence changed during its full calculation")
        cache[key] = (after, result)
        stats["fullCalculations"] += 1
        return result

    contract._load_complete_slot_evidence = load
    try:
        yield stats
    finally:
        contract._load_complete_slot_evidence = original
        cache.clear()
