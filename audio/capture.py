"""Live microphone capture.

The microphone is chosen by name or number, not hardcoded, so the laptop's
built-in mic works during development and a miniDSP UMIK-1 can be selected
later with --mic UMIK.
"""

from __future__ import annotations

import queue
from datetime import datetime

import numpy as np


def _sounddevice():
    try:
        import sounddevice as sd
    except OSError as error:  # PortAudio missing
        raise RuntimeError(
            "Audio input is not available: the PortAudio library is missing. "
            "On Linux Mint run: sudo apt install libportaudio2") from error
    return sd


def find_input_device(name_or_index: str | int | None) -> int | None:
    """Return the device number for a name fragment (e.g. "UMIK") or number."""
    if name_or_index is None or name_or_index == "":
        return None
    sd = _sounddevice()
    if isinstance(name_or_index, int) or str(name_or_index).isdigit():
        return int(name_or_index)
    wanted = str(name_or_index).lower()
    for index, device in enumerate(sd.query_devices()):
        if device["max_input_channels"] > 0 and wanted in device["name"].lower():
            return index
    raise RuntimeError(f"No audio input matching {name_or_index!r}. "
                       "Run with --list-devices to see what is connected.")


def show_audio_devices() -> None:
    """Print the available audio hardware (the original system inspector)."""
    sd = _sounddevice()
    print("=" * 55)
    print("          CHURCH SOUND AI - SYSTEM INSPECTOR")
    print("=" * 55)
    print(f"\nSystem check: {datetime.now():%Y-%m-%d %H:%M:%S}")
    print("\nAVAILABLE AUDIO DEVICES")
    print("-" * 55)
    devices = sd.query_devices()
    if len(devices) == 0:
        print("No audio devices detected.")
        return
    for index, device in enumerate(devices):
        print(f"\nDevice {index}: {device['name']}")
        print(f"  Host API: {sd.query_hostapis(device['hostapi'])['name']}")
        print(f"  Input channels: {device['max_input_channels']}")
        print(f"  Output channels: {device['max_output_channels']}")
        print(f"  Default sample rate: {device['default_samplerate']} Hz")
    print("\nDEFAULT AUDIO SETTINGS")
    print("-" * 55)
    print(f"Default input:  {sd.default.device[0]}")
    print(f"Default output: {sd.default.device[1]}")


class MicCapture:
    """Continuous capture from one microphone, delivered in fixed-size blocks."""

    def __init__(self, device: str | int | None = None, sample_rate: int = 48000,
                 block_size: int = 16384):
        sd = _sounddevice()
        self.device = find_input_device(device)
        self.sample_rate = sample_rate
        self.block_size = block_size
        info = sd.query_devices(self.device, "input")
        self.name = info["name"]
        self._queue: queue.Queue[np.ndarray] = queue.Queue(maxsize=4)
        self.overflows = 0
        self._stream = sd.InputStream(
            device=self.device, channels=1, samplerate=sample_rate,
            blocksize=block_size, dtype="float32", callback=self._callback)
        self._stream.start()

    def _callback(self, indata, frames, time_info, status) -> None:
        if status.input_overflow:
            self.overflows += 1
        block = indata[:, 0].copy()
        try:
            self._queue.put_nowait(block)
        except queue.Full:  # analysis fell behind: drop the oldest block
            try:
                self._queue.get_nowait()
            except queue.Empty:
                pass
            self._queue.put_nowait(block)

    def read(self, timeout: float = 5.0) -> np.ndarray:
        try:
            return self._queue.get(timeout=timeout)
        except queue.Empty as error:
            raise RuntimeError(f"No audio from {self.name}") from error

    def close(self) -> None:
        self._stream.stop()
        self._stream.close()
