"""A tiny in-memory stand-in for an X32, speaking real OSC over UDP.

It lets the whole app be developed and tested without touching the real
console. It understands only what this project uses:

* ``/info``        -> identifies itself
* ``/xremote``     -> subscribes the sender to change notifications (10 s)
* ``<address>``    -> with no arguments, replies with the stored value
* ``<address> v``  -> stores the value and tells other subscribed clients
* ``/meters``      -> streams live level and spectrum frames in the console's real
                      byte format (see mixer/x32_meters.py); ``/renew`` keeps them going

It has 32 named channels, the preamp, routing and channel link tables, channel
low cut, four-band EQ and compressor settings, 16 buses with the channels' sends to
them, and the solo switches, so the Mixer page can be developed without a console.

Run it on its own with ``python -m mixer.x32_simulator`` and point the app at
127.0.0.1 to try things out.
"""

from __future__ import annotations

import socket
import threading
import time
import math
import random
from typing import Any

from pythonosc.osc_message import OscMessage

from mixer.x32_channels import (CHLINK_ADDRESSES, RATIOS, console_step, float_to_lin, float_to_log,
                                float_to_lowcut, lowcut_to_float)
from mixer.x32_client import build_message
from mixer.x32_meters import RTA_FREQS, encode_floats, encode_rta
from mixer.x32_values import eq_freq_to_hz, eq_gain_to_db, fader_to_db, hz_to_eq_freq

# A typical bus EQ layout: six parametric bands spread over the spectrum.
DEFAULT_EQ_HZ = [125, 250, 500, 1000, 2000, 4000]
PEQ = 2  # X32 EQ band type: 0 LCut, 1 LShv, 2 PEQ, 3 VEQ, 4 HShv, 5 HCut

SUBSCRIPTION_SECONDS = 10.0
METER_SECONDS = 10.0
METER_TICK = 0.025

# A plausible church band: name, console colour (1 red, 2 green, 3 yellow, 4 blue).
CHANNEL_NAMES = [
    ("Pastor", 3), ("Worship Ldr", 3), ("Vocal 2", 3), ("Vocal 3", 3), ("Acoustic", 2),
    ("Bass DI", 2), ("Keys L", 2), ("Keys R", 2), ("Kick", 1), ("Snare", 1), ("Hi-hat", 1),
    ("Tom 1", 1), ("Tom 2", 1), ("OH L", 1), ("OH R", 1), ("Lav 1", 3), ("Lav 2", 3),
    ("Playback L", 4), ("Playback R", 4), ("Click", 4),
]  # channels 21-32 are left unnamed, like unused channels on a real desk


def channel_state(routing: tuple[int, int, int, int]) -> dict[str, Any]:
    state: dict[str, Any] = {}
    for n in range(1, 33):
        base = f"/ch/{n:02d}"
        name, color = CHANNEL_NAMES[n - 1] if n <= len(CHANNEL_NAMES) else ("", 0)
        state[f"{base}/config/name"] = name
        state[f"{base}/config/color"] = color
        state[f"{base}/config/source"] = n  # In01..In32
        state[f"{base}/mix/fader"] = 0.75 if n % 3 else 0.6
        state[f"{base}/mix/on"] = 1
        state[f"{base}/mix/pan"] = 0.5
        state[f"{base}/preamp/hpon"] = 0
        state[f"{base}/preamp/hpf"] = lowcut_to_float(80)
        state[f"{base}/eq/on"] = 1
        for band, (hz, kind) in enumerate([(100, 0), (400, 2), (2500, 2), (8000, 4)], start=1):
            state[f"{base}/eq/{band}/type"] = kind
            state[f"{base}/eq/{band}/f"] = hz_to_eq_freq(hz)
            state[f"{base}/eq/{band}/g"] = 0.5
            state[f"{base}/eq/{band}/q"] = 0.5
        state[f"{base}/dyn/on"] = 1 if n in (1, 2, 6) else 0
        state[f"{base}/dyn/mode"] = 0
        state[f"{base}/dyn/thr"] = 0.5  # -30 dB
        state[f"{base}/dyn/ratio"] = 6  # 4:1
        state[f"{base}/dyn/knee"] = 0.4
        state[f"{base}/dyn/mgain"] = 0.0
        state[f"{base}/dyn/attack"] = 0.1
        state[f"{base}/dyn/release"] = 0.5
    for address in CHLINK_ADDRESSES:
        state[address] = 1 if address.endswith("/7-8") else 0  # Keys L/R
    for block, value in enumerate(routing):
        state[f"/config/routing/IN/{block * 8 + 1}-{block * 8 + 8}"] = value
    for index in range(128):
        state[f"/headamp/{index:03d}/gain"] = 0.4444444444  # +20 dB
        state[f"/headamp/{index:03d}/phantom"] = 0
    state["/-prefs/rta/source"] = 72  # main
    state["/-prefs/rta/pos"] = 1
    return state


