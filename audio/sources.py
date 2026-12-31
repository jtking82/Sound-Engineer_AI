"""Where audio comes from: a real microphone or a synthetic test signal.

Both sources deliver mono float blocks to a callback. The synthetic source
runs in real time and can imitate common problems (muddy, harsh, boomy,
loud, clipping, silent), so the dashboard and advisor can be tried without
a microphone or a live service.
"""

from __future__ import annotations

import threading
import time
from typing import Callable, Optional

import numpy as np

BlockCallback = Callable[[np.ndarray], None]


def list_input_devices() -> list[dict]:
    """Input-capable audio devices, for the settings screen."""
    import sounddevice as sd  # imported here so the app also runs without PortAudio

    found = []
    for index, device in enumerate(sd.query_devices()):
        if device["max_input_channels"] > 0:
            found.append(
                {
                    "index": index,
                    "name": device["name"],
                    "channels": device["max_input_channels"],
                    "sample_rate": int(device["default_samplerate"]),
                }
            )
    return found


class MicSource:
    """Continuous capture from an input device using SoundDevice."""

    def __init__(self, device: Optional[int | str] = None, sample_rate: int = 48000):
        self.device = device
        self.sample_rate = sample_rate
        self._stream = None

    def resolve_sample_rate(self) -> int:
        """Ask the device what rate it prefers (falls back to 48 kHz)."""
        try:
            import sounddevice as sd

            info = sd.query_devices(self.device, kind="input")
            self.sample_rate = int(info["default_samplerate"])
        except Exception:
            pass
        return self.sample_rate

    def device_name(self) -> Optional[str]:
        """The name of the input this records from, or None if it can't be told."""
        try:
            import sounddevice as sd

            return str(sd.query_devices(self.device, kind="input")["name"])
        except Exception:
            return None

    def start(self, callback: BlockCallback) -> None:
        import sounddevice as sd

        def on_audio(indata, frames, time_info, status):  # runs on an audio thread
            callback(indata[:, 0].copy())

        self._stream = sd.InputStream(
            device=self.device,
            channels=1,
            samplerate=self.sample_rate,
            blocksize=1024,
            dtype="float32",
            callback=on_audio,
        )
        self._stream.start()

    def stop(self) -> None:
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
            self._stream = None


# Shape of a "balanced" room, in dB per octave band (63 Hz .. 8 kHz). This is
# deliberately the same curve the advisor treats as its target, so the
# synthetic scenarios are "a well-balanced room plus one specific problem".
# (tests/test_advisor.py checks the two stay in sync.)
BALANCED_TILT = [3.0, 3.0, 2.0, 1.0, 0.0, -2.0, -4.5, -8.0]


def _tilt(**extra: float) -> list[float]:
    """Balanced shape with extra dB added to named bands, e.g. _tilt(b250=12)."""
    from audio.bands import BAND_CENTERS

    tilt = list(BALANCED_TILT)
    for name, amount in extra.items():
        tilt[BAND_CENTERS.index(int(name[1:]))] += amount
    return tilt


# Each scenario: per-band tilt and overall RMS level in dBFS. Pink noise peaks
# about 13 dB above its RMS, so levels above about -15 dBFS start to clip.
SCENARIOS: dict[str, dict] = {
    "balanced": {"tilt": _tilt(), "level_dbfs": -28.0},
    "muddy": {"tilt": _tilt(b250=12, b500=5), "level_dbfs": -28.0},
    "harsh": {"tilt": _tilt(b2000=12, b4000=5), "level_dbfs": -28.0},
    "boomy": {"tilt": _tilt(b63=14, b125=11), "level_dbfs": -28.0},
    "loud": {"tilt": _tilt(), "level_dbfs": -20.0},
    "clipping": {"tilt": _tilt(), "level_dbfs": -3.0, "clip": True},
    "silent": {"tilt": _tilt(), "level_dbfs": -75.0},
}


