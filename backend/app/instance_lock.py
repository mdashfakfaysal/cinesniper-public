"""Cross-platform single-instance OS file lock to prevent duplicate daemons."""
from __future__ import annotations

import os
from pathlib import Path
from typing import TextIO


class InstanceLockError(RuntimeError):
    """Raised when another CineSniper instance already holds the lock."""


class SingleInstanceLock:
    """Exclusive non-blocking OS file lock (msvcrt on Windows, fcntl on POSIX)."""

    def __init__(self, lock_path: Path) -> None:
        self.lock_path = lock_path
        self._fp: TextIO | None = None

    def acquire(self) -> None:
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        fp = open(self.lock_path, "a+", encoding="utf-8")
        try:
            if os.name == "nt":
                import msvcrt

                fp.seek(0)
                msvcrt.locking(fp.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(fp.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            fp.close()
            raise InstanceLockError(
                f"Another CineSniper instance is already running (lock: {self.lock_path})"
            ) from exc

        fp.seek(0)
        fp.truncate()
        fp.write(str(os.getpid()))
        fp.flush()
        self._fp = fp

    def release(self) -> None:
        if self._fp is None:
            return
        try:
            if os.name == "nt":
                import msvcrt

                self._fp.seek(0)
                msvcrt.locking(self._fp.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(self._fp.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        finally:
            self._fp.close()
            self._fp = None

    def __enter__(self) -> SingleInstanceLock:
        self.acquire()
        return self

    def __exit__(self, *_: object) -> None:
        self.release()
