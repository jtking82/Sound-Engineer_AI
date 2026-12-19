"""The mix targets the app can watch and adjust, and their X32 addresses.

* "main"   - the Main LR (house) mix: /main/st/...
* "stream" - the matrix that feeds OBS for the YouTube stream: /mtx/NN/...

Both the main stereo bus and the matrices have a 6-band parametric EQ on the
X32, so the same EQ band layout works for each.
"""

from __future__ import annotations

from dataclasses import dataclass

EQ_BANDS = 6

# EQ type values on the X32: 0 LCut, 1 LShv, 2 PEQ, 3 VEQ, 4 HShv, 5 HCut.
EQ_TYPE_PEQ = 2


@dataclass(frozen=True)
class MixTarget:
    key: str          # "main" or "stream"
    label: str        # shown on the dashboard
    prefix: str       # OSC address prefix, e.g. "/main/st" or "/mtx/01"

    @property
    def fader(self) -> str:
        return f"{self.prefix}/mix/fader"

    @property
    def mute(self) -> str:
        """1 = on (playing), 0 = muted, as the X32 reports it."""
        return f"{self.prefix}/mix/on"

    @property
    def eq_on(self) -> str:
        return f"{self.prefix}/eq/on"

    def eq(self, band: int, param: str) -> str:
        """Address of an EQ band parameter. param is type, f, g or q."""
        if not 1 <= band <= EQ_BANDS:
            raise ValueError(f"EQ band must be 1..{EQ_BANDS}, got {band}")
        if param not in {"type", "f", "g", "q"}:
            raise ValueError(f"Unknown EQ parameter {param!r}")
        return f"{self.prefix}/eq/{band}/{param}"


def main_target() -> MixTarget:
    return MixTarget("main", "Main (room)", "/main/st")


def stream_target(matrix: int = 1) -> MixTarget:
    if not 1 <= matrix <= 6:
        raise ValueError("The X32 has matrices 1 to 6")
    return MixTarget("stream", f"Stream (Matrix {matrix})", f"/mtx/{matrix:02d}")
