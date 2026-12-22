# Phase 2 — Audio Analysis

| Field | Value |
| --- | --- |
| Spec status | Draft |
| Phase state | Not started |
| Parent | [main-spec.md](../main/main-spec.md) §10 |
| Previous phase | [Phase 1](phase-1-foundation.md) |
| Next phase | [Phase 3](phase-3-measurement-room-analysis.md) |

## Goal

Move from synthetic signals to real recordings. Capture audio from a chosen device, or load it from a file, then report its levels in dBFS, its spectrum, its strongest components, and its energy per frequency band, with every value clearly labelled as uncalibrated. Restructure `audio/` into importable functions that return results, so Phase 4 can reuse them for per-channel X32 audio.

## 1. Requirements

### In scope

| ID | Summary |
| --- | --- |
| FR-AUD-08 | Selectable input device |
| FR-AUD-09 | Return metrics to the caller |
| FR-AUD-10 | Report levels in dBFS |
| FR-AUD-11 | Load a recording from an audio file |
| FR-AUD-12 | Save a captured recording to an audio file |
| FR-FFT-05 | Label dB output as relative and uncalibrated |
| FR-FFT-06 | Analyse captured recordings |
| FR-FFT-07 | Report frequency-bin resolution |
| FR-FFT-08 | Energy per frequency band |
| FR-FFT-09 | Ignore numerical noise in peak reporting |
| FR-FFT-10 | Spectrum plot |
| FR-FFT-11 | Window function for real recordings |
| NFR-07 | Importable, side-effect-free analysis functions |

Requirement statements are in the main spec, §6.2, §6.3, and §7. FR-AUD-11 and FR-AUD-12 were added with this draft so that a real recording can be analysed more than once and used in tests.

Implemented Phase 1 requirements whose wording this phase changes are listed in §2.9.

Roadmap item without a requirement: "Explore noise and signal-quality measurements." This draft does not include it (see Open questions).

### Known issues

| Issue | Summary | Fixed by task |
| --- | --- | --- |
| KI-1 | Device fixed to index 0 | 2.5 |
| KI-2 | Metrics printed, not returned | 2.4 |
| KI-3 | `TOO QUIET` checked before clipping | 2.4 |
| KI-5 | FFT script runs on import, synthetic only | 2.7, 2.12 |
| KI-6 | No window or normalisation | 2.7 |
| KI-7 | Modules are not packages | 2.1 |
| KI-9 | Capture overflows ignored | 2.5 |
| KI-10 | Synthetic sample count wrong for durations other than 1 s | 2.3 |
| KI-11 | FFT levels not labelled as relative and uncalibrated | 2.11 |
| KI-13 | Capture and analysis errors reported the same way | 2.5 |
| KI-15 | Top-10 list includes numerical noise | 2.8 |
| KI-16 | No automated tests | 2.2 |

KI-9, KI-10, KI-13, and KI-16 were unassigned. This draft assigns them to Phase 2 because the code they affect is rewritten here. KI-4, KI-8, KI-12, KI-14, KI-17, and KI-18 stay unassigned.

### Assumptions to validate in this phase

| ID | Assumption | How this phase deals with it |
| --- | --- | --- |
| A-01 | Device index 0 is a usable input device | Device selection (FR-AUD-08) removes the dependency. Task 2.13 records the result. |
| A-09 | The pinned versions install and run on Python 3.12 | Re-check on Linux Mint and Windows after the new dependencies are added (task 2.14). |

### Entry criteria

- Phase 1 complete. **Met.**
- D-19 to D-23 accepted, or replaced by decisions the project owner accepts. Tasks that do not depend on a decision may start before it is accepted (see the task list).

### Exit criteria

- Every in-scope requirement is `Implemented` in the main spec, and its acceptance criteria below have been verified.
- The automated tests in `tests/` pass on Linux Mint and on Windows.
- A real room recording, made with the development microphone, has been captured from a device chosen by name, saved, reloaded, and analysed. Its levels, peaks, band levels, and spectrum plot are recorded in `docs/development-log.md`.
- Every known issue in the table above is closed in `known-issues.md`.
- A-01 and A-09 are updated in `assumption-log.md`.
- The main spec (§6, §8, §10) and main design (§3, §8, §9) describe the new modules and entry points.

### Acceptance criteria

