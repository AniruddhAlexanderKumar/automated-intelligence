"""Runs extraction in a separate process with a timeout and memory ceiling.

The child has secrets removed from its environment and is killed (then respawned) on
timeout, excess memory or crash. It is process isolation, not a kernel sandbox: run the
worker container without outbound network access (see docker-compose.yml).
"""
import multiprocessing as mp
import os
import time

import psutil

SECRET_MARKERS = ("SECRET", "PASSWORD", "KEY", "DATABASE_URL", "TOKEN", "RAZORPAY", "SMTP", "S3_")


class ExtractionError(Exception):
    def __init__(self, message: str, retryable: bool = True):
        super().__init__(message)
        self.retryable = retryable


def _child(conn):
    for name in list(os.environ):
        if any(marker in name.upper() for marker in SECRET_MARKERS):
            del os.environ[name]
    os.environ.setdefault("OMP_NUM_THREADS", "2")
    from .runner import extract_ir, needs_ocr

    loaded = None
    while True:
        path, scale = conn.recv()
        try:
            mode = needs_ocr(path)
            if mode is not None:
                if loaded is not None and mode != loaded:
                    conn.send(("recycle", None))  # releasing models in-process does not return memory
                    return
                loaded = mode
            conn.send(("ok", extract_ir(path, scale)))
        except Exception as exc:  # reported to the parent; one bad file must not stop the worker
            conn.send(("error", f"{type(exc).__name__}: {str(exc)[:300]}"))


class Sandbox:
    def __init__(self):
        self.proc = None
        self.conn = None

    def _start(self):
        ctx = mp.get_context("spawn")
        self.conn, child = ctx.Pipe()
        self.proc = ctx.Process(target=_child, args=(child,), daemon=True)
        self.proc.start()
        child.close()

    def close(self):
        if self.proc:
            self.proc.kill()
            self.proc.join(5)
        self.proc = None

    def extract(self, path: str, timeout: int, max_rss_mb: int, scale: float) -> dict:
        if not self.proc or not self.proc.is_alive():
            self._start()
        self.conn.send((path, scale))
        deadline = time.monotonic() + timeout
        while True:
            try:
                if self.conn.poll(0.2):
                    status, payload = self.conn.recv()
                    if status == "recycle":
                        self.close()
                        self._start()
                        self.conn.send((path, scale))
                        continue
                    break
                if not self.proc.is_alive():
                    raise EOFError
                if time.monotonic() > deadline:
                    self.close()
                    raise ExtractionError("Processing timed out")
                if psutil.Process(self.proc.pid).memory_info().rss > max_rss_mb * 1024 * 1024:
                    self.close()
                    raise ExtractionError("Processing exceeded the memory limit", retryable=False)
            except (EOFError, OSError, psutil.Error):
                self.close()
                raise ExtractionError("Processing crashed") from None
        if status == "error":
            raise ExtractionError(payload)
        return payload