# The church uses its first buses as groups: name, console colour, the channels sent to it.
BUS_GROUPS = [("TRACKS", 4, range(18, 21)), ("DRUMS", 1, range(9, 16)),
              ("VOCALS", 3, range(2, 5)), ("BAND", 2, range(5, 9))]


def bus_state() -> dict[str, Any]:
    """Sixteen buses, every channel's send to each of them, and the solo switches."""
    state: dict[str, Any] = {}
    for m in range(1, 17):
        base = f"/bus/{m:02d}"
        name, color, members = BUS_GROUPS[m - 1] if m <= len(BUS_GROUPS) else ("", 0, ())
        state[f"{base}/config/name"] = name
        state[f"{base}/config/color"] = color
        state[f"{base}/mix/fader"] = 0.75  # 0 dB
        state[f"{base}/mix/on"] = 1
        state[f"{base}/eq/on"] = 1
        for band, hz in enumerate(DEFAULT_EQ_HZ, start=1):
            state[f"{base}/eq/{band}/type"] = PEQ
            state[f"{base}/eq/{band}/f"] = hz_to_eq_freq(hz)
            state[f"{base}/eq/{band}/g"] = 0.5
            state[f"{base}/eq/{band}/q"] = 0.5
        state[f"{base}/dyn/on"] = 0
        state[f"{base}/dyn/thr"] = 0.5
        state[f"{base}/dyn/ratio"] = 6
        state[f"{base}/dyn/knee"] = 0.4
        state[f"{base}/dyn/mgain"] = 0.0
        state[f"{base}/dyn/attack"] = 0.1
        state[f"{base}/dyn/release"] = 0.5
        for n in range(1, 33):
            state[f"/ch/{n:02d}/mix/{m:02d}/on"] = 1 if n in members else 0
            state[f"/ch/{n:02d}/mix/{m:02d}/level"] = 0.75 if n in members else 0.0
    for n in range(1, 81):
        state[f"/-stat/solosw/{n:02d}"] = 0
    return state


def default_state(routing: tuple[int, int, int, int] = (0, 1, 2, 3)) -> dict[str, Any]:
    state: dict[str, Any] = channel_state(routing)
    state.update(bus_state())
    bases = ["/main/st"] + [f"/mtx/{n:02d}" for n in range(1, 7)]
    for base in bases:
        state[f"{base}/mix/fader"] = 0.75  # 0 dB
        state[f"{base}/mix/on"] = 1
        state[f"{base}/eq/on"] = 1
        for band, hz in enumerate(DEFAULT_EQ_HZ, start=1):
            state[f"{base}/eq/{band}/type"] = PEQ
            state[f"{base}/eq/{band}/g"] = 0.5  # 0 dB
            state[f"{base}/eq/{band}/f"] = hz_to_eq_freq(hz)
    return state


def channel_eq_response_db(state: dict, n: int, hz: float) -> float:
    """Roughly what channel ``n``'s low cut and EQ do to the level at ``hz``."""
    base = f"/ch/{n:02d}"
    total = 0.0
    if state.get(f"{base}/preamp/hpon"):
        cut = float_to_lowcut(state[f"{base}/preamp/hpf"])
        total -= 12.0 * max(0.0, math.log2(cut / hz))
    if not state.get(f"{base}/eq/on"):
        return total
    for band in range(1, 5):
        eq = f"{base}/eq/{band}"
        kind = int(state[f"{eq}/type"])
        octaves = math.log2(hz / eq_freq_to_hz(state[f"{eq}/f"]))
        gain = eq_gain_to_db(state[f"{eq}/g"])
        if kind == 0:  # low cut
            total -= 12.0 * max(0.0, -octaves)
        elif kind == 5:  # high cut
            total -= 12.0 * max(0.0, octaves)
        elif kind in (1, 4):  # shelves
            side = -octaves if kind == 1 else octaves
            total += gain / (1.0 + math.exp(-4.0 * side))
        else:  # parametric and vintage
            q = float_to_log(state[f"{eq}/q"], 10.0, 0.3)
            total += gain * math.exp(-(octaves * q / 2.0) ** 2)
    return total


