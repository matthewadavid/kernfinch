"""A lock between Kernfinch processes that share a folder."""

import errno
import os
import time
from contextlib import contextmanager

BUSY = {errno.EACCES, errno.EAGAIN, errno.EDEADLK, 36}  # 36 is EDEADLOCK on Windows.


@contextmanager
def locked(path):
    """Hold the lock on a file, waiting while another process has it."""
    with path.open("a+b") as handle:
        if os.name == "posix":
            import fcntl

            fcntl.flock(handle, fcntl.LOCK_EX)
        elif os.name == "nt":
            import msvcrt

            # LK_LOCK gives up after ten seconds, and a book can take longer to compose.
            while True:
                handle.seek(0)
                try:
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError as exc:
                    if exc.errno not in BUSY:
                        raise
                    time.sleep(0.05)
            try:
                yield
            finally:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            return
        yield
