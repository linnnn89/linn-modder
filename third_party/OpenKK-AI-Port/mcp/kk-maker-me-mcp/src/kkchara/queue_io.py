"""Atomic request publication and receipt reads for the local game queues."""

import hashlib
import json
import os
from pathlib import Path
import tempfile
import time


def sha256(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def publish(path, data):
    """Publish a complete file and fail if its queue slot is occupied."""
    descriptor, name = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    temporary = Path(name)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.link(temporary, path)
    finally:
        temporary.unlink()


def publish_json(path, document, *, max_bytes=None):
    data = json.dumps(document, ensure_ascii=False, allow_nan=False).encode("utf-8")
    if max_bytes is not None and len(data) > max_bytes:
        raise ValueError(f"Command exceeds {max_bytes} bytes")
    publish(path, data)


def wait_json(path, deadline):
    while True:
        try:
            return json.loads(path.read_text(encoding="utf-8-sig"))
        except (FileNotFoundError, PermissionError, json.JSONDecodeError, UnicodeDecodeError):
            if time.monotonic() >= deadline:
                raise TimeoutError("Outcome unknown; inspect the response at " + str(path)) from None
            time.sleep(0.05)