class X32Simulator:
    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 0,
        routing: tuple[int, int, int, int] = (0, 1, 2, 3),
        meter_forms: tuple[str, ...] = ("s", "si", "siii"),
        stepped: bool = False,
        ignore_writes: tuple[str, ...] = (),
    ) -> None:
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.bind((host, port))
        self._sock.settimeout(0.2)
        self.host, self.port = self._sock.getsockname()
        self.state = default_state(routing)
        # Like a real console: frequency and Q are kept in the console's own steps.
        self.stepped = stepped
        if stepped:
            self.state = {a: console_step(a, v) for a, v in self.state.items()}
        self.received: list[tuple[str, tuple]] = []  # log of writes, for tests
        self.meter_requests: list[tuple] = []  # log of /meters requests, for tests
        # Writes to addresses starting with any of these are dropped, like a board refusing them.
        self.ignore_writes = tuple(ignore_writes)
        self.meter_forms = meter_forms  # which /meters argument layouts this "console" accepts
        self.channel_tone: dict[int, dict[int, float]] = {}  # channel -> {octave centre Hz: dB}
        self._subscribers: dict[tuple, float] = {}
        self._meter_subs: dict[tuple, list] = {}  # (sender, group) -> [expires, factor, next_send]
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._meter_thread = threading.Thread(target=self._meter_loop, daemon=True)
        self._rng = random.Random(3)

    def start(self) -> "X32Simulator":
        self._thread.start()
        self._meter_thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=1.0)
        self._meter_thread.join(timeout=1.0)
        self._sock.close()

    def set_local(self, address: str, value: Any) -> None:
        """Pretend someone moved a control on the console or an iPad."""
        with self._lock:
            self.state[address] = value
        self._broadcast(address, value, exclude=None)

    # ------------------------------------------------------------------ internals

    def _serve(self) -> None:
        while not self._stop.is_set():
            try:
                data, sender = self._sock.recvfrom(65535)
            except socket.timeout:
                continue
            except OSError:
                return
            try:
                message = OscMessage(data)
            except Exception:
                continue
            self._handle(message.address, tuple(message.params), sender)

    def _handle(self, address: str, params: tuple, sender: tuple) -> None:
        if address == "/xremote":
            with self._lock:
                self._subscribers[sender] = time.monotonic() + SUBSCRIPTION_SECONDS
            return
        if address == "/info":
            self._sock.sendto(
                build_message("/info", "V2.07", "osc-server", "X32C", "4.06"), sender
            )
            return
        if address == "/meters":
            self._subscribe_meters(params, sender)
            return
        if address == "/renew":
            if params and isinstance(params[0], str):
                group = self._group(params[0])
                with self._lock:
                    for (who, name), sub in self._meter_subs.items():
                        if who == sender and name == group:
                            sub[0] = time.monotonic() + METER_SECONDS
            return
        if params:
            if address.startswith(self.ignore_writes):
                return
            if self.stepped:
                params = (console_step(address, params[0]),) + tuple(params[1:])
            with self._lock:
                self.state[address] = params[0]
                self.received.append((address, params))
            self._broadcast(address, params[0], exclude=sender)
            return
        with self._lock:
            known = address in self.state
            value = self.state.get(address)
        if known:
            self._sock.sendto(build_message(address, value), sender)

    # ------------------------------------------------------------------ meters

    @staticmethod
    def _group(name: str) -> str:
        return name if name.startswith("/") else "/" + name

    def _subscribe_meters(self, params: tuple, sender: tuple) -> None:
        self.meter_requests.append(params)
        if not params or not isinstance(params[0], str):
            return
        ints = params[1:]
        if not all(isinstance(v, int) and not isinstance(v, bool) for v in ints):
            return
        form = "s" + "i" * len(ints)
        if form not in self.meter_forms:
            return  # this console ignores that argument layout
        factor = max(1, min(99, ints[-1])) if ints else 1
        group = self._group(params[0])
        if group not in ("/meters/1", "/meters/2", "/meters/15"):
            return
        with self._lock:
            self._meter_subs[(sender, group)] = [
                time.monotonic() + METER_SECONDS, factor, time.monotonic(),
            ]

    def _meter_loop(self) -> None:
        while not self._stop.wait(METER_TICK):
            now = time.monotonic()
            with self._lock:
                due = []
                for key, sub in list(self._meter_subs.items()):
                    if sub[0] <= now:
                        del self._meter_subs[key]
                    elif sub[2] <= now:
                        sub[2] = now + 0.05 * sub[1]
                        due.append(key)
                state = dict(self.state)
            for sender, group in due:
                try:
                    blob = self._frame(group, state, time.time())
                    self._sock.sendto(build_message(group, blob), sender)
                except OSError:
                    pass

    def _channel_amplitude(self, n: int, state: dict, t: float) -> float:
        """Linear input level of channel n: a lively signal that follows the preamp gain."""
        if not state.get(f"/ch/{n:02d}/config/name"):
            return 0.0
        gain_db = float_to_lin(state.get(f"/headamp/{n - 1:03d}/gain", 0.44), -12.0, 60.0)
        wobble = 0.65 + 0.35 * math.sin(2 * math.pi * (0.4 + 0.07 * n) * t + n)
        return 0.05 * wobble * 10.0 ** ((gain_db - 20.0) / 20.0)

    def _frame(self, group: str, state: dict, t: float) -> bytes:
        if group == "/meters/1":
            inputs = [self._channel_amplitude(n, state, t) for n in range(1, 33)]
            gate_gr = [1.0] * 32
            dyn_gr = []
            for n in range(1, 33):
                base = f"/ch/{n:02d}/dyn"
                if not state.get(f"{base}/on"):
                    dyn_gr.append(1.0)
                    continue
                level_db = 20 * math.log10(max(inputs[n - 1], 1e-6))
                threshold = float_to_lin(state[f"{base}/thr"], -60.0, 0.0)
                ratio = RATIOS[int(state[f"{base}/ratio"])]
                reduction_db = -max(0.0, level_db - threshold) * (1 - 1 / ratio)
                dyn_gr.append(10.0 ** (reduction_db / 20.0))
            return encode_floats(inputs + gate_gr + dyn_gr)
        if group == "/meters/2":
            total = 0.0
            for n in range(1, 33):
                if state.get(f"/ch/{n:02d}/mix/on", 1):
                    fader = 10.0 ** (fader_to_db(state[f"/ch/{n:02d}/mix/fader"]) / 20.0)
                    total += (self._channel_amplitude(n, state, t) * fader) ** 2
            main_fader = 10.0 ** (fader_to_db(state["/main/st/mix/fader"]) / 20.0)
            main = min(8.0, math.sqrt(total) * 0.5 * main_fader) if state["/main/st/mix/on"] else 0.0
            matrices = []
            for m in range(1, 7):
                base = f"/mtx/{m:02d}/mix"
                gain = 10.0 ** (fader_to_db(state[f"{base}/fader"]) / 20.0) if state[f"{base}/on"] else 0.0
                matrices.append(main * gain)
            values = [self._bus_amplitude(m, state, t) for m in range(1, 17)] + matrices + [main, main, main] + [1.0] * 24
            return encode_floats(values)
        # /meters/15: the real-time analyser
        source = int(state.get("/-prefs/rta/source", 72))
        if 2 <= source <= 33:
            db = self._channel_spectrum(source - 1, state, t)
        else:
            level = -14.0 if source in (72, 73) else 0.0
            db = [-42.0 - 3.5 * math.log2(f / 200.0) + (level + 14.0) * 0.5 for f in RTA_FREQS]
        return encode_rta([v + self._rng.uniform(-1.5, 1.5) for v in db])

    def _bus_amplitude(self, m: int, state: dict, t: float) -> float:
        """Linear level of bus m: the channels sent to it, then its fader and mute."""
        base = f"/bus/{m:02d}/mix"
        if not state.get(f"{base}/on"):
            return 0.0
        total = 0.0
        for n in range(1, 33):
            send = f"/ch/{n:02d}/mix/{m:02d}"
            if state.get(f"{send}/on") and state.get(f"/ch/{n:02d}/mix/on", 1):
                gain_db = fader_to_db(state[f"{send}/level"]) + fader_to_db(state[f"/ch/{n:02d}/mix/fader"])
                total += (self._channel_amplitude(n, state, t) * 10.0 ** (gain_db / 20.0)) ** 2
        return min(8.0, math.sqrt(total) * 0.5 * 10.0 ** (fader_to_db(state[f"{base}/fader"]) / 20.0))

    def _channel_spectrum(self, n: int, state: dict, t: float) -> list[float]:
        """Flat at -40 dB, moved by the input level, the channel's tone and its EQ."""
        amplitude = self._channel_amplitude(n, state, t)
        if not amplitude:
            return [-100.0] * len(RTA_FREQS)  # nothing plugged in
        level = -40.0 + 20 * math.log10(max(amplitude, 1e-4) / 0.05)
        post_eq = int(state.get("/-prefs/rta/pos", 1)) != 0
        tone = self.channel_tone.get(n, {})
        half = math.sqrt(2.0)
        db = []
        for f in RTA_FREQS:
            value = level + sum(v for c, v in tone.items() if c / half <= f < c * half)
            if post_eq:
                value += channel_eq_response_db(state, n, f)
            db.append(value)
        return db

    def _broadcast(self, address: str, value: Any, exclude: Any) -> None:
        now = time.monotonic()
        with self._lock:
            targets = [
                addr
                for addr, expires in self._subscribers.items()
                if expires > now and addr != exclude
            ]
        packet = build_message(address, value)
        for target in targets:
            try:
                self._sock.sendto(packet, target)
            except OSError:
                pass


if __name__ == "__main__":
    sim = X32Simulator(port=10023).start()
    print(f"X32 simulator running on {sim.host}:{sim.port}  (Ctrl+C to stop)")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        sim.stop()
