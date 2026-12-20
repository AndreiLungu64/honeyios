"""Local console for development: talk to the fake router without SSH or Telnet.

Events are still recorded (protocol "local"). Ctrl-C twice to quit.
"""

import asyncio
import contextlib
import sys
import threading
import time
from collections.abc import Callable

from .runtime import create_runtime
from .ssh_server import SessionBase


def _read_keys(on_key: Callable[[str], None], stop: threading.Event) -> None:
    """Reads single keystrokes (raw mode) and hands them to the event loop."""
    if sys.platform == "win32":
        import msvcrt

        while not stop.is_set():
            ch = msvcrt.getwch()
            if ch in ("\x00", "\xe0"):  # function/arrow key prefix: skip the key code too
                msvcrt.getwch()
                continue
            on_key(ch)
    else:
        import termios
        import tty

        fd = sys.stdin.fileno()
        saved = termios.tcgetattr(fd)
        try:
            tty.setraw(fd)
            while not stop.is_set():
                on_key(sys.stdin.read(1))
        finally:
            termios.tcsetattr(fd, termios.TCSADRAIN, saved)


async def run() -> None:
    rt = create_runtime()
    session = rt.create_session(
        SessionBase(protocol="local", src_ip="127.0.0.1", src_port=0, client_version=None, login_prompt=False)
    )
    loop = asyncio.get_running_loop()
    closed = asyncio.Event()
    stop = threading.Event()
    last_ctrl_c = 0.0

    def write(text: str) -> None:
        sys.stdout.write(text)
        sys.stdout.flush()

    session.attach(write, closed.set)

    def on_key(ch: str) -> None:
        nonlocal last_ctrl_c
        if ch == "\x03":
            if time.monotonic() - last_ctrl_c < 1:
                session.end("client_exit")
            last_ctrl_c = time.monotonic()
        session.feed(ch)

    threading.Thread(
        target=_read_keys, args=(lambda ch: loop.call_soon_threadsafe(on_key, ch), stop), daemon=True
    ).start()
    await closed.wait()
    stop.set()
    await rt.sink.flush()
    write("\r\n[session closed]\r\n")


def main() -> None:
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(run())


if __name__ == "__main__":
    main()