class SyntheticSource:
    """A fake room: shaped noise at a chosen level, delivered in real time.

    ``set_room_response`` lets a simulation tell the source how the console
    is currently equalising the sound (per-band dB and an overall level
    change), so changes made by the app are audible to the app.
    """

    BUFFER_SECONDS = 8
    MAX_CACHED = 24

    def __init__(self, scenario: str = "balanced", sample_rate: int = 48000):
        if scenario not in SCENARIOS:
            raise ValueError(f"Unknown scenario {scenario!r}")
        self.sample_rate = sample_rate
        self.scenario = scenario
        self._buffers: dict[tuple, np.ndarray] = {}
        self._scales: dict[str, float] = {}
        self._corrections: tuple[float, ...] = (0.0,) * 8
        self._gain = 1.0
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def set_scenario(self, scenario: str) -> None:
        if scenario not in SCENARIOS:
            raise ValueError(f"Unknown scenario {scenario!r}")
        self.scenario = scenario

    def set_room_response(self, corrections_db: list[float], level_offset_db: float = 0.0) -> None:
        """Per-band dB added by the console's EQ, and an overall level change."""
        quantised = tuple(round(c * 4) / 4 for c in corrections_db)
        with self._lock:
            self._gain = 10.0 ** (level_offset_db / 20.0)
            changed = quantised != self._corrections
            self._corrections = quantised
        if changed:  # render now, on the caller's thread, not in the audio loop
            self._buffer_for(self.scenario)

    def start(self, callback: BlockCallback) -> None:
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, args=(callback,), daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=1.5)
            self._thread = None

    def _buffer_for(self, name: str) -> np.ndarray:
        with self._lock:
            corrections = self._corrections
        key = (name, corrections)
        buf = self._buffers.get(key)
        if buf is None:
            buf = self._render(name, corrections)
            if len(self._buffers) >= self.MAX_CACHED:
                self._buffers.clear()
            self._buffers[key] = buf
        return buf

    def _shape(self, tilt: list[float]) -> np.ndarray:
        """Pink noise with the given per-band tilt, not yet scaled to a level."""
        from audio.bands import BAND_CENTERS

        n = self.BUFFER_SECONDS * self.sample_rate
        white = np.random.default_rng(7).standard_normal(n)  # same noise every time
        spectrum = np.fft.rfft(white)
        freqs = np.fft.rfftfreq(n, d=1.0 / self.sample_rate)
        freqs[0] = 1.0
        spectrum /= np.sqrt(freqs)  # pink
        gains_db = np.interp(
            np.log2(freqs), np.log2(BAND_CENTERS), tilt, left=tilt[0], right=tilt[-1]
        )
        spectrum *= 10.0 ** (gains_db / 20.0)
        return np.fft.irfft(spectrum, n)

    def _render(self, name: str, corrections: tuple[float, ...]) -> np.ndarray:
        spec = SCENARIOS[name]
        if name not in self._scales:
            base = self._shape(spec["tilt"])
            target = 10.0 ** (spec["level_dbfs"] / 20.0)
            self._scales[name] = target / float(np.sqrt(np.mean(base ** 2)))
        tilt = [t + c for t, c in zip(spec["tilt"], corrections)]
        signal = self._shape(tilt) * self._scales[name]
        if spec.get("clip"):
            signal = signal * 1.6
        # A real input cannot exceed digital full scale.
        return np.clip(signal, -1.0, 1.0).astype(np.float32)

    def _run(self, callback: BlockCallback) -> None:
        block = 1024
        position = 0
        period = block / self.sample_rate
        next_time = time.monotonic()
        while not self._stop.is_set():
            buffer = self._buffer_for(self.scenario)
            end = position + block
            if end > buffer.size:
                position, end = 0, block
            with self._lock:
                gain = self._gain
            chunk = buffer[position:end] * gain
            callback(np.clip(chunk, -1.0, 1.0).astype(np.float32))
            position = end
            next_time += period
            delay = next_time - time.monotonic()
            if delay > 0:
                self._stop.wait(delay)
            else:
                next_time = time.monotonic()
