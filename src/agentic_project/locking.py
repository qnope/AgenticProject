"""One lock per project, shared by all threads and processes of the machine.

The operating system holds the lock and frees it when its owner dies, so there
is never a stale lock to clean up.
"""
from __future__ import annotations

import os
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from functools import wraps
from pathlib import Path

if os.name == "nt":
    import msvcrt

    def _acquire(directory: Path) -> int:
        # Windows cannot lock a directory: use a file, left in place.
        fd = os.open(directory / ".lock", os.O_RDWR | os.O_CREAT)
        while True:
            try:
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                return fd
            except PermissionError:  # held by another process
                time.sleep(0.01)
            except BaseException:
                os.close(fd)
                raise

    def _release(fd: int) -> None:
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        os.close(fd)

else:
    import fcntl

    def _acquire(directory: Path) -> int:
        # Locking the directory itself leaves no file behind.
        fd = os.open(directory, os.O_RDONLY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
        except BaseException:
            os.close(fd)
            raise
        return fd

    def _release(fd: int) -> None:
        # Unlock explicitly: a forked child may still have a copy of `fd`.
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


class _Lock:
    """State of one project's lock in this process."""

    def __init__(self) -> None:
        self.thread = threading.RLock()  # between threads; lets its owner enter again
        self.depth = 0
        self.fd: int | None = None  # between processes; set while depth > 0


_locks: dict[str, _Lock] = {}
_locks_guard = threading.Lock()


@contextmanager
def project_lock(directory: Path) -> Iterator[None]:
    """Hold the lock of the project in `directory`, waiting for it if needed."""
    key = os.path.normcase(os.path.realpath(directory))
    with _locks_guard:
        lock = _locks.setdefault(key, _Lock())
    with lock.thread:
        if lock.depth == 0:
            lock.fd = _acquire(directory)
        lock.depth += 1
        try:
            yield
        finally:
            lock.depth -= 1
            if lock.depth == 0 and lock.fd is not None:
                fd, lock.fd = lock.fd, None
                _release(fd)


def locked(method):
    """Run a method of a Project, or of a handle on one, under the project's lock."""

    @wraps(method)
    def wrapper(self, *args, **kwargs):
        project = getattr(self, "_project", self)
        with project_lock(project.path):
            return method(self, *args, **kwargs)

    return wrapper


def _forget_locks() -> None:
    """In a forked child: the locks held at that time belong to the parent."""
    global _locks_guard
    _locks_guard = threading.Lock()
    for lock in _locks.values():
        if lock.fd is not None:
            os.close(lock.fd)  # without unlocking, which would free the parent's lock
            lock.fd = None
    _locks.clear()


if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=_forget_locks)
