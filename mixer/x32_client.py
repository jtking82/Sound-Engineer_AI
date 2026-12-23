"""Small OSC client for the Behringer X32 / X32 Compact.

The X32 listens for OSC over UDP on port 10023 and sends its replies back to
the address and port the request came from, so one socket is used for both
sending and receiving.

Several devices can be connected to the console at once. This client uses
``/xremote`` so the console also tells us about changes made by other
devices (for example the X32-Mix app on an iPad). The subscription expires
after about ten seconds, so a background thread renews it.
"""

from __future__ import annotations

import logging
import socket
import threading
import time
from typing import Any, Callable, Optional

from pythonosc.osc_message import OscMessage
from pythonosc.osc_message_builder import OscMessageBuilder

log = logging.getLogger(__name__)

X32_PORT = 10023
KEEPALIVE_SECONDS = 8.0  # the console drops us after ~10 s without /xremote
OFFLINE_AFTER_SECONDS = 20.0

ChangeCallback = Callable[[str, tuple], None]
MeterCallback = Callable[[str, bytes], None]


def build_message(address: str, *args: Any) -> bytes:
    builder = OscMessageBuilder(address=address)
    for arg in args:
        builder.add_arg(arg)
    return builder.build().dgram


class X32Client:
    def __init__(
        self,
        host: str,
        port: int = X32_PORT,
        on_change: Optional[ChangeCallback] = None,
        on_meter: Optional[MeterCallback] = None,
    ) -> None:
        self.host = host
        self.port = port
        self.on_change = on_change
        self.on_meter = on_meter
        self.info: dict[str, str] = {}

        self._sock: Optional[socket.socket] = None
        # Guards _sock and _closed, so a send never uses a socket close() is putting away.
        self._sock_lock = threading.Lock()
        self._closed = False
        self._values: dict[str, tuple] = {}
        self._seq: dict[str, int] = {}
        self._counter = 0
        self._cond = threading.Condition()
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []
        self._last_rx: Optional[float] = None  # None until the console first answers

    # ---------------------------------------------------------------- lifecycle

    def connect(self, timeout: float = 3.0) -> bool:
        """Open the socket and check the console answers. Returns True on success.

        Keep-alive and receive threads are started even if the console does not
        answer yet, so the client recovers on its own if the console comes
        online later. After close() it does nothing and returns False.
        """
        with self._sock_lock:
            if self._closed:
                return False
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.bind(("", 0))
            sock.settimeout(0.5)
            self._sock = sock
            for target, args in ((self._receive_loop, (sock,)), (self._keepalive_loop, ())):
                thread = threading.Thread(target=target, args=args, daemon=True)
                thread.start()
                self._threads.append(thread)

        try:
            self._send("/xremote")
        except (OSError, RuntimeError):
            return False
        reply = self.get("/info", timeout=timeout)
        if reply is None:
            log.warning("No reply from X32 at %s:%s", self.host, self.port)
            return False
        keys = ("version", "name", "model", "firmware")
        self.info = {k: str(v) for k, v in zip(keys, reply)}
        log.info("Connected to %s", self.info)
        return True

    def close(self) -> None:
        """Stop for good: a connect() still under way or made later starts nothing."""
        with self._sock_lock:
            self._closed = True
            self._stop.set()
            threads, self._threads = self._threads, []
        with self._cond:
            self._cond.notify_all()  # a get() waiting for a reply gives up now
        for thread in threads:
            if thread is not threading.current_thread():
                thread.join(timeout=1.5)
        with self._sock_lock:
            sock, self._sock = self._sock, None
        if sock is not None:
            sock.close()

    @property
    def online(self) -> bool:
        last = self._last_rx
        return last is not None and (time.monotonic() - last) < OFFLINE_AFTER_SECONDS

    # ---------------------------------------------------------------- reading

    def get(self, address: str, timeout: float = 1.0) -> Optional[tuple]:
        """Ask the console for a value. Returns None if it does not answer."""
        with self._cond:
            before = self._counter
        self._send(address)
        deadline = time.monotonic() + timeout
        with self._cond:
            while self._seq.get(address, 0) <= before:
                if self._stop.is_set():
                    return None
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return None
                self._cond.wait(remaining)
            return self._values[address]

    def get_float(self, address: str, timeout: float = 1.0) -> Optional[float]:
        reply = self.get(address, timeout)
        if not reply:
            return None
        try:
            return float(reply[0])
        except (TypeError, ValueError):
            return None

    def cached(self, address: str) -> Optional[tuple]:
        """Last value seen for an address, without asking the console."""
        with self._cond:
            return self._values.get(address)

    # ---------------------------------------------------------------- writing

    def set(self, address: str, value: Any) -> None:
        """Send a new value. Also records it locally right away."""
        self._send(address, value)
        self._record(address, (value,))

    def send(self, address: str, *args: Any) -> None:
        """Send a message without waiting for anything back (used for subscriptions)."""
        self._send(address, *args)

    # ---------------------------------------------------------------- internals

    def _send(self, address: str, *args: Any) -> None:
        data = build_message(address, *args)
        with self._sock_lock:  # held while sending, so close() can't close the socket mid-send
            if self._closed:
                raise RuntimeError("X32Client is closed")
            if self._sock is None:
                raise RuntimeError("X32Client is not connected")
            self._sock.sendto(data, (self.host, self.port))

    def _record(self, address: str, params: tuple) -> None:
        with self._cond:
            self._counter += 1
            self._values[address] = params
            self._seq[address] = self._counter
            self._cond.notify_all()

    def _receive_loop(self, sock: socket.socket) -> None:
        while not self._stop.is_set():
            try:
                data, _ = sock.recvfrom(65535)
            except socket.timeout:
                continue
            except OSError:
                return
            try:
                message = OscMessage(data)
            except Exception:  # malformed packet; ignore
                continue
            self._last_rx = time.monotonic()
            params = tuple(message.params)
            if message.address.startswith("/meters/"):
                # High-rate level data: handed over directly, never stored with the settings.
                if self.on_meter is not None and params and isinstance(params[0], (bytes, bytearray)):
                    try:
                        self.on_meter(message.address, bytes(params[0]))
                    except Exception:
                        log.exception("on_meter callback failed")
                continue
            self._record(message.address, params)
            if self.on_change is not None and message.address != "/info":
                try:
                    self.on_change(message.address, params)
                except Exception:
                    log.exception("on_change callback failed")

    def _keepalive_loop(self) -> None:
        while not self._stop.wait(KEEPALIVE_SECONDS):
            try:
                self._send("/xremote")
                self._send("/info")  # also tells us the console is still there
            except RuntimeError:
                return  # closed
            except OSError:
                log.warning("Could not reach the X32 (network down?)")
