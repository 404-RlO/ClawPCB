"""Versioned, content-addressed local cache for immutable Claw6 input snapshots."""

import hashlib
import json
import os
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

# Bump when the stored schema or the meaning of a field changes.
FORMAT = "claw6-brief-v1"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def directory():
    return Path(
        os.environ.get("CLAW6_BRIEF_CACHE")
        or Path(__file__).resolve().parents[2] / ".local" / "brief-cache"
    )


@contextmanager
def writer_lock(path):
    # The OS releases the lock on process exit, including crashes.
    with path.open("a+b") as f:
        f.seek(0)
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl

            fcntl.flock(f, fcntl.LOCK_EX)
        yield


def fetch(raw, kind, build, decode, *, version=None):
    version = version or FORMAT
    digest = sha(raw)
    meta = {"format": version, "kind": kind, "sha256": digest}
    folder = directory() / version / digest[:2]
    path = folder / (digest + "." + kind + ".jsonl")

    def read():
        try:
            header, payload = path.read_bytes().split(b"\n", 1)
            if json.loads(header) != {**meta, "payload_sha256": sha(payload)}:
                return None
            return decode(payload.decode("utf8"))
        except (FileNotFoundError, ValueError, UnicodeError):
            return None

    payload = None

    def load_or_publish():
        nonlocal payload
        data = read()
        if data is None:
            folder.mkdir(mode=0o700, parents=True, exist_ok=True)
            with writer_lock(folder / ".writer.lock"):
                data = read()
                if data is None:
                    if payload is None:
                        payload = build(raw.decode("utf-8-sig")).encode("utf8")
                    data = decode(payload.decode("utf8"))
                    header = json.dumps(
                        {**meta, "payload_sha256": sha(payload)}
                    ).encode("utf8")
                    with tempfile.NamedTemporaryFile(dir=folder, delete=False) as tmp:
                        name = Path(tmp.name)
                    try:
                        name.write_bytes(header + b"\n" + payload)
                        os.replace(name, path)
                    finally:
                        name.unlink(missing_ok=True)
                    return data, digest, "built"
        return data, digest, "hit"

    # On Windows a simultaneous open/rename can briefly cause a sharing violation.
    # Recheck the published file first and retain any already-built payload.
    for delay in (0.03, 0.08, 0.2, 0.4, 0):
        try:
            return load_or_publish()
        except OSError as e:
            if delay and (
                isinstance(e, (PermissionError, FileExistsError))
                or getattr(e, "winerror", None) in (32, 33)
            ):
                time.sleep(delay)
                continue
            print(
                f"Claw6 brief cache unavailable ({e.strerror}), in-memory view only",
                file=sys.stderr,
            )
            value = (
                payload.decode("utf8")
                if payload is not None
                else build(raw.decode("utf-8-sig"))
            )
            return decode(value), digest, "memory"
