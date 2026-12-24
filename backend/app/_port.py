"""Tiny stdlib-only port helper used by start.bat and dev.sh.

Commands:
    python _port.py free <lo> <hi>      -> print first bindable TCP port on 127.0.0.1
    python _port.py wait <port> <sec>   -> wait until 127.0.0.1:<port> accepts TCP
"""
from __future__ import annotations

import socket
import sys
import time


def _is_free(port: int) -> bool:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", port))
        return True
    except OSError:
        return False
    finally:
        s.close()


def _is_listening(port: int) -> bool:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(0.3)
    try:
        return s.connect_ex(("127.0.0.1", port)) == 0
    finally:
        s.close()


def main() -> None:
    if len(sys.argv) < 2:
        sys.exit(2)
    cmd = sys.argv[1]
    if cmd == "free":
        lo = int(sys.argv[2]) if len(sys.argv) > 2 else 8000
        hi = int(sys.argv[3]) if len(sys.argv) > 3 else lo + 10
        for p in range(lo, hi + 1):
            if _is_free(p) and not _is_listening(p):
                print(p)
                return
        print(lo)
    elif cmd == "wait":
        port = int(sys.argv[2])
        timeout = float(sys.argv[3]) if len(sys.argv) > 3 else 15.0
        deadline = time.time() + timeout
        while time.time() < deadline:
            if _is_listening(port):
                return
            time.sleep(0.35)


if __name__ == "__main__":
    main()
