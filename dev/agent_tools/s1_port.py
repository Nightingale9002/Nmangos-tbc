"""Reserve a local training worker and a TCP port for one native arena batch."""
import contextlib
import os
from pathlib import Path
import re
import socket


@contextlib.contextmanager
def _lock(path):
    with path.open('a+b') as handle:
        handle.seek(0)
        if os.name == 'nt':
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield  # Closing the descriptor also releases the lock after an exception.


@contextlib.contextmanager
def lease(directory, worker, requested=0):
    """Port zero uses OS selection. Hold both file locks until the child exits."""
    if not 1 <= worker <= 9999 or (requested and not 1024 <= requested <= 65535):
        raise ValueError('invalid training worker or port')
    root = Path(directory)
    root.mkdir(exist_ok=True, parents=True)
    with _lock(root / f'worker-{worker}.lock'), contextlib.ExitStack() as locks:
        for attempt in range(16):
            try:
                with socket.socket() as sock:
                    if os.name == 'nt':
                        sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                    sock.bind(('127.0.0.1', requested))
                    port = sock.getsockname()[1]
                    locks.enter_context(_lock(root / f'port-{port}.lock'))
            except OSError:
                if requested or attempt == 15:
                    raise
                continue
            # The native server must bind its own socket. A separate application
            # can still win that race, so keep the launcher's preflight check.
            yield port
            return


def configure(text, port):
    if not 1024 <= port <= 65535:
        raise ValueError('invalid arena port')
    if re.findall(r'(?m)^\s*BindIP\s*=\s*([^\r\n]+)', text) != ['"127.0.0.1"']:
        raise ValueError('expected one loopback binding')
    if len(re.findall(r'(?m)^[ \t]*WorldServerPort[ \t]*=', text)) != 1:
        raise ValueError('expected one world port')
    text, n = re.subn(r'(?m)^[ \t]*WorldServerPort[ \t]*=[ \t]*[0-9]+[ \t]*(?=\r?$)',
                      f'WorldServerPort = {port}', text)
    if n != 1:
        raise ValueError('invalid world port')
    return text