Unless a criterion says otherwise, it is checked by an automated test that uses synthetic signals and no audio hardware. "Tolerance" values allow for floating-point and `float32` rounding. The expected values follow from the formulas in §2.4. On 2026-12-21 they were confirmed with a throwaway script using the pinned NumPy and SciPy (Windows, Python 3.12.10; identical on 3.15.3). Measured: two-tone peaks −6.108 dB and −13.468 dB; the 1,000.5 Hz tone read −10.45 dB (1.42 dB scalloping loss), with 1,100 Hz 128.4 dB below it for Hann and 46.4 dB for boxcar; the 1 kHz octave band read −9.031 dB, with the next band at −129.5 dB; white-noise band power was 0.9998 of the mean square. Task 2.2 turns these checks into tests.

| ID | Criterion |
| --- | --- |
| FR-AUD-08 | `record()` accepts a device index, a case-insensitive name substring, or nothing. With nothing, it uses the host's default input device. A device with no input channels, or a name that matches more than one input device, raises `CaptureError` listing the available input devices, and nothing is recorded. No device index is hard-coded in the code (checked by review). Manual: on Linux Mint and on Windows, a recording is made by naming the device. |
| FR-AUD-09 | `measure_levels()` returns a `LevelMetrics` object with every value in §2.3, and prints nothing (checked with pytest's `capsys`). |
| FR-AUD-10 | A sine of amplitude 1.0 gives peak 0.00 dBFS and RMS −3.01 dBFS. A sine of amplitude 0.5 gives peak −6.02 dBFS and RMS −9.03 dBFS. Tolerance ±0.01 dB. Digital silence gives −200.0 dBFS for both. |
| FR-AUD-11 | Loading a 16-bit PCM WAV file and a 32-bit float WAV file returns a `Recording` with `float32` samples of shape `(frames, channels)` and the file's sample rate. A mono file returns one channel. A missing or unreadable file raises `RecordingFileError` naming the path. |
| FR-AUD-12 | A recording saved and then loaded again has identical samples and sample rate. The saved file is 32-bit float WAV. An existing file is not overwritten unless `overwrite=True`. |
| FR-FFT-05 | `Spectrum`, `BandLevels`, and `SpectralPeak` objects have `calibrated=False` and the unit text `dB rel. full scale (uncalibrated)`. Every spectral level in CLI output and on the plot carries that unit text. No output contains "SPL" (checked by a test on the CLI output). |
| FR-FFT-06 | `compute_spectrum()` accepts a 1-D array or a `(samples, channels)` array from capture or from a file, and returns one spectrum per channel. Manual: the room recording from the exit criteria is analysed through the CLI. |
| FR-FFT-07 | `Spectrum.resolution_hz` equals `sample_rate / segment_length`: 2.69 Hz for 44,100 Hz and 16,384 samples, and 1.00 Hz for 44,100 Hz and 44,100 samples. The CLI prints the resolution with every spectrum. |
| FR-FFT-08 | For a 1 kHz sine of amplitude 0.5, 5 s at 44,100 Hz, the 1 kHz octave band reads −9.03 dB ±0.1 dB, and every other octave band reads at least 60 dB lower. For 5 s of seeded white noise, the sum of `psd · Δf` over all bins equals the signal's mean square within 2 %, and each band's power equals that sum over the bins the band contains. Each band reports how many bins it contains. A band with no bins has a level of NaN. A band whose upper edge is above Nyquist is marked `partial`. |
| FR-FFT-09 | The Phase 1 two-tone signal, analysed with `segment_length` equal to its length, gives exactly two peaks: 440 Hz at −6.11 dB and 1,000 Hz at −13.47 dB, tolerance ±0.05 dB. Digital silence gives no peaks. At most `max_peaks` peaks are returned, strongest first. |
| FR-FFT-10 | `plot_spectrum()` writes a PNG file and opens no window. The plot has a logarithmic frequency axis from 20 Hz to Nyquist and a level axis labelled with the unit text from FR-FFT-05. Its title includes the source, sample rate, and resolution. Band levels are drawn when given. No audio device is opened. |
| FR-FFT-11 | `compute_spectrum()` uses a Hann window by default. For a 1,000.5 Hz sine of amplitude 0.5, 1 s at 44,100 Hz, with `segment_length=44100`, exactly one peak is found within ±1 bin of 1,000.5 Hz. Its level is within 1.5 dB of −9.03 dB, and the level at 1,100 Hz is at least 80 dB below it. With `window="boxcar"` the same 1,100 Hz check fails, which shows the test detects the window. |
| NFR-07 | Importing each module in `audio/` and `app/` prints nothing and opens no audio device. `audio/levels.py`, `audio/spectrum.py`, and `audio/synthetic.py` do not import `sounddevice`, `soundfile`, or `matplotlib` (checked by a test that inspects `sys.modules` after import in a fresh interpreter). |

## 2. Design

This design fits the target layering in [main-design.md](../main/main-design.md) §4 (D-11, proposed). It makes the analysis layer real and separates it from audio input and presentation.

### 2.1 Module layout

| Module | Layer | Responsibility | Imports |
| --- | --- | --- | --- |
| `audio/__init__.py` | — | Marks `audio/` as a package. Empty. | — |
| `audio/capture.py` | Audio input | List input devices, resolve a device, record, report overflows | `sounddevice`, `numpy` |
| `audio/files.py` | Audio input | Load and save recordings | `soundfile`, `numpy` |
| `audio/recording.py` | Audio input | The `Recording` data type, shared by `capture.py` and `files.py` | `numpy` |
| `audio/synthetic.py` | Analysis (test support) | Generate known signals in memory: sines, two-tone, white noise, silence. Never plays them. | `numpy` |
| `audio/levels.py` | Analysis | Peak, RMS, dBFS, clipping, signal status | `numpy` |
| `audio/spectrum.py` | Analysis | Spectrum, peaks, bands, band levels | `numpy`, `scipy.signal` |
| `app/__init__.py` | — | Marks `app/` as a package. Empty. | — |
| `app/main.py` | Presentation | Command-line interface; the only module that prints | all of the above |
| `app/plot.py` | Presentation | Spectrum plot to a PNG file | `matplotlib` (D-20) |
| `tests/` | — | pytest tests (D-21) | `pytest` |

`audio/analyzer.py` and `audio/frequency_analyzer.py` are removed once the new modules and commands replace them (task 2.12).

Dependency rules from the main design apply. Analysis modules take arrays and return values. They do not import `audio/capture.py`, `audio/files.py`, or anything in `app/`. Only `app/` prints.

### 2.2 Data types

All are frozen dataclasses from the standard library. Per-channel values are NumPy arrays of shape `(channels,)`, in the column order of the input.

```python
@dataclass(frozen=True)
class Recording:
    samples: np.ndarray      # float32, shape (frames, channels), nominally -1.0 to 1.0
    sample_rate: int         # Hz
    source: str              # device name, or file path
    input_overflow: bool     # True if PortAudio reported dropped input samples (KI-9)

@dataclass(frozen=True)
class LevelMetrics:
    peak: np.ndarray             # linear, max(|x|)
    peak_dbfs: np.ndarray
    rms: np.ndarray              # linear, sqrt(mean(x^2))
    rms_dbfs: np.ndarray
    clipped_samples: np.ndarray  # count of |x| >= 1.0
    clipped_percent: np.ndarray
    status: tuple[str, ...]      # one per channel, Table 2.3-A

@dataclass(frozen=True)
class Spectrum:
    frequencies: np.ndarray  # Hz, shape (bins,)
    psd: np.ndarray          # power spectral density, full-scale^2 per Hz, shape (bins, channels)
    level_db: np.ndarray     # tone level per bin, shape (bins, channels), §2.4
    sample_rate: int
    segment_length: int
    segment_count: int
    window: str
    resolution_hz: float
    unit: str = "dB rel. full scale (uncalibrated)"
    calibrated: bool = False

@dataclass(frozen=True)
class SpectralPeak:
    frequency: float         # Hz, centre of the peak bin
    level_db: float
    unit: str = "dB rel. full scale (uncalibrated)"
    calibrated: bool = False

@dataclass(frozen=True)
class Bands:
    nominal: tuple[str, ...] # display labels, for example "31.5", "1k"
    centre: np.ndarray       # Hz, exact base-10 centre
    lower: np.ndarray        # Hz
    upper: np.ndarray        # Hz
    fraction: int            # 1 for octave, 3 for third-octave

@dataclass(frozen=True)
class BandLevels:
    bands: Bands
    power: np.ndarray        # mean square in band, shape (bands, channels)
    level_db: np.ndarray     # 10*log10(power), NaN where a band has no bins
    bin_count: np.ndarray    # bins in each band, shape (bands,)
    partial: np.ndarray      # bool, upper edge above Nyquist, shape (bands,)
    unit: str = "dB rel. full scale (uncalibrated)"
    calibrated: bool = False
```

dBFS values from `LevelMetrics` describe the digital signal and need no calibration flag. Spectral results carry `unit` and `calibrated` so that Phase 3 can produce calibrated results of the same types (P-6, KI-11, main design §5.1).

### 2.3 Levels (`audio/levels.py`)

```python
def to_db(power_or_amplitude, *, power=False, floor=1e-10) -> np.ndarray
def measure_levels(samples: np.ndarray) -> LevelMetrics
def classify_status(rms: float, clipped_percent: float) -> str
```

- A 1-D input is treated as one channel.
- `peak_dbfs = 20·log10(max(peak, 1e-10))` and `rms_dbfs = 20·log10(max(rms, 1e-10))`. The reference is 1.0, so a full-scale sine has RMS −3.01 dBFS (D-23). The floor gives −200.0 dBFS for digital silence, matching Phase 1's floor.
- Clipping is unchanged: `|x| ≥ 1.0` (FR-AUD-04). KI-4 stays open.
- RMS does not remove DC (KI-14 stays open). The spectrum does, see §2.4.

**Table 2.3-A — Signal status rules (evaluated in order).** This replaces main spec Table 6.2-A and fixes KI-3 by checking clipping before quietness. Thresholds and text are unchanged.

| Order | Condition | Status text |
| --- | --- | --- |
| 1 | Clipping ≥ 1.0 % | `CRITICAL - Excessive clipping` |
| 2 | Clipping > 0 % | `WARNING - Clipping detected` |
| 3 | RMS < 0.001 (−60 dBFS) | `TOO QUIET` |
| 4 | Otherwise | `CLEAN - No clipping detected` |

### 2.4 Spectrum (`audio/spectrum.py`)

```python
def compute_spectrum(samples: np.ndarray, sample_rate: int,
                     segment_length: int = 16384, window: str = "hann") -> Spectrum
def find_peaks(spectrum: Spectrum, max_peaks: int = 10,
               threshold_db: float = 60.0, min_prominence_db: float = 10.0) -> list[list[SpectralPeak]]
def make_bands(fraction: int = 1, f_min: float = 20.0, f_max: float = 20000.0) -> Bands
def band_levels(spectrum: Spectrum, bands: Bands) -> BandLevels
```

**Method.** Welch's averaged periodogram (`scipy.signal.welch`), with a Hann window, 50 % overlap, and the mean removed from each segment (`detrend="constant"`). A real recording gives a noisy spectrum from a single FFT, and averaging segments makes the spectrum and band levels stable from one run to the next. If the recording is shorter than `segment_length`, the whole recording is one segment. The default of 16,384 samples gives 2.69 Hz resolution at 44,100 Hz, and one segment every 0.19 s.

**Level references (D-23).** One reference is used throughout: a signal whose mean square is 1.0 reads 0 dB. This makes spectral levels directly comparable with RMS dBFS.

| Quantity | Formula | A sine of amplitude A reads |
| --- | --- | --- |
| Tone level per bin, `level_db` | `10·log10(PSD[k] · Δf · ENBW)`, which is the `scaling="spectrum"` result of `welch` | `20·log10(A) − 3.01` dB, when the tone is centred on a bin |
| Band power | `Σ PSD[k] · Δf` over bins with `lower ≤ f[k] < upper` | `A² / 2`, when the tone's main lobe is inside the band |
| Band level | `10·log10(band power)` | `20·log10(A) − 3.01` dB |

Here `Δf = sample_rate / segment_length` and ENBW is the window's equivalent noise bandwidth in bins (1.5 for Hann). For the Phase 1 two-tone signal, 440 Hz at amplitude 0.7 reads −6.11 dB and 1,000 Hz at amplitude 0.3 reads −13.47 dB. These replace the raw magnitudes 15,435 and 6,615 in main spec §6.3 (task 2.15).

These are relative digital levels. Nothing in this phase converts them to sound pressure.

**Peaks (FR-FFT-09).** For each channel, candidate peaks are local maxima of `level_db`, found with `scipy.signal.find_peaks`. A candidate is reported only if:

1. it is no more than `threshold_db` (default 60 dB) below the channel's strongest bin, and
2. its prominence is at least `min_prominence_db` (default 10 dB).

The prominence test drops the window's side lobes and small ripples in the noise floor. The relative threshold drops numerical noise, which for the synthetic signal is more than 200 dB below the tones. Peaks are returned strongest first, at most `max_peaks`. A channel whose spectrum is flat (for example, digital silence) has no peaks. A peak's frequency is the centre of its bin, so it is accurate to ±½ bin; interpolation between bins is not in scope.

**Bands (FR-FFT-08, D-19).** Band centres and edges follow the base-10 formulas of IEC 61260-1:

- centre `f_c = 1000 · 10^(3k / (10·b))` for integer `k`, where `b` is the fraction (1 or 3)
- edges `f_c · 10^(±3 / (20·b))`

`make_bands()` returns every band whose centre lies from `f_min` to `f_max`, with the standard nominal labels.

| Set | Call | Bands | Range of centres |
| --- | --- | --- | --- |
| Octave (default for reports) | `make_bands(1, 31.5, 16000)` | 10 | 31.5 Hz to 16 kHz |
| Third-octave | `make_bands(3, 20, 20000)` | 31 | 20 Hz to 20 kHz, the same bands as the X32's 31-band graphic EQ |

At 44,100 Hz the top band of each set extends above Nyquist (22,050 Hz), so it is marked `partial`. With the default segment length, the lowest four third-octave bands contain only two or three bins. The CLI marks any band with fewer than 4 bins (the width of the Hann main lobe) as `low resolution`, and the user can raise `segment_length` for low-frequency work.

**Multichannel.** Every function accepts `(samples, channels)` and works along axis 0, so Phase 4 can pass X32 USB channels unchanged (D-15).

### 2.5 Audio input (`audio/capture.py`, `audio/files.py`)

```python
class CaptureError(Exception): ...
class RecordingFileError(Exception): ...

def list_input_devices() -> list[dict]
def resolve_input_device(device: int | str | None = None) -> int
def record(duration: float = 5.0, sample_rate: int = 44100,
           device: int | str | None = None, channels: int = 1) -> Recording
def load_recording(path: str | Path) -> Recording
def save_recording(recording: Recording, path: str | Path, overwrite: bool = False) -> Path
```

- `resolve_input_device` accepts an index, a case-insensitive substring of the device name, or `None` for the host's default input device (`sounddevice.default.device[0]`). It raises `CaptureError` if the device has no input channels, if no device matches, or if a name matches more than one input device. The error lists the input devices.
- `record` uses `sounddevice.rec` and `sounddevice.wait`. `wait()` returns `CallbackFlags` when an overflow happened. `record` sets `input_overflow` from that value (KI-9). The CLI prints a warning when it is set, and still shows the results.
- Only capture is inside the `try` block. Analysis runs afterwards, in the caller, so an analysis bug is no longer reported as a capture failure (KI-13).
- `record` never opens an output stream. Nothing in this phase plays audio.
- `save_recording` writes 32-bit float WAV through `soundfile`, so samples are stored exactly. The CLI's default folder is `recordings/`, which is gitignored (NFR-04).
- `load_recording` reads any format `soundfile` supports, with `dtype="float32"` and `always_2d=True`. Integer PCM is scaled to −1.0 to 1.0 by `soundfile`.

### 2.6 Synthetic signals (`audio/synthetic.py`)

```python
def sine(frequency, amplitude=1.0, duration=1.0, sample_rate=44100) -> np.ndarray
def two_tone(duration=1.0, sample_rate=44100) -> np.ndarray   # FR-FFT-01 signal
def white_noise(rms=0.1, duration=1.0, sample_rate=44100, seed=0) -> np.ndarray
def silence(duration=1.0, sample_rate=44100) -> np.ndarray
```

The sample count is `round(sample_rate · duration)` (KI-10). Signals are `float32` and exist only in memory. This module is for tests and the demo command. Phase 3's test-signal generation, which may be played into the room, is a separate component.

### 2.7 Command-line interface (`app/main.py`)

Modules are run with `python -m` from the repository root (D-22), because `app/` imports from `audio/`. The command uses `argparse` from the standard library.

| Command | Does | Requirements |
| --- | --- | --- |
| `python -m app.main devices` | Lists audio devices, as Phase 1 did. Running with no command does the same. | FR-SYS-01–04 |
| `python -m app.main record [--device D] [--duration S] [--rate R] [--channels C] [--save PATH]` | Records, then prints levels, peaks, and octave band levels. Saves the recording if asked. | FR-AUD-01–12, FR-FFT-05–09 |
| `python -m app.main analyze PATH [--bands octave\|third] [--segment N] [--plot PNG]` | Loads a file and prints the same report. Optionally writes a plot. | FR-AUD-11, FR-FFT-05–11 |
| `python -m app.main demo` | Analyses the Phase 1 two-tone signal and prints the same report. Replaces `frequency_analyzer.py`. | FR-FFT-01–09 |

`record` opens the microphone. As with Phase 1, agents ask the user before running it.

Example report (values are illustrative, not measured):

```text
Church Sound AI - Analysis
Source: recordings/2027-01-04_rehearsal.wav
Sample rate: 44100 Hz | Duration: 5.00 s | Channels: 1

Levels (dBFS, digital full scale)
  Peak: 0.812 (-1.81 dBFS) | RMS: 0.041 (-27.74 dBFS)
  Clipped samples: 0 (0.0000%) | Status: CLEAN - No clipping detected

Spectrum: Hann window, 16384-sample segments, 25 averaged, resolution 2.69 Hz
Levels below are dB rel. full scale (uncalibrated). They are not dB SPL.

Strongest components
    123.8 Hz   -31.2 dB
    247.6 Hz   -36.9 dB

Octave bands
   31.5 Hz   -58.4 dB   (low resolution)
     63 Hz   -44.0 dB
    ...
     16 kHz  -71.3 dB   (partial: above Nyquist)
```

The line stating that levels are not dB SPL is always printed with spectral output (FR-FFT-05, P-6).

### 2.8 Spectrum plot (`app/plot.py`)

```python
def plot_spectrum(spectrum: Spectrum, path: str | Path, title: str,
                  band_levels: BandLevels | None = None, channel: int = 0) -> Path
```

- Uses matplotlib's object-oriented API (`matplotlib.figure.Figure` and `savefig`), not `pyplot`, so no window opens and no display is needed.
- Logarithmic frequency axis from 20 Hz to Nyquist. The level axis is labelled with `spectrum.unit`.
- Band levels, when given, are drawn as horizontal bars across each band's edges.
- The CLI's default output folder is `audio_output/`, which is gitignored.
- matplotlib is imported only inside `app/plot.py`, so the analysis layer does not depend on it.

### 2.9 Changes to implemented requirements

This design changes the wording of some Phase 1 requirements. The main spec is updated in the same change as the code that implements them (task 2.15), not before.

| ID | Current wording (summary) | New wording (summary) | Task |
| --- | --- | --- | --- |
| FR-AUD-05 | Table 6.2-A checks `TOO QUIET` first | Table 2.3-A checks clipping first (KI-3) | 2.4 |
| FR-AUD-06 | `analyze_microphone` returns an array of shape `(frames, 1)` | `record` returns a `Recording` whose samples have shape `(frames, channels)` | 2.5 |
| FR-AUD-07 | The function prints `Audio capture failed: <error>` and returns `None` | `record` raises `CaptureError`. The CLI prints `Audio capture failed: <error>` and exits with status 1 | 2.5, 2.11 |
| FR-FFT-03 | Relative level is `20·log10(max(\|X[k]\|, 1e-10))` of the raw FFT | Levels follow §2.4, referenced to a mean square of 1.0 | 2.7 |
| FR-FFT-04 | Print the 10 bins with the largest magnitude | Print up to 10 peaks that pass the FR-FFT-09 tests | 2.8, 2.11 |

The entry points in main spec §6.1 to §6.3 also change to the commands in §2.7.

### 2.10 Testing

- pytest (D-21). Tests live in `tests/` and run with `python -m pytest` from the repository root.
- Analysis tests use `audio/synthetic.py` signals with known content. They need no audio hardware and assert the values in the acceptance criteria.
- Capture tests replace `sounddevice` functions with pytest's `monkeypatch`, to check device resolution, overflow reporting, and error handling without a device. They never open a stream.
- File tests write to pytest's `tmp_path`, never to `recordings/`.
- Hardware checks are manual and listed in tasks 2.13 and 2.14.

### Open questions

- OQ-2 (main spec): Which frequency bands? D-19 proposes octave bands for reports and third-octave bands on request.
- Should the RMS dBFS reference follow AES17, where a full-scale sine reads 0 dBFS instead of −3.01 dBFS? D-23 proposes the plain `20·log10(rms)` reference.
- Should KI-12 (no headroom warning) be fixed in this phase, for example with a status for peaks above −1 dBFS? It changes FR-AUD-05 and is not in this draft.
- Should "noise and signal-quality measurements" get a requirement in this phase (for example, a noise-floor estimate from the quietest segments), or move to Phase 3, where the calibrated microphone makes it meaningful?

## 3. Tasks

Tasks marked † depend on a proposed decision and wait until it is accepted. The others can start now.

- [ ] 2.1 † Make `audio/` and `app/` packages, and run entry points with `python -m`. Update the commands in `AGENTS.md` and `README.md` (KI-7, NFR-07, D-22)
- [ ] 2.2 † Add pytest, pinned to an exact version, and a first test that imports every module (KI-16, D-21, NFR-06)
- [ ] 2.3 Add `audio/synthetic.py` with the correct sample count (FR-FFT-01, KI-10)
- [ ] 2.4 Add `audio/levels.py`: `measure_levels`, dBFS values, multichannel input, and the Table 2.3-A rule order (FR-AUD-05, FR-AUD-09, FR-AUD-10, KI-2, KI-3)
- [ ] 2.5 Add `audio/recording.py` and `audio/capture.py`: device selection by index or name, overflow reporting, and capture errors kept apart from analysis (FR-AUD-06, FR-AUD-07, FR-AUD-08, KI-1, KI-9, KI-13)
- [ ] 2.6 Add `audio/files.py`: load and save recordings (FR-AUD-11, FR-AUD-12)
- [ ] 2.7 † Add `compute_spectrum` with the Hann window, Welch averaging, level references, and bin resolution (FR-FFT-03, FR-FFT-06, FR-FFT-07, FR-FFT-11, KI-5, KI-6, D-23)
- [ ] 2.8 Add `find_peaks` with the relative threshold and prominence tests (FR-FFT-04, FR-FFT-09, KI-15)
- [ ] 2.9 † Add `make_bands` and `band_levels` (FR-FFT-08, D-19)
- [ ] 2.10 † Add `app/plot.py` and pin matplotlib to an exact version (FR-FFT-10, D-20)
- [ ] 2.11 Rewrite `app/main.py` as the CLI in §2.7, with the uncalibrated labelling on all spectral output (FR-SYS-01–04, FR-FFT-05, KI-11)
- [ ] 2.12 Remove `audio/analyzer.py` and `audio/frequency_analyzer.py` once the CLI replaces them (KI-5)
- [ ] 2.13 Manual check, with the user's agreement: record in the room with the development microphone, chosen by name, on Linux Mint and on Windows. Save, reload, analyse, and plot. Record the results in `docs/development-log.md` (FR-AUD-08, FR-FFT-06, FR-FFT-10, A-01)
- [ ] 2.14 Install `requirements.txt` in a fresh virtual environment on Linux Mint and on Windows, and run the tests and the `devices`, `demo`, and `analyze` commands (A-09, NFR-03)
- [ ] 2.15 Update the main spec (§6 wording from §2.9, statuses, entry points, §6.3 reference result, §8, §10), the main design (§3, §8, §9), `known-issues.md`, and `assumption-log.md`

## Revision history

| Date | Change |
| --- | --- |
| 2026-12-21 | Stub created. |
| 2026-12-21 | Restructured into Requirements, Design, and Tasks. |
| 2026-12-21 | Known-issue references now point to `known-issues.md`. |
| 2026-12-21 | Updated links after the main spec moved to `specs/main/`. |
| 2026-12-21 | Moved to `specs/phases/`. |
| 2026-12-21 | Added KI-11 and KI-15 to the known issues to resolve. |
| 2026-12-21 | Added the multichannel design constraint for analysis functions (D-15). |
| 2026-12-21 | Draft. Added FR-AUD-11 and FR-AUD-12, acceptance criteria, exit criteria, assumptions to validate, full design (§2.1–2.10), and tasks 2.1–2.15. Assigned KI-9, KI-10, KI-13, and KI-16 to this phase. Proposed D-19 to D-23. |
| 2026-12-21 | Recorded the script check that confirms the expected acceptance values. Corrected the bin count of the lowest third-octave bands. |
