from __future__ import annotations

import hashlib
import logging
import threading
import time

import pywintypes
import win32clipboard
import win32con

log = logging.getLogger("lanlink.clipboard")

MAX_TEXT = 200_000


def text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()


def _retry(fn, attempts: int = 8, delay: float = 0.02):
    last: Exception | None = None
    for i in range(attempts):
        try:
            return fn()
        except pywintypes.error as exc:  # clipboard is briefly locked by another app
            last = exc
            if i < attempts - 1:
                time.sleep(delay)
    if last:
        raise last
    return None


def get_text() -> str | None:
    def op():
        win32clipboard.OpenClipboard()
        try:
            if win32clipboard.IsClipboardFormatAvailable(win32con.CF_UNICODETEXT):
                value = win32clipboard.GetClipboardData(win32con.CF_UNICODETEXT)
                return value if isinstance(value, str) else None
            return None
        finally:
            win32clipboard.CloseClipboard()

    try:
        return _retry(op)
    except pywintypes.error:
        return None


def set_text(text: str) -> bool:
    def op():
        win32clipboard.OpenClipboard()
        try:
            win32clipboard.EmptyClipboard()
            win32clipboard.SetClipboardData(win32con.CF_UNICODETEXT, text)
        finally:
            win32clipboard.CloseClipboard()

    try:
        _retry(op)
        return True
    except pywintypes.error as exc:
        log.warning("set clipboard failed: %s", exc)
        return False


class ClipboardWatcher(threading.Thread):
    """Polls the Windows clipboard and reports text changes.

    Remote writes go through apply_remote(), which records the new hash first so
    the poller does not echo the same content back to the phone that sent it.
    """

    def __init__(self, on_change, interval: float = 0.3):
        super().__init__(daemon=True, name="LanLinkClipboard")
        self.on_change = on_change
        self.interval = interval
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._last_hash: str | None = None

    def stop(self) -> None:
        self._stop.set()

    def apply_remote(self, text: str) -> bool:
        digest = text_hash(text)
        with self._lock:
            ok = set_text(text)
            if ok:
                self._last_hash = digest
        return ok

    def run(self) -> None:
        while not self._stop.is_set():
            changed = False
            text = None
            with self._lock:
                text = get_text()
                if text is not None and len(text) <= MAX_TEXT:
                    digest = text_hash(text)
                    if digest != self._last_hash:
                        self._last_hash = digest
                        changed = True
            if changed and text is not None:
                try:
                    self.on_change(text, text_hash(text))
                except Exception:
                    log.exception("clipboard callback failed")
            self._stop.wait(self.interval)