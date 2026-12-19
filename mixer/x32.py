"""Network client for the Behringer X32 (including the X32 Compact).

The X32 listens for OSC over UDP on port 10023. To read a value, send its
address with no arguments and the console replies with the value. To change a
value, send the address with the new value.

To hear about changes made elsewhere (the console surface, or the X32-Mix app
on an iPad), a client sends /xremote. The console then pushes every change to
that client for about 10 seconds, so the client renews it regularly. Several
clients can be connected at once, so the iPad app keeps working alongside this
one and sees every change this app makes.
"""

from __future__ import annotations

import logging
import socket
import threading
import time
from collections.abc import Callable

from . import osc

log = logging.getLogger(__name__)

X32_PORT = 10023
XREMOTE_INTERVAL_S = 8.0     # the console forgets a client after ~10 s
CONNECTION_TIMEOUT_S = 12.0  # no packets for this long means disconnected

Listener = Callable[[str, tuple], None]


class X32Error(RuntimeError):
    pass


class X32Client:
    def __init__(self, host: str, port: int = X32_PORT, *, local_port: int = 0):
        self.host = host
        self.port = port
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.bind(("0.0.0.0", local_port))
        self._sock.settimeout(0.25)

        self._lock = threading.Lock()
        self._cache: dict[str, tuple] = {}
        self._waiters: dict[str, threading.Event] = {}
        self._listeners: list[Listener] = []
        self._last_packet = 0.0
        self.console_info: tuple = ()

        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []

    # ----------------------------------------------------------- lifecycle
    def start(self) -> "X32Client":
        for target, name in ((self._receive_loop, "x32-receive"),
                             (self._xremote_loop, "x32-xremote")):
            thread = threading.Thread(target=target, name=name, daemon=True)
            thread.start()
            self._threads.append(thread)
        return self

    def close(self) -> None:
        self._stop.set()
        for thread in self._threads:
            thread.join(timeout=1.0)
        self._sock.close()

    def __enter__(self) -> "X32Client":
        return self.start()

    def __exit__(self, *exc) -> None:
        self.close()

    # -------------------------------------------------------------- status
    @property
    def connected(self) -> bool:
        return (time.monotonic() - self._last_packet) < CONNECTION_TIMEOUT_S

    def check_connection(self, timeout: float = 1.0) -> bool:
        """Ask the console for /info. Returns True if it answered."""
        try:
            self.console_info = self.query("/info", timeout=timeout)
            return True
        except X32Error:
            return False

    # ------------------------------------------------------- reading values
    def add_listener(self, listener: Listener) -> None:
        """Call listener(address, args) for every change the console pushes to
        us: changes made on the desk or by another app such as X32-Mix. Replies
        to our own queries are not reported."""
        with self._lock:
            self._listeners.append(listener)

    def cached(self, address: str, default=None):
        """Last known first argument for an address, without asking the console."""
        with self._lock:
            args = self._cache.get(address)
        return args[0] if args else default

    def query(self, address: str, timeout: float = 1.0) -> tuple:
        """Ask the console for a value and wait for the reply's arguments."""
        event = threading.Event()
        with self._lock:
            self._waiters[address] = event
        self._send(address)
        if not event.wait(timeout):
            with self._lock:
                self._waiters.pop(address, None)
            raise X32Error(f"No reply from the X32 for {address}")
        with self._lock:
            return self._cache.get(address, ())

    def get(self, address: str, timeout: float = 1.0):
        args = self.query(address, timeout)
        return args[0] if args else None

    # ------------------------------------------------------ changing values
    def set(self, address: str, value: int | float | str) -> None:
        """Send a new value. The console does not echo it back to us, so the
        cache is updated straight away."""
        self._send(address, value)
        with self._lock:
            self._cache[address] = (value,)

    # ------------------------------------------------------------ internals
    def _send(self, address: str, *args) -> None:
        self._sock.sendto(osc.encode(address, *args), (self.host, self.port))

    def _xremote_loop(self) -> None:
        while not self._stop.is_set():
            try:
                self._send("/xremote")
                # /xremote gets no reply, so also ask for /status: its answer is
                # how we know the console is still there when nothing is changing.
                self._send("/status")
            except OSError as error:
                log.warning("Could not reach the X32: %s", error)
            self._stop.wait(XREMOTE_INTERVAL_S)

    def _receive_loop(self) -> None:
        while not self._stop.is_set():
            try:
                data, _addr = self._sock.recvfrom(65536)
            except socket.timeout:
                continue
            except OSError:
                if self._stop.is_set():
                    return
                continue
            try:
                message = osc.decode(data)
            except osc.OscError:
                log.debug("Ignored a packet that was not OSC")
                continue
            self._handle(message)

    def _handle(self, message: osc.OscMessage) -> None:
        with self._lock:
            self._last_packet = time.monotonic()
            self._cache[message.address] = message.args
            waiter = self._waiters.pop(message.address, None)
            listeners = list(self._listeners)
        if waiter:
            waiter.set()
            return  # a reply to our own query, not a change made elsewhere
        if message.address in ("/status", "/info"):
            return  # keep-alive replies, not changes
        for listener in listeners:
            try:
                listener(message.address, message.args)
            except Exception:  # a broken listener must not stop the receiver
                log.exception("X32 listener failed")
