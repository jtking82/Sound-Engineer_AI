"""A simulated X32 Compact for development and testing.

It listens on UDP like the real console, answers queries, accepts changes, and
pushes changes to every client that has sent /xremote in the last 10 seconds,
except the client that made the change (as the real console does). That means
two X32Client objects can stand in for "our app" and "the iPad app".

It only knows the parameters this app uses: the Main LR bus and the six
matrices (fader, on/mute, EQ on and six EQ bands), plus /info and /status.
"""

from __future__ import annotations

import socket
import threading
import time
from collections.abc import Callable

from . import osc, scales
from .targets import EQ_BANDS, EQ_TYPE_PEQ

XREMOTE_LIFETIME_S = 10.0

# Starting EQ frequencies for the simulated buses (all peaking bands, flat).
DEFAULT_EQ_FREQS = (100.0, 250.0, 500.0, 1000.0, 3000.0, 8000.0)

Address = tuple[str, int]


def default_state() -> dict[str, int | float | str]:
    state: dict[str, int | float | str] = {}
    prefixes = ["/main/st"] + [f"/mtx/{n:02d}" for n in range(1, 7)]
    for prefix in prefixes:
        state[f"{prefix}/mix/fader"] = scales.db_to_fader(0.0)
        state[f"{prefix}/mix/on"] = 1
        state[f"{prefix}/eq/on"] = 1
        for band, freq in zip(range(1, EQ_BANDS + 1), DEFAULT_EQ_FREQS):
            state[f"{prefix}/eq/{band}/type"] = EQ_TYPE_PEQ
            state[f"{prefix}/eq/{band}/f"] = scales.hz_to_eq_freq(freq)
            state[f"{prefix}/eq/{band}/g"] = scales.db_to_eq_gain(0.0)
            state[f"{prefix}/eq/{band}/q"] = scales.q_to_eq_q(2.0)
    return state


class SimulatedX32:
    def __init__(self, host: str = "127.0.0.1", port: int = 0):
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.bind((host, port))
        self._sock.settimeout(0.25)
        self.host, self.port = self._sock.getsockname()

        self._lock = threading.Lock()
        self._state = default_state()
        self._remotes: dict[Address, float] = {}
        self._listeners: list[Callable[[str, object], None]] = []
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.received: list[osc.OscMessage] = []

    # ----------------------------------------------------------- lifecycle
    def start(self) -> "SimulatedX32":
        self._thread = threading.Thread(target=self._serve, name="x32-sim", daemon=True)
        self._thread.start()
        return self

    def close(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=1.0)
        self._sock.close()

    def __enter__(self) -> "SimulatedX32":
        return self.start()

    def __exit__(self, *exc) -> None:
        self.close()

    # ---------------------------------------------------- direct access
    def value(self, address: str):
        with self._lock:
            return self._state.get(address)

    def snapshot(self) -> dict[str, int | float | str]:
        with self._lock:
            return dict(self._state)

    def add_listener(self, listener: Callable[[str, object], None]) -> None:
        self._listeners.append(listener)

    def surface_change(self, address: str, value) -> None:
        """Simulate someone moving a control on the console itself."""
        self._apply(address, value, origin=None)

    # ------------------------------------------------------------ internals
    def _serve(self) -> None:
        while not self._stop.is_set():
            try:
                data, sender = self._sock.recvfrom(65536)
            except socket.timeout:
                continue
            except OSError:
                return
            try:
                message = osc.decode(data)
            except osc.OscError:
                continue
            self.received.append(message)
            self._handle(message, sender)

    def _reply(self, sender: Address, address: str, *args) -> None:
        try:
            self._sock.sendto(osc.encode(address, *args), sender)
        except OSError:
            pass

    def _handle(self, message: osc.OscMessage, sender: Address) -> None:
        address = message.address
        if address == "/xremote":
            with self._lock:
                self._remotes[sender] = time.monotonic()
            return
        if address == "/info":
            self._reply(sender, "/info", "V2.07", "X32 Simulator", "X32C", "4.06")
            return
        if address == "/status":
            self._reply(sender, "/status", "active", self.host, "X32 Simulator")
            return

        if not message.args:
            with self._lock:
                known = address in self._state
                value = self._state.get(address)
            if known:
                self._reply(sender, address, value)
            return  # the real console ignores addresses it does not know

        with self._lock:
            known = address in self._state
        if known:
            self._apply(address, message.args[0], origin=sender)

    def _apply(self, address: str, value, origin: Address | None) -> None:
        with self._lock:
            current = self._state.get(address)
            if isinstance(current, int) and not isinstance(value, str):
                value = int(value)
            elif isinstance(current, float) and not isinstance(value, str):
                value = float(value)
            self._state[address] = value
            now = time.monotonic()
            self._remotes = {a: t for a, t in self._remotes.items()
                             if now - t < XREMOTE_LIFETIME_S}
            targets = [a for a in self._remotes if a != origin]
        for remote in targets:
            self._reply(remote, address, value)
        for listener in self._listeners:
            listener(address, value)
